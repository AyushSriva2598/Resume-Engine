#!/usr/bin/env python3
"""Phase 2 / Act 2 - live pipeline run: 10 PDF/DOCX resumes -> parsed -> scored -> ranked."""
from common import *  # noqa: F401,F403
import common as c

log("Phase 2: live pipeline run (resetting state first)")
c.purge_all()
c.seed_jd()
n = c.upload_dir(c.ROOT / "test-resumes")
c.check("uploaded 10 resumes", n == 10, f"n={n}")

ok, t = c.wait_for(lambda: c.depth(c.OUT["parse_queue_url"]) > 0 or c.result_count() > 0, 60, 3)
c.check("S3 event reached SQS-Parse", ok, f"{t:.0f}s")
ok, t = c.wait_for(lambda: c.counts(c.PARSER)[1] > 0, 300, 5)
c.check("Parser task launched from zero", ok, f"{t:.0f}s")
ok, t = c.wait_for(lambda: c.result_count() >= 10, 600, 5)
c.check("10 results in DynamoDB", ok, f"{c.result_count()}/10 in {t:.0f}s")
c.check("Scorer task was launched", c.counts(c.SCORER)[0] > 0 or ok)

from boto3.dynamodb.conditions import Key  # noqa: E402
items = c.results_table.query(IndexName="jd-score-index", KeyConditionExpression=Key("jd_id").eq("default"),
                              ScanIndexForward=False)["Items"]
scores = [float(i["score"]) for i in items]
c.check("ranked list via GSI (descending)", scores == sorted(scores, reverse=True) and len(scores) == 10, str(scores))
c.check("score spread is meaningful (max>=85, min<=20)", bool(scores) and max(scores) >= 85 and min(scores) <= 20)
need = {"candidate_name", "email", "score", "matched_required", "missing_required", "missing_preferred", "recommendation"}
c.check("each result has score + gap analysis + recommendation", all(need <= set(i) for i in items))
c.check("recommendations are one of 3 tiers", {i["recommendation"] for i in items} <= {"Strong Match", "Potential Match", "Weak Match"})
parsed = c.s3.list_objects_v2(Bucket=c.OUT["processed_bucket"], Prefix="parsed/").get("KeyCount", 0)
c.check("10 parsed JSON files in processed bucket", parsed == 10, f"{parsed}")
print(f"      top: {[(i['candidate_name'], float(i['score'])) for i in items[:3]]}")
c.check("DLQs empty", c.depth(c.OUT["parse_dlq_url"]) == 0 and c.depth(c.OUT["score_dlq_url"]) == 0)

# JD swap without redeploy: change required skills, re-score, expect a different score
jd = c.ddb.Table(c.OUT["jd_table"])
jd.put_item(Item={"jd_id": "default", "title": "Swap test", "required_skills": ["python"], "preferred_skills": [],
                  "weights": {"required": 70, "preferred": 30}})
log("swapped JD to required=[python]; waiting >30s for the Scorer cache TTL, then uploading 1 resume")
time_to_wait = 40
import time  # noqa: E402
time.sleep(time_to_wait)
before = c.result_count()
c.s3.upload_file(str(c.ROOT / "test-resumes" / "resume_01.pdf"), c.OUT["input_bucket"], "jdswap/resume_01.pdf")
ok, _ = c.wait_for(lambda: c.result_count() > before, 300, 5)
row = c.results_table.scan()["Items"]
swapped = [i for i in row if i.get("source_key", "").startswith("jdswap/")]
c.check("JD swap picked up without redeploy (score 70 with python-only JD)",
        ok and swapped and float(swapped[0]["score"]) == 70.0, str([float(i["score"]) for i in swapped]))
c.seed_jd()  # restore default
finish("Phase 2")
