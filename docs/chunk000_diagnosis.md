# Chunk-0 Diagnosis

This note diagnoses why `graph_pack` underperformed `hybrid_flat` on the first
frozen official `ContextBench` chunk.

Chunk:

- `manifests/contextbench_verified_python_chunk000.jsonl`

Tasks:

- `SWE-Bench-Verified__python__maintenance__bugfix__deb49033`
- `SWE-Bench-Verified__python__maintenance__bugfix__71f348da`

## 1. High-Level Result

On chunk-0:

- `hybrid_flat` and `graph_pack` matched on average final coverage,
- but `hybrid_flat` was better on precision,
- and `hybrid_flat` was much better on trajectory AUC coverage,
- while `graph_pack` used more model tokens.

This means the current problem is not “graph context is useless,” but that the
current graph method is expanding toward the wrong files too early.

## 2. Core Comparison

### `deb49033`

`hybrid_flat`

- initial injected files:
  - `astropy/coordinates/builtin_frames/cirs_observed_transforms.py`
  - `astropy/coordinates/builtin_frames/icrs_observed_transforms.py`
- first gold-file hit step:
  - `1`
- official file precision:
  - `0.777778`
- official line precision:
  - `0.124646`
- official trajectory AUC line coverage:
  - `0.590177`

`graph_pack`

- initial injected files:
  - `astropy/__init__.py`
  - `astropy/units/__init__.py`
  - `astropy/utils/exceptions.py`
- first gold-file hit step:
  - `2`
- official file precision:
  - `0.583333`
- official line precision:
  - `0.098876`
- official trajectory AUC line coverage:
  - `0.442794`

### `71f348da`

`hybrid_flat`

- initial injected files:
  - `docs/development/workflow/get_devel_version.rst`
  - `astropy/coordinates/spectral_coordinate.py`
- first gold-file hit step:
  - `2`
- official file precision:
  - `0.25`
- official line precision:
  - `0.099788`
- official trajectory AUC line coverage:
  - `0.909091`

`graph_pack`

- initial injected files:
  - `astropy/__init__.py`
  - `astropy/units/__init__.py`
  - `astropy/utils/exceptions.py`
- first gold-file hit step:
  - `8`
- official file precision:
  - `0.2`
- official line precision:
  - `0.097815`
- official trajectory AUC line coverage:
  - `0.416667`

## 3. Main Failure Mode

The graph method is seeding on generic package-level files that are not the
best first-hop context for either task.

The strongest evidence is that both tasks receive the same primary graph seed
cluster:

- `astropy/__init__.py`
- `astropy/units/__init__.py`
- `astropy/utils/exceptions.py`

That is a strong sign of a ranking pathology rather than true task-specific
reasoning.

## 4. Why This Happens

### A. Task parsing is contaminated by issue-template boilerplate

The task graph currently includes many tokens from issue templates and URLs.

Examples from `deb49033`:

- `github`
- `com`
- `astropy`
- `blob`
- `main`
- `md`
- `code`

It also extracts broad backticked hints such as:

- `None`
- `AltAz`
- `HADec`

These are too generic to be reliable graph seeds.

### B. Symbol-token filtering is too weak

Current graph scoring uses symbol tokens unless they appear in more than half
the repository symbol files.

That threshold is too permissive for large repositories:

- generic tokens like `astropy`, `get`, `version`, `utils`, `units`, `repr`
  can still survive,
- and once they survive, they strongly favor package initializers and utility
  modules.

### C. There is no penalty for generic `__init__.py` and utility modules

The current path reranking treats these as ordinary source files.

That means files like:

- `astropy/__init__.py`
- `astropy/units/__init__.py`
- `astropy/utils/exceptions.py`

can become the primary graph-ranked files even when the actual repair region is
deeper and more task-specific.

### D. The graph prompt pack is larger before it is better

For these two tasks:

- `graph_pack` injected about `11k` / `9.8k` characters up front,
- `hybrid_flat` injected about `7.3k` / `6.6k`,
- but `graph_pack` did not earn that extra context with better official
  precision or better AUC coverage.

So the extra structured sections are currently amplifying a ranking problem,
not compensating for one.

## 5. What The Data Suggests

This is **not** primarily a snippet-quality failure.

It is primarily a **seed-selection and early-trajectory failure**:

- `graph_pack` reaches the right files later,
- so its AUC coverage is worse,
- even when its final coverage ends up similar.

This is especially visible on `71f348da`, where:

- `hybrid_flat` first hits the gold file at step `2`,
- `graph_pack` first hits it at step `8`.

That single difference explains most of the AUC gap.

## 6. Recommended General Fixes

These are the next method-level fixes worth trying.

### Fix 1: Sanitize task text before building the task graph

Strip or heavily downweight:

- issue-template boilerplate,
- URLs,
- GitHub path fragments,
- markdown scaffolding words,
- and non-informative backticked literals such as `None`.

### Fix 2: Strengthen generic-token filtering

The graph scorer should reject tokens that are technically valid but weakly
discriminative in large repositories.

Candidates:

- stricter hit-rate thresholds,
- denylist for generic verbs / package markers,
- and special handling for the repository root package name.

### Fix 3: Penalize generic package initializer / utility files

For bug-fix tasks, files like:

- top-level `__init__.py`
- package `__init__.py`
- `utils/__init__.py`
- generic exception / warning modules

should be demoted unless the flat retriever also ranks them strongly or the
task explicitly points there.

### Fix 4: Constrain graph primary files to include a task-local source file

The graph method should not be allowed to spend all initial context on generic
graph-only files.

A safer rule is:

- keep at least one test-neighbor or hybrid-top source file from the same
  subtree as the failing test,
- before admitting generic package-level files.

### Fix 5: Compress graph-specific prose after ranking is fixed

The extra sections:

- `Graph Seeds`
- `Likely Change Regions`
- `Primary Test Expectations`
- `Working Hypothesis`

may still be useful, but only after the underlying ranking is good enough.

Right now, shrinking or dropping some of that prose may reduce token cost, but
it will not solve the primary seed-selection bug by itself.

## 7. Practical Next Step

Do **not** scale to more verified chunks yet.

Instead:

1. implement 2-3 of the general fixes above,
2. rerun the exact same chunk-0 comparison,
3. only continue scaling if `graph_pack` improves on:
   - official file precision,
   - official line precision,
   - and especially trajectory AUC line coverage.
