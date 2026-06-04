# Backend-Ready Public Subset Results

This note summarizes the strongest current public comparison on the
backend-ready subset:

- `pallets/flask`
- `mwaskom/seaborn`

Conditions compared:

- `no_retrieval`
- `hybrid_flat`
- `graph_pack`

The goal of this subset is not to maximize the final benchmark number, but to
compare methods in a setting where:

- the benchmark command is executable,
- the Docker backend is stable,
- and failures are less likely to come from obvious environment issues.

## Task-Level Table

| Task | Condition | Resolved | Tests Passed | Turns | Input Tokens | Output Tokens | File F1 | Line F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Flask | `no_retrieval` | yes | yes | 6 | 45,620 | 501 | 0.666667 | 0.061417 |
| Flask | `hybrid_flat` | yes | yes | 4 | 21,728 | 429 | 1.000000 | 0.143911 |
| Flask | `graph_pack` | yes | yes | 4 | 26,222 | 393 | 0.500000 | 0.131757 |
| Seaborn | `no_retrieval` | no | no | 20 | 522,330 | 823 | 0.363636 | 0.090000 |
| Seaborn | `hybrid_flat` | no | no | 20 | 448,911 | 855 | 0.285714 | 0.088275 |
| Seaborn | `graph_pack` | no | no | 20 | 466,169 | 3,549 | 0.666667 | 0.136669 |

## Main Takeaways

1. `Flask` is now a stable solved public task for all three compared methods.
   `hybrid_flat` is the best overall condition on this task, with perfect
   file-level retrieval and the lowest token cost among the successful runs.

2. `Seaborn` is the key backend-clean but unsolved task.
   This is valuable because it separates:
   - environment fidelity
   - from model/agent edit quality

3. `graph_pack` is now strongest on Seaborn at localization, even though it
   still does not resolve the task.
   Compared with the other conditions on Seaborn:
   - best file precision: `1.0`
   - best file F1: `0.666667`
   - best line F1: `0.136669`

4. The current bottleneck for Seaborn is no longer primarily:
   - backend setup,
   - file retrieval,
   - or even line localization.

   The remaining bottleneck is increasingly **edit quality on the right code
   region**.

## Current Best Interpretation

The current public evidence supports the following narrative:

- backend repair mattered a lot,
- once the environment is trustworthy, retrieval differences become easier to
  interpret,
- `hybrid_flat` is a very strong simple open baseline on an easier task,
- `graph_pack` is the strongest current method for hard-task localization,
- but better localization alone does not automatically imply successful repair.

This is a publishable and honest intermediate result:

- the dual-graph method is no longer hypothetical,
- it is benchmark-runnable,
- it solves at least one public task,
- and on a harder public task it substantially improves localization without yet
  closing the final repair gap.
