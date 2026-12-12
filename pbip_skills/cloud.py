"""Read-only Power BI collection via the user's existing Azure CLI sign-in."""
import base64
import json
import subprocess
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from uuid import UUID
from .engine import snapshot, issue, digest, report_metadata

PBI = "https://api.powerbi.com/v1.0/myorg"
FABRIC = "https://api.fabric.microsoft.com/v1"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class APIError(RuntimeError):
    pass


def uid(value):
    return str(UUID(str(value)))


class Client:
    def __init__(self, tenant):
        self.tenant = uid(tenant)
        self.tokens = {}
        self.opener = build_opener(NoRedirect())

    def token(self, host):
        cached = self.tokens.get(host)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        import shutil
        az = shutil.which("az")
        if not az:
            raise APIError("Azure CLI not installed")
        resource = ("https://analysis.windows.net/powerbi/api" if host=="api.powerbi.com"
                    else "https://api.fabric.microsoft.com")
        # Azure CLI is called without shell=True or user-controlled executable arguments.
        try:
            p = subprocess.run([az, "account", "get-access-token", "--tenant", self.tenant,
                                "--resource", resource, "--output", "json"],
                               capture_output=True, text=True, check=True, timeout=60)
            t = json.loads(p.stdout)["accessToken"]
        except (subprocess.SubprocessError, ValueError, KeyError, OSError):
            raise APIError("Azure CLI token unavailable; sign in to the selected tenant") from None
        self.tokens[host] = (t, time.monotonic()+240)
        return t

    def request(self, url, method="GET", body=None):
        u = urlparse(url)
        if (u.scheme != "https" or u.netloc not in
                ("api.powerbi.com","api.fabric.microsoft.com") or u.fragment):
            raise APIError("Unexpected API destination")
        if method not in ("GET","POST"):
            raise APIError("Read-only client")
        for attempt in range(4):
            headers = {"Authorization":"Bearer "+self.token(u.netloc),
                       "Content-Type":"application/json"}
            if u.netloc=="api.fabric.microsoft.com":
                headers["x-ms-fabric-skill"]="pbip-studio-community"
            req = Request(url, headers=headers, method=method,
                          data=json.dumps(body).encode() if body is not None else None)
            try:
                with self.opener.open(req, timeout=90) as response:
                    return response.status, response.headers, json.loads(response.read() or b"{}")
            except HTTPError as e:
                if e.code == 401 and attempt == 0:
                    self.tokens.pop(u.netloc,None)
                    continue
                if e.code in (429,502,503,504) and attempt < 3:
                    try:
                        delay = float(e.headers.get("Retry-After",2**attempt))
                    except ValueError:
                        delay = 2**attempt
                    if delay > 120:
                        raise APIError("Retry-After exceeds interactive budget") from None
                    time.sleep(max(1,delay))
                    continue
                raise APIError("HTTP "+str(e.code)) from None
            except (OSError, ValueError):
                raise APIError("API transport or JSON error") from None
        raise APIError("Request retry limit exceeded")

    def get(self, url):
        return self.request(url)[2]

    def pages(self,url,key="value",next_key="@odata.nextLink"):
        seen=set()
        while url:
            if url in seen:
                raise APIError("Pagination loop")
            seen.add(url)
            data=self.get(url)
            if not isinstance(data.get(key),list):
                raise APIError("Missing API result collection: "+key)
            yield from data[key]
            url=data.get(next_key)

    def definition(self,wid,rid):
        url=f"{FABRIC}/workspaces/{uid(wid)}/reports/{uid(rid)}/getDefinition?format=PBIR"
        status,h,data=self.request(url,"POST")
        if status==202:
            op=uid(h.get("x-ms-operation-id"))
            for _ in range(60):
                try:
                    delay=float(h.get("Retry-After",2))
                except ValueError:
                    delay=2
                if delay>60:
                    raise APIError("Definition poll delay exceeds budget")
                time.sleep(max(1,delay))
                _,h,state=self.request(f"{FABRIC}/operations/{op}")
                if state.get("status")=="Succeeded":
                    data=self.get(f"{FABRIC}/operations/{op}/result")
                    break
                if state.get("status") in ("Failed","Cancelled"):
                    raise APIError("Definition operation failed")
            else:
                raise APIError("Definition operation timed out")
        parts={}
        for part in data.get("definition",{}).get("parts",[]):
            name=part.get("path","")
            if name.startswith("definition/") and name.endswith(".json"):
                if part.get("payloadType")!="InlineBase64":
                    raise APIError("Unsupported definition payload")
                parts[name]=json.loads(base64.b64decode(part["payload"],validate=True))
        return report_metadata(parts)


