# Official ContextBench Metrics - full266_v3_gpt55

These metrics are computed from upstream ContextBench evaluator outputs. Final coverage/precision use upstream micro-aggregation; trajectory AUC/redundancy use upstream macro averages across valid rows.

| Condition | Valid / Total | Official File F1 | Official Line F1 | AUC File | AUC Line |
|---|---:|---:|---:|---:|---:|
| `no_retrieval` | 0 / 262 | NA | NA | NA | NA |
| `bm25_flat` | 262 / 262 | 0.176322 | 0.011241 | 0.212581 | 0.008658 |
| `hybrid_flat` | 261 / 262 | 0.098765 | 0.005037 | 0.104891 | 0.002049 |
| `graph_pack_no_call` | 262 / 262 | 0.259259 | 0.077049 | 0.362904 | 0.075924 |
| `graph_pack` | 262 / 262 | 0.284392 | 0.085157 | 0.412493 | 0.089018 |

## Local Harness Summary

| Condition | Tasks | Skipped | Local File F1 | Local Line F1 |
|---|---:|---:|---:|---:|
| `no_retrieval` | 266 | 4 | 0.0000 | 0.0000 |
| `bm25_flat` | 266 | 4 | 0.2031 | 0.0119 |
| `hybrid_flat` | 266 | 4 | 0.1045 | 0.0036 |
| `graph_pack_no_call` | 266 | 4 | 0.2600 | 0.0738 |
| `graph_pack` | 266 | 4 | 0.2896 | 0.0845 |
