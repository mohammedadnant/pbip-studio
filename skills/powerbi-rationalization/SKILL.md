---
name: powerbi-rationalization
description: Identify duplicate or similar Power BI reports and semantic models, conflicting KPI definitions, low recorded usage and consolidation or retirement review candidates across an assessed estate. Use before modernization, migration or cleanup. Never automatically delete or rebind content.
---

# Power BI rationalization

## Outcome
Create a defensible retain/merge/optimize/retirement-review plan, with evidence and explicit uncertainty.

## Workflow
1. Load [powerbi-assessment](../powerbi-assessment/SKILL.md) if no current snapshot exists; reuse the collected snapshot. Read [runtime guide](../_shared/RUNTIME.md). Require tenant, scope and observation period to match the request.
2. Run the deterministic similarity engine; default threshold 0.80 is a heuristic, not a validated probability. Require both report definition and usable field/visual signatures. Incomplete definitions are not comparable. Compare within explicit pair budget; scope large estates rather than silently sample.
3. Interpret exact captured definition fingerprints separately from near-similarity. Same model binding is supporting evidence, never sufficient to infer duplicates. Compare model definition fingerprints when captured and same-name KPI expression hashes where scanner metadata allows. Text differences require human review; identical DAX may mean different things on different models.
4. Treat zero recorded views only as a review candidate with sufficient complete observation days. Check seasonal usage, subscriptions, app distribution, embedding, ownership, security, external dependencies, newly created reports and delayed activity. Missing or partial usage is unknown. Never mark a report as safe to remove based on log absence.
5. For deeper dependency and model checks, load Microsoft [semantic-model-authoring](https://github.com/microsoft/skills-for-fabric/tree/main/skills/semantic-model-authoring) review-model and [powerbi-report-cli](https://github.com/microsoft/skills-for-fabric/tree/main/skills/powerbi-report-cli) authoring/management references, using inspection only. Avoid claiming unused columns/measures without full dependency evidence, including indirect references, RLS, field parameters, calculation groups and external consumers.
6. Generate a prioritized action plan and ask the business owner to confirm consolidation or retirement. Do not modify reports. Any future approved transformation uses separate authoring workflows, then powerbi-regression-testing.

## Commands
~~~sh
python -m pbip_skills rationalize .pbip-assessment/admin.json --threshold 0.8 --out .pbip-assessment/rationalization.json
~~~
Optional --max-pairs controls computation budget; --limit controls returned candidates, not total counts. Use a new output path on each run.

## Deliverables
- Similar report pairs: IDs, structural score, same-model flag, definition fingerprint match, evidence limitations.
- Exact captured model definition candidates, matching scanner schema fingerprints (not semantic equivalence) and possible KPI conflicts.
- Zero-view candidates only with documented complete observation window; known model-to-report dependencies.
- Retain/merge/optimize/retirement-review recommendations, owner, business rationale, risk, validation and estimated benefit if defensible.
- Explicitly identify excluded assets and unknown dependencies. No automatic retirements, deletion or publishing.

## Definition of done
Show eligible and excluded report counts, threshold, comparison scope, activity coverage and candidate evidence. Treat all classifications as proposals until approved.
