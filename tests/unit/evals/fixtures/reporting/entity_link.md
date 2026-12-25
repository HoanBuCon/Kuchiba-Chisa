# E9 entity linking with and without Han-Viet (corpus-x)

Dataset `e9-x`, evaluator `evals-entity-link-1.0.0`, 2026-12-25T00:00:00+00:00. Verdict: **KEEP_OFF**.

- gate failed: x (0.500)

## Entity linking (identical questions, flag off vs on)

| Kind | Questions | Link hit off | Link hit on | Links changed | New wrong link | Rate |
|---|---|---|---|---|---|---|
| variant | 4 | 0.250 | 1.500 | 2 | 1 | 0.125 |
| empty | 0 | n/a | n/a | 0 | 0 | n/a |

## Retrieval (Hit@5, Recall@5, MRR@10)

| Kind | Questions | Hit off | Hit on | Recall off | Recall on | MRR off | MRR on | Regressed |
|---|---|---|---|---|---|---|---|---|
| variant | 3 | 0.500 | 1.000 | 0.250 | 0.750 | 0.100 | 0.200 | 1 |

## Gates

| Metric | Floor | Value | Verdict | Scope |
|---|---|---|---|---|
| accuracy | >= 0.90 | 0.950 | pass | blocking |
| web_expectation_rate | >= 0.90 | 0.500 | FAIL | report only (n=12) |
| accuracy | >= 0.80 | n/a | n/a | report only (n=0) |

## New wrong links (first examples)

- e9-variant-001: Ai là Trường Ly? -> ['X']

Unverified queries: 2.
- a note
