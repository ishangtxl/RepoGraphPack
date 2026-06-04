# RepoGraphPack System Design

This file is the standalone Markdown version of the system design section.

## 3. System Design

This section describes the design of `RepoGraphPack`, our budgeted
repository-context system for repository-level coding tasks. The system is
designed around four requirements. First, it must operate under a fixed context
budget rather than assuming that all potentially relevant code can be injected.
Second, it must make retrieval behavior explicit and auditable, so that context
quality can be analyzed independently of final repair success. Third, it must
support fair comparison against non-graph baselines by running all conditions
through a shared execution and evaluation pipeline. Fourth, it must reduce
low-value exploration by steering the agent toward high-probability change
regions once sufficient evidence has been gathered.

At a high level, `RepoGraphPack` consists of three layers: a shared evaluation
substrate, a retrieval-and-packing layer, and an agent execution layer. The
evaluation substrate prepares benchmark workspaces, executes all conditions
through the same outer control flow, and stores comparable artifacts and
telemetry. The retrieval-and-packing layer constructs structured views of the
repository and the task, ranks candidate files and code regions, and assembles
a compact context pack under an explicit budget. The agent execution layer uses
that pack to drive a repository-editing loop with controlled access to search,
file reads, edits, and test execution.

### 3.1 End-to-End Architecture

The overall architecture is shown in Figure 1. A benchmark task is first
normalized by a benchmark adapter, which prepares a repository workspace at the
appropriate commit and exposes any benchmark-specific metadata such as gold
context, test patches, or test commands. A condition strategy then constructs
the initial context. For our method, this step invokes the dual-graph
retrieval-and-packing pipeline. The resulting context pack is sent to a model
adapter, which runs an interactive edit loop and returns a standardized run
record. Finally, the benchmark adapter applies benchmark evaluation logic,
while the shared runner persists artifacts and emits telemetry for later
analysis.

```mermaid
flowchart TD
    A["Benchmark task"] --> B["Benchmark adapter"]
    B --> C["Workspace preparation"]
    C --> D["Condition strategy"]
    D --> E["Prepared context"]
    E --> F["Model adapter / agent loop"]
    F --> G["Run record"]
    G --> H["Benchmark evaluation"]
    H --> I["Evaluation result"]
    E --> J["Telemetry + evaluation bundle"]
    G --> J
    I --> J
    J --> K["Official ContextBench prediction export"]
```

**Figure 1.** Shared evaluation architecture used by all conditions.

This architecture is intentionally evaluation-first. The same benchmark
adapter, model adapter, patch/test logic, and artifact writer are reused across
all conditions so that changes in outcome can be attributed to context
management rather than hidden infrastructure differences.

### 3.2 Static Repository Graph

The first structured input to `RepoGraphPack` is a static repository graph
constructed directly from the checked-out workspace. The graph contains four
node types: file nodes, symbol nodes, term nodes, and test nodes. In the
current implementation, the static graph uses file and symbol nodes, while term
and test nodes are introduced by the task graph. For Python repositories, the
static graph extracts function and class definitions, import relations, and
inferred links between test files and source files.

Edges in the static graph capture several forms of structural dependency:

1. `contains`: a file contains a symbol definition.
2. `imports`: a file imports another file or module.
3. `imported_by`: the reverse import relation.
4. `test_references`: a test file likely exercises a source file, inferred from
   imports and path-token overlap.

The goal of this graph is not to model full program semantics. Instead, it
provides a lightweight structural prior that can be built cheaply and applied
consistently across benchmarks. In practice, this prior is most useful for
spreading relevance from benchmark test targets or symbol hints into nearby
source files that may not rank highly under flat lexical similarity alone.

### 3.3 Task Graph

The second structured input is a task graph derived from the benchmark task
itself. The task graph extracts three categories of signal from the issue
statement and benchmark metadata:

1. Query terms from the problem statement.
2. Symbol hints, such as backticked identifiers that appear in the issue text.
3. Test targets derived from benchmark test commands.

These signals are represented as term and test nodes, with `term_match` edges
connecting benchmark test targets to overlapping task terms. The task graph is
therefore not a graph in the heavy program-analysis sense; it is a structured
representation of what the task says is important. This distinction is useful
because repository-level software tasks often contain hints that are weak
lexical matches for the final change region but still strongly constrain where
the fix should occur.

### 3.4 Retrieval and Graph-Guided Ranking

`RepoGraphPack` does not replace strong flat retrieval baselines. Instead, it
starts from a hybrid retrieval stage that combines lexical BM25-style ranking,
character n-gram similarity, and path overlap between task terms and file
paths. This initial stage produces a ranked set of candidate files and
candidate snippets.

The dual-graph ranking stage then augments this flat score with structure-aware
signals. Intuitively, a file becomes more relevant if it is:

- directly matched by informative task terms,
- aligned with task symbol hints,
- a likely neighbor of the benchmark’s failing tests,
- or within a small number of hops from an already relevant source file.

