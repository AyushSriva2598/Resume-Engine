#!/usr/bin/env python3
"""Phase 4 / Act 4 - HA & fault tolerance: kill a worker, kill ALL workers, poison message."""
import json

from common import *  # noqa: F401,F403
import common as c


def suspend(flag):
    for svc in (c.PARSER, c.SCORER):
        c.aas.register_scalable_target(
            ServiceNamespace="ecs", ResourceId=f"service/{c.CLUSTER}/{svc}", ScalableDimension="ecs:service:DesiredCount",
            SuspendedState={"DynamicScalingInSuspended": flag, "DynamicScalingOutSuspended": flag,
                            "ScheduledScalingSuspended": flag})


def task_arns(svc):
    return c.ecs.list_tasks(cluster=c.CLUSTER, serviceName=svc, desiredStatus="RUNNING")["taskArns"]


log("Phase 4: HA & fault tolerance")

# ---- Test 1: kill a worker mid-processing ---------------------------------
log("Crash test 1: kill the Parser task while resumes are processing")
c.purge_all(); c.seed_jd()
c.upload_dir(c.ROOT / "test-resumes")
ok, _ = c.wait_for(lambda: len(task_arns(c.PARSER)) > 0, 300, 5)
c.check("T1: parser task running", ok)
victim = task_arns(c.PARSER)[0]
c.ecs.stop_task(cluster=c.CLUSTER, task=victim, reason="Demo: simulating task failure")
log(f"stopped {victim.split('/')[-1]}")
ok, t = c.wait_for(lambda: any(a != victim for a in task_arns(c.PARSER)), 300, 5)
c.check("T1: ECS launched a replacement task (desired count preserved)", ok, f"{t:.0f}s")
ok, t = c.wait_for(lambda: c.result_count() >= 10, 900, 10)
c.check("T1: all 10 resumes processed - zero data loss", ok, f"{c.result_count()}/10 in {t:.0f}s")

# ---- Test 2: kill ALL workers --------------------------------------------
log("Crash test 2: scale both services to 0 (autoscaling paused), messages must survive")
c.purge_all(); c.seed_jd()
suspend(True)
try:
    for svc in (c.PARSER, c.SCORER):
        c.ecs.update_service(cluster=c.CLUSTER, service=svc, desiredCount=0)
    ok, _ = c.wait_for(lambda: c.counts(c.PARSER)[1] == 0 and c.counts(c.SCORER)[1] == 0, 180, 5)
    c.check("T2: both services at 0 running tasks", ok)
    c.upload_dir(c.ROOT / "test-resumes")
    c.time.sleep(90)
    d = c.depth(c.OUT["parse_queue_url"])
    c.check("T2: 10 messages durable in SQS-Parse with NO workers (autoscaling paused)", d == 10, f"depth={d}")
    c.check("T2: still zero tasks (nothing consumed)", c.counts(c.PARSER)[1] == 0)
    for svc in (c.PARSER, c.SCORER):
        c.ecs.update_service(cluster=c.CLUSTER, service=svc, desiredCount=1)
    ok, t = c.wait_for(lambda: c.result_count() >= 10, 900, 10)
    c.check("T2: queue drained after workers returned - no messages lost", ok, f"{c.result_count()}/10 in {t:.0f}s")
finally:
    suspend(False)

# ---- Test 3: poison message ----------------------------------------------
log("Crash test 3: corrupted PDF -> retries -> DLQ, pipeline keeps going")
c.purge_all(); c.seed_jd()
c.s3.upload_file(str(c.ROOT / "poison" / "corrupted_resume.pdf"), c.OUT["input_bucket"], "corrupted_resume.pdf")
c.s3.upload_file(str(c.ROOT / "test-resumes" / "resume_01.pdf"), c.OUT["input_bucket"], "good_after_poison.pdf")
ok, t = c.wait_for(lambda: c.depth(c.OUT["parse_dlq_url"]) >= 1, 600, 10)
c.check("T3: poison message landed in the Parse DLQ", ok, f"{t:.0f}s (incl. cold start)")
ok2, _ = c.wait_for(lambda: c.result_count() >= 1, 300, 5)
c.check("T3: the good resume was still processed (pipeline not blocked)", ok2)
msg = c.sqs.receive_message(QueueUrl=c.OUT["parse_dlq_url"], MaxNumberOfMessages=1, VisibilityTimeout=1).get("Messages", [])
c.check("T3: DLQ message references corrupted_resume.pdf", bool(msg) and "corrupted_resume.pdf" in json.dumps(json.loads(msg[0]["Body"])))
alarm = c.cw.describe_alarms(AlarmNames=["recruitflow-parse-dlq-not-empty"])["MetricAlarms"]
ok3, _ = c.wait_for(lambda: c.cw.describe_alarms(AlarmNames=["recruitflow-parse-dlq-not-empty"])["MetricAlarms"][0]["StateValue"] == "ALARM", 240, 15)
c.check("T3: SNS-wired DLQ alarm reached ALARM", ok3, alarm[0]["StateValue"] if alarm else "")
finish("Phase 4")
