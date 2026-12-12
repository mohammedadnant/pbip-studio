---
name: powerbi-assessment
description: Assess Power BI estates, workspaces or local PBIP projects for inventory, metadata coverage, dependencies, usage, model and report quality, governance and Fabric readiness. Use for read-only health checks and evidence-based assessment; not for editing or deploying reports.
---

# Power BI assessment

## Outcome
Produce an evidence-backed inventory and prioritized assessment with a precise scope, coverage and limitations. Never infer that inaccessible content is absent.

## Workflow
1. Establish target: local PBIP folder, named workspace IDs, or tenant-wide administrator scope. Resolve identifiers from authoritative listings; do not guess. Confirm intended tenant and identity before any live access. Tenant-wide scan and optional detailed definition/usage collection must be explicitly authorized. Do not broaden scope silently.
2. For semantic-model inspection, load Microsoft's installed [semantic-model-authoring skill](https://github.com/microsoft/skills-for-fabric/tree/main/skills/semantic-model-authoring) and its review-model workflow. For report definitions use [powerbi-report-cli](https://github.com/microsoft/skills-for-fabric/tree/main/skills/powerbi-report-cli) management mode (retrieval only). For catalog/governance, consult [onelake-catalog-cli](https://github.com/microsoft/skills-for-fabric/tree/main/skills/onelake-catalog-cli) and [fabric-policies-cli](https://github.com/microsoft/skills-for-fabric/tree/main/skills/fabric-policies-cli) where installed. Respect upstream authentication, telemetry and operation boundaries. Do not install software without permission.
3. Read [runtime guide](../_shared/RUNTIME.md). From the repository root, use the commands below. If only this skill is installed, locate the separately installed PBIP Studio runtime or explain that it is required; do not fabricate results.
4. Collect a snapshot using local files or the authorized Power BI API route. Use the least privilege necessary. Default user mode is limited to accessible workspaces; admin mode is distinct. Full report definitions require item read/write access despite retrieval being read-only. Do not change permissions.
5. Run the assessment command. Inspect the coverage and collection issues before describing findings. Supplement only through available upstream tools: model best practices, relationships, DAX, refresh history, sharing, RLS/OLS, sensitivity labels and Fabric readiness. If unsupported, mark Not assessed. Do not assume the local TMDL file index is a full parser.
6. Report inventory, coverage, severity, evidence, impact and suggested actions. Use the same snapshot for the rationalization skill; retain only in an approved local location.

## Commands
~~~sh
python -m pbip_skills scan-local ./projects --out .pbip-assessment/local.json
python -m pbip_skills assess .pbip-assessment/local.json --out .pbip-assessment/assessment.json
# Live, explicitly authorized; substitute real tenant/workspace IDs:
az login --tenant TENANT_UUID
python -m pbip_skills scan-cloud --tenant TENANT_UUID --mode user --workspace WORKSPACE_UUID --out .pbip-assessment/user.json
# Admin scan, only when authorized:
python -m pbip_skills scan-cloud --tenant TENANT_UUID --mode admin --usage-days 7 --out .pbip-assessment/admin.json
~~~
Optional --governance requests aggregate access counts on an admin scan (no individual identifiers stored). Optional --deep-reports attempts PBIR retrieval for the selected scope; report access failures. Use --workspace repeatedly to restrict collection. The runtime does not send results to an LLM.

## Deliverables
- Scope/identity and scan date; counts of discovered workspaces, reports, models, dashboards/dataflows.
- Coverage: definition retrieval, schema availability, activity observation window, partial failures.
- Findings table: ID, severity, observed evidence, business impact, recommendation and validation required.
- Optional executive Markdown, spreadsheet or HTML from the evidence, without inventing findings; keep sensitive metadata local by default.
- Explicitly list security, performance, readiness and lineage checks not performed. Do not claim a health score without an agreed scoring methodology.

## Definition of done
Commands completed, results read, coverage reconciled, and evidence cited by snapshot path/item ID. All unknowns distinguished from confirmed risks. No mutation, refresh or publication.
