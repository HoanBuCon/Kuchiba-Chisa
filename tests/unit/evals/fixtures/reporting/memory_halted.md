# Memory eval: http on mem-x (DRY RUN, scores are meaningless, deterministic checks only)

Evaluator `evals-memory-1.0.0`, generated 2026-12-25T00:00:00+00:00, estimated spend 0.013 USD.

| Group | Decided | Passed | Failed | Inconclusive | Errors | Skipped | Rate | 95% CI |
|---|---|---|---|---|---|---|---|---|
| **overall** | 5 | 3 | 1 | 1 | 0 | 2 | 0.60 | 0.20-0.90 |
| recall | 5 | 3 | 1 | 1 | 0 | 2 | 0.60 | 0.20-0.90 |
| guest | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0.00-1.00 |

## Gates

| Metric | Floor | Value | Verdict | Scope |
|---|---|---|---|---|
| accuracy | >= 0.90 | 0.95 | pass | blocking |
| web_expectation_rate | >= 0.90 | 0.50 | FAIL | report only (n=12) |
| accuracy | >= 0.80 | n/a | n/a | report only (n=0) |

Unverified scenarios: 1.

Run halted early: budget reached
