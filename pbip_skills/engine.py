"""Local metadata extraction and deterministic analysis. No LLM or network."""
import hashlib
import itertools
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def snapshot(scope):
    return dict(schema_version=1, scope=scope, collected_at=now(), workspaces=[],
                reports=[], models=[], other_items=[], issues=[], usage=None)


def issue(s, target, code):
    s["issues"].append({"target": target, "code": code})


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Never overwrite an existing assessment or baseline.
    with p.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def load_snapshot(path):
    s = read_json(Path(path))
    if s.get("schema_version") != 1:
        raise ValueError("Unsupported snapshot schema")
    for field in ("reports", "models", "workspaces", "issues", "other_items"):
        if not isinstance(s.get(field), list):
            raise ValueError("Invalid snapshot: " + field)
    for field in ("reports", "models"):
        ids = [x["id"] for x in s[field]]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate IDs in " + field)
    return s


def refs(node):
    """Recognize explicit PBIR semantic expressions, not inferred DAX dependencies."""
    found = set()
    if isinstance(node, dict):
        for kind in ("Column", "Measure"):
            expr = node.get(kind)
            if isinstance(expr, dict):
                source = expr.get("Expression", {}).get("SourceRef", {})
                entity, prop = source.get("Entity"), expr.get("Property")
                if isinstance(entity, str) and isinstance(prop, str):
                    found.add((kind, entity, prop))
        for value in node.values():
            found.update(refs(value))
    elif isinstance(node, list):
        for value in node:
            found.update(refs(value))
    return found


def report_metadata(parts):
    """Input: relative PBIR definition paths -> decoded JSON objects."""
    pages, visuals, fields, shapes = [], [], set(), []
    errors = []
    for path, doc in sorted(parts.items()):
        if not isinstance(doc, dict):
            errors.append(path)
            continue
        if re.fullmatch(r"definition/pages/[^/]+/page.json", path):
            pages.append({"id": path.split("/")[2], "name": doc.get("displayName")})
        elif re.fullmatch(r"definition/pages/[^/]+/visuals/[^/]+/visual.json", path):
            v = doc.get("visual") or {}
            if not isinstance(v, dict):
                errors.append(path)
                continue
            vr = sorted(refs(doc))
            kind = v.get("visualType")
            visuals.append({"id": path, "type": kind, "fields": vr})
            fields.update(vr)
            # Ignore layout/formatting only for similarity, not definition fingerprint.
            shapes.append(digest([kind, vr, digest(v.get("query", {})),
                                  digest(doc.get("filterConfig", {}))]))
        fields.update(refs(doc))
    page_ids = {p["id"] for p in pages}
    orphan = any(v["id"].split("/")[2] not in page_ids for v in visuals)
    status = "parsed-pbir" if pages and not errors and not orphan else "partial"
    return dict(definition_status=status, pages=pages, visuals=visuals,
                fields=sorted(fields), visual_signatures=sorted(shapes),
                definition_hash=digest(parts) if status == "parsed-pbir" else None,
                parse_errors=len(errors) + int(orphan))


def local_scan(root):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("Project root must be a directory")
    s = snapshot({"mode": "local", "name": root.name})
    dirs = [root] + sorted(p for p in root.rglob("*") if p.is_dir()
                            and not p.is_symlink()
                            and not {".git", ".pbi", ".venv", "node_modules"}.intersection(
                                p.relative_to(root).parts))
    def rel(p):
        return p.relative_to(root).as_posix()
    models = [p for p in dirs if p.name.endswith(".SemanticModel")]
    reports = [p for p in dirs if p.name.endswith(".Report")]
    model_paths = {p.resolve(): rel(p) for p in models}
    workspaces = {}
    for p in models + reports:
        w = rel(p.parent) if p != root else "."
        workspaces[w] = {"id": w, "name": p.parent.name}
        if p in models:
            files = sorted((p / "definition").rglob("*.tmdl"))
            tables = []
            hashes = {}
            for f in files:
                try:
                    content = f.read_text(encoding="utf-8-sig")
                    hashes[f.relative_to(p).as_posix()] = digest(content)
                    if f.parent.name == "tables":
                        # Names are file stems; not an authoritative TMDL parser.
                        tables.append({"name": f.stem, "columns": None, "measures": None})
                except (OSError, UnicodeError):
                    issue(s, rel(p), "tmdl-read-failed")
            complete = bool(files) and len(hashes) == len(files)
            s["models"].append(dict(id=rel(p), workspace_id=w,
                name=p.name.removesuffix(".SemanticModel"), tables=tables,
                schema_status="local-tmdl-file-index" if complete else "unknown",
                definition_hash=digest(hashes) if complete else None))
        else:
            parts, bad = {}, False
            for f in sorted((p / "definition").rglob("*.json")):
                try:
                    parts[f.relative_to(p).as_posix()] = read_json(f)
                except (OSError, ValueError, UnicodeError):
                    bad = True
                    issue(s, rel(p), "pbir-json-read-failed")
            meta = report_metadata(parts)
            if bad:
                meta.update(definition_status="partial", definition_hash=None)
            mid = None
            try:
                link = read_json(p / "definition.pbir").get("datasetReference", {})
                path = (link.get("byPath") or {}).get("path")
                if path:
                    mid = model_paths.get((p / path).resolve())
            except (OSError, ValueError, AttributeError):
                issue(s, rel(p), "model-link-unavailable")
            s["reports"].append(dict(id=rel(p), workspace_id=w,
                name=p.name.removesuffix(".Report"), model_id=mid, **meta))
    s["workspaces"] = list(workspaces.values())
    if not models and not reports:
        issue(s, root.name, "no-supported-projects-found")
    return s


