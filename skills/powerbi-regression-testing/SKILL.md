---
name: powerbi-regression-testing
description: Verify Power BI report and semantic model changes, migrations or consolidations using before/after PBIP definition snapshots and repeatable DAX query comparisons. Use for regression, reconciliation and release validation, not authoring or deployment.
---

# Power BI regression testing

## Outcome
Detect unintended changes in business results and definitions; distinguish passed, failed and not-run checks.

## Workflow
1. Establish explicit baseline and candidate identities or local paths, business acceptance criteria, intended changes, identity/RLS context, filters, data version and numeric tolerance. Never substitute a production model. Ensure source data and refresh timestamps are comparable; otherwise report the limitation.
2. Read [runtime guide](../_shared/RUNTIME.md). Capture baseline before any change; use version-controlled definitions or approved snapshots. Select representative business KPIs, dimensional breakdowns, empty and boundary cases. Keep test queries bounded and avoid sensitive row-level extraction.
3. For DAX and semantic-model checks load Microsoft's [semantic-model-authoring](https://github.com/microsoft/skills-for-fabric/tree/main/skills/semantic-model-authoring) test-model and applicable DAX references. Use the official MCP for model inspection or query execution when appropriate; our CLI compares exported row arrays or runs an explicit approved REST query suite. For report layout/preview load [powerbi-report-cli](https://github.com/microsoft/skills-for-fabric/tree/main/skills/powerbi-report-cli) authoring reference and validate without editing. Honor upstream telemetry, permission and tool selection rules.
4. Execute identical bounded queries against both models with the same identity, or explicitly mapped candidate queries. Select unique keys for unordered dimensional results; otherwise use deterministic ORDER BY. Compare with exact values by default or approved nonnegative absolute/relative tolerances. Empty results are not a live pass unless explicitly allowed. Avoid large queries; API errors, limits or unavailable results are Not run.
5. Compare definition hashes for exact unchanged definitions; a hash difference can be expected and requires inspection, not a blanket failure of the business release. Review report bindings, layout, accessibility, RLS and runtime performance through appropriate upstream tools if authorized. Do not claim screenshots, impersonation or load tests were performed unless evidence exists.
6. Generate results and a release recommendation. No automatic deployment; failures and not-run required tests block a clean release recommendation.

## Commands
~~~sh
python -m pbip_skills compare-rows baseline.json candidate.json --key "[Region]" --abs-tol 0.01 --out .pbip-assessment/rows.json
python -m pbip_skills compare-definitions baseline-snapshot.json candidate-snapshot.json --kind reports --baseline-id BASELINE_ID --candidate-id CANDIDATE_ID --out .pbip-assessment/definitions.json
python -m pbip_skills test-dax examples/agent-skills/dax-suite.example.json --tenant TENANT_UUID --out .pbip-assessment/tests.json
~~~
Replace example IDs and queries with approved real targets before invoking test-dax. See [suite contract](../_shared/RUNTIME.md). The command only issues executeQueries requests and does not change content.

## Deliverables
- Baseline/candidate IDs, timestamp, identity context, test specification and acceptance criteria.
- Per-test status, mismatch counts, row counts, definition hashes where applicable. Default results omit raw returned business values.
- Separate expected changes from unexplained discrepancies; identify checks Not run.
- Release recommendation with remaining validation actions, not a declaration of production readiness without coverage.

## Definition of done
All mandatory checks have evidence, comparison parameters and a status. CLI exit codes 0 passed, 1 failed, 2 not run/error; inspect individual statuses if mixed. Never report a failed or skipped test as passed.