def access_summary(item):
    users=item.get("users")
    if not isinstance(users,list):
        return None
    roles=Counter()
    guests=0
    for user in users:
        role=next((v for k,v in user.items() if k.endswith("AccessRight")
                   and isinstance(v,str)), "Unknown")
        roles[role]+=1
        guests+=int("#EXT#" in str(user.get("identifier","")).upper())
    return {"principal_count":len(users),"roles":dict(roles),"guest_marker_count":guests}


def add_workspace(s,w):
    wid=w["id"]
    s["workspaces"].append({"id":wid,"name":w.get("name"),
                            "capacity_id":w.get("capacityId"),"type":w.get("type"),
                            "access_summary":access_summary(w)})
    for r in w.get("reports",[]):
        s["reports"].append({"id":r["id"],"workspace_id":wid,"name":r.get("name"),
                             "model_id":r.get("datasetId"),"report_type":r.get("reportType"),
                             "definition_status":"not-requested","access_summary":access_summary(r),
                             "created_at":r.get("createdDateTime")})
    for m in w.get("datasets",[]):
        tables=m.get("tables")
        result=[]
        for t in tables or []:
            cols=t.get("columns")
            measures=t.get("measures")
            result.append({"name":t.get("name"),
                           "columns":[{"name":c.get("name"),"type":c.get("dataType")}
                                      for c in cols] if isinstance(cols,list) else None,
                           "measures":[{"name":v.get("name"),
                                        "expression_hash":digest(v["expression"]) if isinstance(v.get("expression"),str) else None}
                                       for v in measures if v.get("name")] if isinstance(measures,list) else None})
        s["models"].append({"id":m["id"],"workspace_id":wid,"name":m.get("name"),
                            "tables":result if isinstance(tables,list) else None,
                            "schema_status":"scanner-tables-returned" if isinstance(tables,list) and tables else "unknown",
                            "is_refreshable":m.get("isRefreshable"),
                            "sensitivity_label_id":(m.get("sensitivityLabel") or {}).get("labelId"),
                            ""relationship_count":len(m["relationships"]) if isinstance(m.get("relationships"),list) else None,
                            "relationships":[{k:r.get(k) for k in ("fromTable","fromColumn","toTable","toColumn","isActive","crossFilteringBehavior","fromCardinality","toCardinality")} for r in m["relationships"]] if isinstance(m.get("relationships"),list) else None,
                            "access_summary":access_summary(m),
                            "datasource_count":len(m["datasourceUsages"]) if isinstance(m.get("datasourceUsages"),list) else None})
    for key in ("dashboards","dataflows"):
        for item in w.get(key,[]):
            s["other_items"].append({"id":item["id"],"workspace_id":wid,"type":key,"name":item.get("name")})


def activity_pages(c,url):
    seen=set()
    while url:
        if url in seen:
            raise APIError("Activity pagination loop")
        seen.add(url)
        data=c.get(url)
        if not isinstance(data.get("activityEventEntities"),list):
            raise APIError("Missing activity events")
        yield from data["activityEventEntities"]
        url=data.get("continuationUri")
        if not url and data.get("continuationToken"):
            url=PBI+"/admin/activityevents?"+urlencode(
                {"continuationToken":data["continuationToken"]})


def collect_usage(c,s,days):
    if not 1<=days<=27:
        raise ValueError("Use 1–27 completed UTC days")
    today=datetime.now(timezone.utc).date()
    complete,counts,excluded=[],Counter(),set()
    for offset in range(days,0,-1):
        day=today-timedelta(days=offset)
        start=day.isoformat()+"T00:00:00.000Z"
        end=day.isoformat()+"T23:59:59.999Z"
        url=PBI+"/admin/activityevents?"+urlencode({"startDateTime":"'"+start+"'",
                                                   "endDateTime":"'"+end+"'",
                                                   "$filter":"Activity eq 'ViewReport'"})
        seen=set()
        daily=Counter()
        try:
            for event in activity_pages(c,url):
                if event.get("Activity")!="ViewReport":
                    continue
                eid=event.get("Id")
                if not eid:
                    raise APIError("ViewReport event missing event ID")
                if eid in seen:
                    continue
                seen.add(eid)
                rid=event.get("ReportId")
                if not rid:
                    raise APIError("ViewReport event missing report ID")
                daily[uid(rid)]+=1
            counts.update(daily)
            complete.append(day.isoformat())
        except (APIError,ValueError) as e:
            issue(s,day.isoformat(),"activity-"+type(e).__name__)
    s["usage"]={"requested_days":days,"complete_days":complete,
                "complete_window":len(complete)==days,
                "views":dict(counts),"excluded_report_ids":list(excluded),
                "note":"Completed UTC-day ViewReport events only; delayed, missing or other consumption is possible."}


