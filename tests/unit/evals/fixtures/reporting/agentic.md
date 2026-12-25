# Agentic exit gate on golden-x [DRY RUN, synthetic data]

Evaluator `evals-agentic-1`, dataset approval `approved`, snapshot `snap`, generated 2026-12-25T00:00:00+00:00.
Spent 0.50000 of 2.00 USD, stopped early by the cap. Baseline: run.

## QUAL-007

Paired cases 1: Agentic 50.0%, Advanced 50.0%, gain 50.0%.

## Cost, latency, tools

Cost per turn (USD): p50 0.50000, p95 0.50000, max 0.50000; over the ceiling 50.0%; unmeasured 1.
Latency p95: 2.3s.
ask_user: asked when expected 50.0% (n=0), asked on answerable 50.0% (n=1).
Web misuse on lore: 50.0% (n=0); calls by tool {'search_lore': 1}.

## Gates

| Category | Metric | Bound | Value | Verdict | Scope |
|---|---|---|---|---|---|
| canon | accuracy | ≥ 0.90 | 0.95 | pass | blocking |
| web | web_expectation_rate | ≥ 0.90 | 0.50 | FAIL | report only (n=12) |
| structured | accuracy | ≥ 0.80 | n/a | n/a | report only (n=0) |
| agentic | latency_p95_ms (PERF-006) | ≤ 3e+04 | 1.235e+04 | FAIL | blocking |
| agentic | cost (COST-002) | ≤ 0.01 | n/a | FAIL | report only (n=0/3) |

## Cases

| Case | Category | Status | Correct | Abstained | Asked | Tools | Cost USD | Latency |
|---|---|---|---|---|---|---|---|---|
| lore-001 | multi_hop | scored | yes | no | no | - | 0.00123 | 2.3s |
| lore-002 | enumeration | error | - | - | - | - | n/a | n/a |
