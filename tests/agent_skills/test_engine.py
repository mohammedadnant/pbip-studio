import json
import tempfile
import unittest
from pathlib import Path
from pbip_skills import engine
from pbip_skills.cloud import add_workspace, uid, dax_rows, APIError, activity_pages

ROOT=Path(__file__).resolve().parents[2]
FIXTURE=ROOT/"examples"/"agent-skills"/"projects"


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.s=engine.local_scan(FIXTURE)

    def test_local_fixture(self):
        self.assertEqual(len(self.s["reports"]),2)
        self.assertEqual(len(self.s["models"]),1)
        self.assertEqual(self.s["reports"][0]["model_id"],"Sales.SemanticModel")
        self.assertEqual(self.s["reports"][0]["definition_status"],"parsed-pbir")
        self.assertEqual(self.s["reports"][0]["fields"],[("Measure","Sales","Revenue")])

    def test_assessment_coverage(self):
        a=engine.assessment(self.s)
        self.assertEqual(a["coverage"]["report_definitions"],2)
        self.assertEqual(a["coverage"]["local_tmdl_indexes"],1)
        self.assertEqual(a["coverage"]["usage_days"],0)

    def test_rationalization(self):
        r=engine.rationalize(self.s)
        self.assertEqual(r["matching_pairs"],1)
        self.assertEqual(r["report_candidates"][0]["similarity"],1)
        self.assertTrue(r["report_candidates"][0]["same_model"])
        self.assertEqual(r["zero_view_candidates"],[])

    def test_missing_definition_not_compared(self):
        self.s["reports"][0]["definition_status"]="partial"
        self.assertEqual(engine.rationalize(self.s)["matching_pairs"],0)

    def test_missing_signals_not_equal(self):
        a={"definition_status":"parsed-pbir","fields":[],"visual_signatures":[]}
        self.assertIsNone(engine.report_similarity(a,a))

    def test_pair_budget(self):
        self.s["reports"].append(dict(self.s["reports"][0],id="third"))
        with self.assertRaises(ValueError):
            engine.rationalize(self.s,max_pairs=1)

    def test_partial_usage_not_retirement(self):
        self.s["usage"]={"complete_days":["day"]*7,"complete_window":False,"views":{}}
        self.assertEqual(engine.rationalize(self.s)["zero_view_candidates"],[])

    def test_row_comparison(self):
        a=[{"Region":"A","Value":1.0},{"Region":"B","Value":2}]
        b=[{"Region":"B","Value":2},{"Region":"A","Value":1.005}]
        self.assertEqual(engine.compare_rows(a,b,.01,keys=["Region"])["status"],"passed")
        self.assertEqual(engine.compare_rows(a,b,keys=["Region"])["status"],"failed")

    def test_duplicate_keys_rejected(self):
        with self.assertRaises(ValueError):
            engine.compare_rows([{"k":1},{"k":1}],[],keys=["k"])

    def test_null_boolean_not_numeric(self):
        self.assertEqual(engine.compare_rows([{"a":True}],[{"a":1}])["status"],"failed")
        self.assertEqual(engine.compare_rows([{"a":None}],[{"a":0}])["status"],"failed")

    def test_negative_tolerance(self):
        with self.assertRaises(ValueError):
            engine.compare_rows([],[],-1)

    def test_unavailable_definition_not_run(self):
        self.assertEqual(engine.compare_definitions({}, {})["status"],"not-run")

    def test_output_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"s.json"
            engine.write_json(p,self.s)
            self.assertEqual(engine.load_snapshot(p)["schema_version"],1)
            with self.assertRaises(FileExistsError):
                engine.write_json(p,{})

    def test_scanner_kpi_conflict_and_no_raw_expression(self):
        s=engine.snapshot({"mode":"admin"})
        for i,expr in enumerate(["SUM(Sales[Gross])","SUM(Sales[Net])"]):
            add_workspace(s,{"id":str(i),"datasets":[{"id":str(i),"tables":[
                {"name":"Sales","measures":[{"name":"Revenue","expression":expr}]}]}]})
        self.assertNotIn("SUM(",json.dumps(s))
        self.assertEqual(len(engine.rationalize(s)["kpi_conflict_candidates"]),1)

    def test_scanner_schema_candidates(self):
        s=engine.snapshot({"mode":"admin"})
        for i in range(2):
            add_workspace(s,{"id":str(i),"datasets":[{"id":str(i),"relationships":[],
                "tables":[{"name":"Sales","columns":[{"name":"Amount","dataType":"Double"}],
                "measures":[{"name":"Revenue","expression":"SUM(Sales[Amount])"}]}]}]})
        self.assertEqual(engine.rationalize(s)["matching_model_schema_candidates"],[["0","1"]])

    def test_governance_no_identity_leak(self):
        s=engine.snapshot({"mode":"admin"})
        add_workspace(s,{"id":"w","reports":[{"id":"r","users":[
            {"identifier":"someone#EXT#@example.test","reportUserAccessRight":"Read"}]}]})
        self.assertNotIn("someone",json.dumps(s))
        self.assertEqual(engine.assessment(s)["findings"][0]["type"],"guest-marker-review")

    def test_activity_token_pagination(self):
        class Fake:
            def __init__(self):
                self.calls=[]
            def get(self,url):
                self.calls.append(url)
                if len(self.calls)==1:
                    return {"activityEventEntities":[{"Id":"a"}],"continuationToken":"next"}
                return {"activityEventEntities":[{"Id":"b"}]}
        fake=Fake()
        self.assertEqual([x["Id"] for x in activity_pages(fake,"first")],["a","b"])
        self.assertIn("continuationToken=next",fake.calls[1])

    def test_reject_invalid_uuid(self):
        with self.assertRaises(ValueError):
            uid("../admin")

    def test_dax_error_not_run(self):
        class Fake:
            def request(self,*args):
                return 200,{},{"results":[{"error":{"code":"TooManyRows"}}]}
        target={"workspace_id":"00000000-0000-0000-0000-000000000001",
                "model_id":"00000000-0000-0000-0000-000000000002"}
        with self.assertRaises(APIError):
            dax_rows(Fake(),target,"EVALUATE ROW(\"x\", 1)")


if __name__=="__main__":
    unittest.main()
