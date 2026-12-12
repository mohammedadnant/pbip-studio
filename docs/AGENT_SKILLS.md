# PBIP Studio — Community Agent Skills (Phase 1 prototype)

This feature branch adds an independent, read-only toolkit. The legacy Windows application is preserved. No custom UI or commercial product is included.

## Start
~~~sh
git clone --branch feature/powerbi-agent-skills https://github.com/mohammedadnant/pbip-studio.git
cd pbip-studio
python -m pbip_skills --help
python -m unittest discover -s tests/agent_skills -v
~~~
Use Python 3.10+. For agent usage, point the local coding agent at the relevant SKILL.md and the repository root; automatic marketplace discovery/configuration is not yet packaged. Install official Microsoft skills separately using the upstream instructions if the host supports them.

## Offline demo
~~~sh
python -m pbip_skills scan-local examples/agent-skills/projects --out .pbip-assessment/demo.json
python -m pbip_skills assess .pbip-assessment/demo.json --out .pbip-assessment/assessment.json
python -m pbip_skills rationalize .pbip-assessment/demo.json --out .pbip-assessment/rationalization.json
python -m pbip_skills compare-rows examples/agent-skills/baseline.json examples/agent-skills/candidate.json --key Region --abs-tol 0.01 --out .pbip-assessment/regression.json
~~~
The fixture contains synthetic report definitions for parser exercises, not a deployable PBIP project. Row comparison is intentionally failing for one region, so its exit code should be 1.

## Skills
- [Assessment](../skills/powerbi-assessment/SKILL.md)
- [Rationalization](../skills/powerbi-rationalization/SKILL.md)
- [Regression testing](../skills/powerbi-regression-testing/SKILL.md)
- [Runtime guide](../skills/_shared/RUNTIME.md)

## Scope and maturity
| Implemented prototype | Not implemented / needs validation |
|---|---|
| Local PBIR metadata, TMDL file fingerprints | Complete TMDL parsing and legacy PBIX |
| User/admin API inventory, scanner calls, aggregate access summary and basic evidence-based review rules | Live Pro/PPU/Fabric tenant verification; tenant settings and identity edge cases |
| Optional report-definition LRO retrieval | All report formats, schema validation, runtime visual checks |
| Aggregate activity events | Historical storage, unique users, page-level usage, subscriptions |
| Deterministic report similarity | Full column lineage, unused objects, near-duplicate semantic models |
| Exact local model definition fingerprints, scanner schema fingerprints and KPI hashes | Semantic equivalence, semantic model definition download |
| DAX query suite / row comparisons and definition hashes | Performance benchmarks, RLS impersonation, automated screenshot diff |
| JSON outputs | Polished Excel, HTML, PDF generation and scoring methodology |
| Standard SKILL.md | Host-specific plugin manifests, standalone MCP server, upstream PR |

The existing source has a TMDL regex parser, Fabric CLI wrapper and service-principal REST client. These were inspected as design references. The new runtime keeps separate read-only adapters (no GUI dependencies or client-secret requirement), uses the same PBIR/TMDL folder conventions, and avoids changing existing modules. Reuse of existing parser logic should follow parser tests rather than silently trusting regex counts or adding GUI dependencies.

Production gates: verify delegated and admin access on a Pro-only test workspace; validate against full Microsoft schemas; test actual scan pagination, throttling, missing permissions, query caps and result errors; review data retention and security; confirm host activation in Copilot, Codex and Claude Code. Keep all production operations read-only until validated.
