# Eval report: http on golden-x

Evaluator `evals-1`, dataset approval `approved`, snapshot `snap`, generated 2026-12-25T00:00:00+00:00.

| Category | Scored | Accuracy | Accuracy incl. errors | Fact recall | Hit@5 | MRR@10 | Abstain precision | False abstain | Multi-hop abstain | Persona addressing | Latency p95 (ms) | Citation validity | Web as expected | Web attempted | Canon web calls/turn | Accuracy 95% CI | Abstain precision 95% CI |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **overall** | 2/3 | 0.75 | 0.75 | 1.00 | n/a | 0.33 | 0.75 | 0.00 | n/a | 0.75 | 1234 | 0.75 | n/a | 0.12 | 2 | 0.10–0.90 | 0.00–1.00 |
| multi_hop | 2/3 | n/a | n/a | 1.00 | n/a | 0.33 | n/a | 0.00 | n/a | n/a | n/a | n/a | n/a | 0.12 | 2 | 0.10–0.90 | 0.00–1.00 |
| *split: dev* | 2/3 | 1.00 | 1.00 | 1.00 | n/a | 0.33 | 1.00 | 0.00 | n/a | 1.00 | 0.50 | 1.00 | n/a | 0.12 | 2 | 0.10–0.90 | 0.00–1.00 |

## Gates

| Category | Metric | Floor | Value | Verdict | Scope |
|---|---|---|---|---|---|
| canon | accuracy | ≥ 0.90 | 0.95 | pass | blocking |
| web | web_expectation_rate | ≥ 0.90 | 0.50 | FAIL | report only (n=12) |
| structured | accuracy | ≥ 0.80 | n/a | n/a | report only (n=0) |
| agentic | latency_p95_ms (PERF-006) | ≤ 3e+04 | 1.235e+04 | FAIL | blocking |
| agentic | cost (COST-002) | ≤ 0.01 | n/a | FAIL | report only (n=0/3) |

Manual review sample: lore-001, lore-002.
Unverified ground truth: 1 cases.