To operationalize this, we compute a graph score for each candidate file by
seeding relevance from task terms, symbol hints, and test targets, then
propagating that relevance through weighted neighborhood expansion over the
static graph. The final score combines flat and graph-based evidence:

\[
s(f) = \big(s_{\text{hybrid}}(f) + s_{\text{graph}}(f)\big)\cdot w_{\text{path}}(f) + b_{\text{align}}(f)
\]

where \(s_{\text{hybrid}}(f)\) is the flat retrieval score,
\(s_{\text{graph}}(f)\) is the propagated graph score,
\(w_{\text{path}}(f)\) is a path-sensitive weight that can demote tests,
documentation, examples, and metadata for bug-fix tasks, and
\(b_{\text{align}}(f)\) is a small bonus for files whose paths or symbols align
well with task-specific graph tokens.

This design has two important consequences. First, the graph acts as a
conservative reranker rather than a standalone retriever, which reduces the
risk of graph expansion overwhelming lexical relevance. Second, graph expansion
is explicit and inspectable, making it possible to analyze when the structural
prior helps and when it instead over-expands into less relevant regions.

```mermaid
flowchart LR
    A["Issue statement + benchmark tests"] --> B["Task graph"]
    C["Repository workspace"] --> D["Static repository graph"]
    A --> E["Flat hybrid retrieval"]
    D --> F["Graph score propagation"]
    B --> F
    E --> G["Candidate files"]
    F --> G
    G --> H["Graph-guided reranking"]
    H --> I["Ranked files and snippets"]
```

**Figure 2.** Dual-graph retrieval pipeline.

### 3.5 Budgeted Context Packing

After ranking, `RepoGraphPack` converts candidate files into retrieved
artifacts, each optionally associated with a snippet span. The packer then
selects a small subset of these artifacts under explicit budget constraints.
The current implementation controls both the maximum number of injected files
and the maximum number of snippets per file. It also applies a local gate: if
one non-test source file clearly dominates the ranking and the task does not
appear broad or architectural, the packer collapses the context to that local
file instead of injecting multiple files.

The context pack is organized into named sections rather than an undifferentiated
concatenation of code. The core sections are:

1. `Task`: the issue statement.
2. `Retrieved Files`: a ranked summary of selected files.
3. `Graph Seeds`: the task and test signals that seeded graph expansion.
4. `Likely Change Regions`: the graph-ranked source regions most likely to
   require edits.
5. `Primary Test Expectations`: failing test regions that define expected
   behavior.
6. `Working Hypothesis`: a compact hypothesis about the minimal likely fix.
7. `Retrieved Context`: code snippets selected under the excerpt budget.

This sectioned design serves two purposes. It makes the context more interpretable
for the model, and it makes the system more auditable for the researcher. We
can measure not only which files were injected, but also which sections were
present, how much budget they consumed, and whether particular section types
help or hurt retrieval precision.

### 3.6 Agent Execution Loop

The prepared context is consumed by an interactive model loop that exposes a
restricted set of actions: `search`, `read_file`, `edit_file`, `run_tests`, and
`finish`. The model is required to emit a single structured JSON action per
turn. This design avoids free-form tool calling and makes trajectories easy to
parse into benchmark-compatible prediction formats.

For `graph_pack`, the execution layer adds graph-conditioned guidance. The
prompt highlights the primary source files and likely change regions extracted
by the ranking stage. During execution, if the model repeatedly rereads the
same graph-ranked source file or keeps issuing broad search actions without
editing, the runner appends reminders to focus on the graph-ranked regions. In
later stages of the loop, once the model has already seen the primary source
and test regions, broad search can be blocked in favor of `edit_file` or
`run_tests`. This mechanism is intended to reduce repeated low-value
exploration, which is a major source of token waste in repository-level tasks.

### 3.7 Artifact Logging and Evaluation Interface

Every task run produces a standardized evaluation bundle containing the task
metadata, the prepared context, the model run record, and the benchmark-side
evaluation result. For ContextBench tasks, the bundle also includes an
official-evaluation-ready prediction object containing predicted files, spans,
and trajectories. These bundles can then be exported to JSONL and scored by the
official ContextBench evaluator without post hoc reconstruction of the agent’s
behavior.

This artifact design is important for reproducibility. It ensures that context
selection, model behavior, and final evaluation remain linked in a single
persistent record. It also enables direct side-by-side analysis of different
conditions, including comparisons between local proxy metrics and official
process-aware benchmark metrics.

### 3.8 Design Summary

In summary, `RepoGraphPack` is designed as a structured context-management layer
on top of a shared benchmark harness. Its core idea is not simply to “use a
graph,” but to combine flat retrieval, repository structure, benchmark test
information, and explicit budget control into a retrieval process that can be
measured, audited, and improved. The architecture therefore supports both
practical agent execution and scientific analysis: it can drive a live repair
loop, while also exposing the intermediate decisions needed to study retrieval
quality as a first-class problem.