def cloud_scan(c, mode, workspace_ids=None, deep=False, usage_days=0, governance=False):
    s=snapshot({"mode":mode,"tenant_id":c.tenant,"workspace_ids":workspace_ids})
    selected={uid(x) for x in workspace_ids or []}
    if mode=="admin":
        ids=[uid(w["id"]) for w in c.get(PBI+"/admin/workspaces/modified")]
        if selected:
            ids=[i for i in ids if i in selected]
        for start in range(0,len(ids),100):
            batch=ids[start:start+100]
            try:
                scan=c.request(PBI+"/admin/workspaces/getInfo?lineage=true&datasourceDetails=true&datasetSchema=true&datasetExpressions=true"+("&getArtifactUsers=true" if governance else ""),
                               "POST",{"workspaces":batch})[2]
                sid=uid(scan["id"])
                for _ in range(120):
                    time.sleep(3)
                    status=c.get(PBI+"/admin/workspaces/scanStatus/"+sid).get("status")
                    if status=="Succeeded":
                        result=c.get(PBI+"/admin/workspaces/scanResult/"+sid)
                        if not isinstance(result.get("workspaces"),list):
                            raise APIError("Missing scanned workspaces")
                        returned=set()
                        for w in result["workspaces"]:
                            if w.get("state") not in (None,"Active"):
                                issue(s,w["id"],"workspace-not-active")
                                continue
                            add_workspace(s,w)
                            returned.add(w["id"])
                        for missing in set(batch)-returned:
                            issue(s,missing,"workspace-not-returned-active")
                        break
                    if status in ("Failed","Cancelled"):
                        raise APIError("Scanner failed")
                else:
                    raise APIError("Scanner timed out")
            except (APIError,KeyError,ValueError) as e:
                for wid in batch:
                    issue(s,wid,"scan-failed-"+type(e).__name__)
    elif mode=="user":
        for w in c.pages(PBI+"/groups"):
            wid=w["id"]
            if selected and wid not in selected:
                continue
            for key in ("reports","datasets","dashboards","dataflows"):
                try:
                    w[key]=list(c.pages(f"{PBI}/groups/{uid(wid)}/{key}"))
                except APIError as e:
                    issue(s,wid,key+"-"+str(e))
            add_workspace(s,w)
    else:
        raise ValueError("Unsupported mode")
    for wid in selected-{w["id"] for w in s["workspaces"]}:
        issue(s,wid,"requested-workspace-not-in-inventory")
    if deep:
        for r in s["reports"]:
            try:
                r.update(c.definition(r["workspace_id"],r["id"]))
            except (APIError,ValueError,TypeError,KeyError) as e:
                r["definition_status"]="unavailable"
                issue(s,r["id"],"definition-"+type(e).__name__)
    if usage_days:
        if mode!="admin":
            raise ValueError("Activity collection requires admin mode")
        collect_usage(c,s,usage_days)
    return s


def dax_rows(c, target, query):
    url=f"{PBI}/groups/{uid(target['workspace_id'])}/datasets/{uid(target['model_id'])}/executeQueries"
    data=c.request(url,"POST",{"queries":[{"query":query}],
                                "serializerSettings":{"includeNulls":True}})[2]
    results=data.get("results",[])
    if data.get("error") or len(results)!=1 or results[0].get("error"):
        raise APIError("DAX result error or unsupported result count")
    tables=results[0].get("tables",[])
    if len(tables)!=1 or tables[0].get("error") or not isinstance(tables[0].get("rows"),list):
        raise APIError("DAX result table unavailable or truncated")
    rows=tables[0]["rows"]
    if len(rows)>=100000 or sum(len(r) for r in rows)>=1000000:
        raise APIError("DAX result reaches service limits; use bounded aggregate queries")
    return rows