def assessment(s):
    reports, models = s["reports"], s["models"]
    model_ids = {m["id"] for m in models}
    findings = []
    for item in s["workspaces"]+reports+models:
        access=item.get("access_summary") or {}
        if access.get("guest_marker_count",0):
            findings.append({"id":item["id"],"type":"guest-marker-review",
                             "severity":"review","count":access["guest_marker_count"]})
    for m in models:
        if m.get("relationship_count")==0 and len(m.get("tables") or [])>1:
            findings.append({"id":m["id"],"type":"multi-table-no-reported-relationships",
                             "severity":"review","note":"Disconnected tables may be intentional."})
        tables=m.get("tables") or []
        if tables and all(isinstance(t.get("measures"),list) for t in tables):
            if not any(t["measures"] for t in tables):
                findings.append({"id":m["id"],"type":"no-explicit-measures-returned",
                                 "severity":"review","note":"Check implicit or hidden calculations."})
    for r in reports:
        if r.get("model_id") and r["model_id"] not in model_ids:
            findings.append({"id": r["id"], "type": "model-outside-inventory",
                             "severity": "review"})
        if r.get("definition_status") != "parsed-pbir":
            findings.append({"id": r["id"], "type": "report-definition-not-inspected",
                             "severity": "coverage"})
    for m in models:
        if m.get("schema_status") not in ("scanner-tables-returned", "local-tmdl-file-index"):
            findings.append({"id": m["id"], "type": "model-schema-unavailable",
                             "severity": "coverage"})
    return dict(scope=s["scope"], collected_at=s["collected_at"],
                counts=dict(workspaces=len(s["workspaces"]), reports=len(reports),
                            models=len(models), other_items=len(s["other_items"])),
                coverage=dict(report_definitions=sum(r.get("definition_status")=="parsed-pbir" for r in reports),
                              scanner_models=sum(m.get("schema_status")=="scanner-tables-returned" for m in models),
                              local_tmdl_indexes=sum(m.get("schema_status")=="local-tmdl-file-index" for m in models),
                              usage_days=len((s.get("usage") or {}).get("complete_days", [])),
                              access_summaries=sum(x.get("access_summary") is not None for x in s["workspaces"]+reports+models)),
                findings=findings, collection_issues=s["issues"],
                note="Counts describe collected evidence only; no overall health score or complete tenant claim.")


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a or b else None


def multiset_similarity(a, b):
    a, b = Counter(a), Counter(b)
    total = sum((a | b).values())
    return sum((a & b).values()) / total if total else None


def report_similarity(a, b):
    if a.get("definition_status") != "parsed-pbir" or b.get("definition_status") != "parsed-pbir":
        return None
    fields = jaccard(map(tuple, a.get("fields", [])), map(tuple, b.get("fields", [])))
    visuals = multiset_similarity(a.get("visual_signatures", []), b.get("visual_signatures", []))
    # Missing signals are not matches. Require both evidence types.
    if fields is None or visuals is None:
        return None
    return round(0.6 * fields + 0.4 * visuals, 6)


def model_schema_fingerprint(model):
    """Candidate fingerprint, not proof of semantic equivalence."""
    tables=model.get("tables")
    relationships=model.get("relationships")
    if not tables or not isinstance(relationships,list):
        return None
    normalized=[]
    for t in tables:
        if not isinstance(t.get("columns"),list) or not isinstance(t.get("measures"),list):
            return None
        if not all(c.get("name") and c.get("type") for c in t["columns"]):
            return None
        if not all(m.get("expression_hash") for m in t["measures"]):
            return None
        normalized.append([t["name"], sorted((c["name"],c["type"]) for c in t["columns"]),
                           sorted((m["name"],m["expression_hash"]) for m in t["measures"])])
    return digest([sorted(normalized,key=lambda x:x[0]),sorted(digest(r) for r in relationships)])


