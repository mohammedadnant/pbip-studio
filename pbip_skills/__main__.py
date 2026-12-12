"""Run with python -m pbip_skills from repository root (Python 3.10+)."""
import argparse
import json
import sys
from pathlib import Path
from . import engine
from .cloud import Client, cloud_scan, dax_rows, APIError


def emit(value, path):
    engine.write_json(path,value)
    print("Wrote",path)


def main(argv=None):
    p=argparse.ArgumentParser(description="Read-only PBIP Studio community skills")
    sp=p.add_subparsers(dest="command",required=True)
    local=sp.add_parser("scan-local")
    local.add_argument("root")
    local.add_argument("--out",required=True)
    scan=sp.add_parser("scan-cloud")
    scan.add_argument("--tenant",required=True)
    scan.add_argument("--mode",choices=["user","admin"],required=True)
    scan.add_argument("--workspace",action="append")
    scan.add_argument("--deep-reports",action="store_true")
    scan.add_argument("--usage-days",type=int,default=0,choices=range(28))
    scan.add_argument("--governance",action="store_true",help="Admin-only aggregate artifact access summaries")
    scan.add_argument("--out",required=True)
    for name in ("assess","rationalize"):
        a=sp.add_parser(name)
        a.add_argument("snapshot")
        a.add_argument("--out",required=True)
        if name=="rationalize":
            a.add_argument("--threshold",type=float,default=.8)
            a.add_argument("--max-pairs",type=int,default=500000)
            a.add_argument("--limit",type=int,default=200)
    t=sp.add_parser("compare-rows")
    t.add_argument("baseline"); t.add_argument("candidate")
    t.add_argument("--key",action="append"); t.add_argument("--abs-tol",type=float,default=0)
    t.add_argument("--rel-tol",type=float,default=0); t.add_argument("--out",required=True)
    d=sp.add_parser("compare-definitions")
    d.add_argument("baseline"); d.add_argument("candidate")
    d.add_argument("--baseline-id",required=True); d.add_argument("--candidate-id",required=True)
    d.add_argument("--kind",choices=["reports","models"],required=True)
    d.add_argument("--out",required=True)
    q=sp.add_parser("test-dax")
    q.add_argument("suite"); q.add_argument("--tenant",required=True)
    q.add_argument("--out",required=True)
    a=p.parse_args(argv)
    try:
        if Path(a.out).exists():
            raise ValueError("Output exists; choose a new path")
        if a.command=="scan-local":
            value=engine.local_scan(a.root)
        elif a.command=="scan-cloud":
            if (a.usage_days or a.governance) and a.mode!="admin":
                raise ValueError("Usage and governance flags require admin mode")
            value=cloud_scan(Client(a.tenant),a.mode,a.workspace,a.deep_reports,a.usage_days,a.governance)
        elif a.command=="assess":
            value=engine.assessment(engine.load_snapshot(a.snapshot))
        elif a.command=="rationalize":
            value=engine.rationalize(engine.load_snapshot(a.snapshot),a.threshold,a.max_pairs,a.limit)
        elif a.command=="compare-rows":
            value=engine.compare_rows(engine.read_json(Path(a.baseline)),engine.read_json(Path(a.candidate)),
                                      a.abs_tol,a.rel_tol,a.key)
        elif a.command=="compare-definitions":
            def find(path,id_):
                return next(x for x in engine.load_snapshot(path)[a.kind] if x["id"]==id_)
            value=engine.compare_definitions(find(a.baseline,a.baseline_id),find(a.candidate,a.candidate_id))
        else:
            suite=engine.read_json(Path(a.suite))
            c=Client(a.tenant)
            results=[]
            for test in suite["tests"]:
                try:
                    left=dax_rows(c,suite["baseline"],test["query"])
                    right=dax_rows(c,suite["candidate"],test.get("candidate_query",test["query"]))
                    res=engine.compare_rows(left,right,test.get("abs_tol",0),test.get("rel_tol",0),test.get("keys"))
                    if not left and not right and not test.get("allow_empty",False):
                        res={"status":"not-run","reason":"empty-results"}
                except (APIError,ValueError,KeyError,TypeError) as exc:
                    res={"status":"not-run","reason":type(exc).__name__}
                results.append({"name":test["name"],**res})
            if not results:
                raise ValueError("Suite has no tests")
            value={"results":results,"note":"Compare like-for-like filters, identity, source data and time."}
        emit(value,a.out)
        if value.get("status")=="failed" or any(r["status"]=="failed" for r in value.get("results",[])):
            return 1
        if value.get("status")=="not-run" or any(r["status"]=="not-run" for r in value.get("results",[])):
            return 2
        return 0
    except (ValueError, OSError, APIError, KeyError, StopIteration, TypeError) as e:
        print("Error:",str(e),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