def rationalize(s, threshold=0.8, max_pairs=500000, limit=200):
    if not 0 <= threshold <= 1 or max_pairs < 1 or limit < 1:
        raise ValueError("Invalid comparison parameters")
    reports = s["reports"]
    eligible = sorted((r for r in reports if r.get("definition_status")=="parsed-pbir"),
                      key=lambda r: r["id"])
    total = len(eligible) * (len(eligible) - 1) // 2
    if total > max_pairs:
        raise ValueError("Pair budget exceeded; scope the snapshot or increase --max-pairs explicitly")
    pairs, comparable = [], 0
    for a, b in itertools.combinations(eligible, 2):
        score = report_similarity(a, b)
        if score is not None:
            comparable += 1
            if score >= threshold:
                pairs.append(dict(a=a["id"], b=b["id"], similarity=score,
                    same_model=bool(a.get("model_id") and a["model_id"]==b.get("model_id")),
                    same_definition=bool(a.get("definition_hash") and
                                         a["definition_hash"]==b.get("definition_hash")),
                    recommendation="business-owner-consolidation-review"))
    pairs.sort(key=lambda x: (-x["similarity"], x["a"], x["b"]))
    models = defaultdict(list)
    schemas = defaultdict(list)
    kpis = defaultdict(list)
    for m in s["models"]:
        if m.get("definition_hash"):
            models[m["definition_hash"]].append(m["id"])
        fingerprint=model_schema_fingerprint(m)
        if fingerprint:
            schemas[fingerprint].append(m["id"])
        for table in m.get("tables") or []:
            for measure in table.get("measures") or []:
                if measure.get("expression_hash"):
                    kpis[measure["name"].casefold()].append(
                        {"model": m["id"], "table": table["name"], **measure})
    conflicts = [{"name": n, "definitions": v}
                 for n, v in sorted(kpis.items())
                 if len({x["expression_hash"] for x in v}) > 1 and
                    len({x["model"] for x in v}) > 1]
    usage = s.get("usage") or {}
    days = sorted(set(usage.get("complete_days", [])))
    observed = usage.get("views", {})
    # Absence in activity logs is not proof of disuse. No local or partial-day inference.
    low = [{"id": r["id"], "recorded_views": observed.get(r["id"], 0),
            "recommendation": "owner-review-not-delete"}
           for r in reports if len(days) >= 7 and usage.get("complete_window") is True
           and r["id"] not in usage.get("excluded_report_ids", [])
           and observed.get(r["id"], 0) == 0]
    dependencies = defaultdict(list)
    for r in reports:
        if r.get("model_id"):
            dependencies[r["model_id"]].append(r["id"])
    return dict(scope=s["scope"], threshold=threshold, eligible_reports=len(eligible),
                total_reports=len(reports), evaluated_pairs=total, comparable_pairs=comparable,
                matching_pairs=len(pairs), report_candidates=pairs[:limit],
                identical_definition_model_candidates=[v for v in models.values() if len(v)>1],
                matching_model_schema_candidates=[v for v in schemas.values() if len(v)>1],
                kpi_conflict_candidates=conflicts[:limit], zero_view_candidates=low[:limit],
                usage_complete_days=days, known_model_dependents=dict(dependencies),
                limitations=["Structural similarity is not business equivalence.",
                             "KPI hashes detect textual differences, not semantic equivalence.",
                             "Unused columns/measures and complete lineage are not implemented.",
                             "Review subscriptions, security, seasonal usage and external dependencies before action."])


def compare_rows(a, b, abs_tol=0.0, rel_tol=0.0, keys=None):
    """Compare ordered rows, or align by explicit unique keys; do not return data values."""
    if (not math.isfinite(abs_tol) or not math.isfinite(rel_tol)
            or abs_tol < 0 or rel_tol < 0):
        raise ValueError("Tolerances must be finite and nonnegative")
    if not isinstance(a, list) or not isinstance(b, list) or not all(
            isinstance(x, dict) for x in a+b):
        raise ValueError("Expected lists of row objects")
    if keys:
        def index(rows):
            result = {}
            for row in rows:
                k = json.dumps([row[key] for key in keys], sort_keys=True, allow_nan=False)
                if k in result:
                    raise ValueError("Nonunique comparison key")
                result[k] = row
            return result
        aa, bb = index(a), index(b)
        missing = len(aa.keys()-bb.keys()) + len(bb.keys()-aa.keys())
        pairs = [(aa[k], bb[k]) for k in sorted(aa.keys() & bb.keys())]
    else:
        missing = abs(len(a)-len(b))
        pairs = list(zip(a,b))
    differences = 0
    for left, right in pairs:
        if left.keys() != right.keys():
            differences += 1
            continue
        for k, v in left.items():
            w = right[k]
            numeric = type(v) in (int,float) and type(w) in (int,float)
            if numeric:
                equal = math.isclose(v,w,abs_tol=abs_tol,rel_tol=rel_tol)
            else:
                equal = type(v) is type(w) and v == w
            differences += int(not equal)
    return dict(status="passed" if not missing and not differences else "failed",
                baseline_rows=len(a), candidate_rows=len(b), unmatched_rows=missing,
                differing_cells_or_schemas=differences)


def compare_definitions(a, b):
    if not a.get("definition_hash") or not b.get("definition_hash"):
        return {"status":"not-run", "reason":"definition-unavailable"}
    return {"status":"passed" if a["definition_hash"]==b["definition_hash"] else "failed",
            "baseline_hash":a["definition_hash"], "candidate_hash":b["definition_hash"],
            "note":"Exact captured definition comparison; intentional changes require a separate acceptance test."}
