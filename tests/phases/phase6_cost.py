#!/usr/bin/env python3
"""Phase 6 / Act 6 - cost: measured per-resume compute time -> cost estimate vs Lambda/EC2; tag coverage."""
from datetime import datetime, timedelta, timezone

from common import *  # noqa: F401,F403
import common as c

log("Phase 6: cost estimation")
now = datetime.now(timezone.utc)


def stat(service):
    r = c.cw.get_metric_statistics(Namespace="RecruitFlow", MetricName="ProcessingDuration",
                                   Dimensions=[{"Name": "Service", "Value": service}], StartTime=now - timedelta(hours=6),
                                   EndTime=now, Period=21600, Statistics=["Sum", "SampleCount", "Average"])
    d = r["Datapoints"]
    return (sum(p["Sum"] for p in d), sum(p["SampleCount"] for p in d)) if d else (0, 0)


(ps, pn), (ss, sn) = stat("parser"), stat("scorer")
c.check("parser latency samples exist (run phases 2-5 first)", pn > 0, f"n={pn}")
c.check("scorer latency samples exist", sn > 0, f"n={sn}")
if pn and sn:
    p_ms, s_ms = ps / pn, ss / sn
    print(f"      measured: parser {p_ms:.0f} ms/resume, scorer {s_ms:.0f} ms/resume")
    # Fargate us-east-1 on-demand: $0.04048/vCPU-h, $0.004445/GB-h
    parser_hr = 0.5 * 0.04048 + 1.0 * 0.004445
    scorer_hr = 0.25 * 0.04048 + 0.5 * 0.004445
    N = 1000
    ECS_OVERHEAD = 1.5  # idle polling + cold start + scale-in delay
    fargate = (N * p_ms / 3.6e6 * parser_hr + N * s_ms / 3.6e6 * scorer_hr) * ECS_OVERHEAD
    # Lambda: $0.0000166667/GB-s + $0.20/1M req; 1 GB parser, 0.5 GB scorer
    lam = N * (p_ms / 1000 * 1.0 + s_ms / 1000 * 0.5) * 0.0000166667 + 2 * N * 0.2 / 1e6
    ec2 = 0.0416 * 24 * 30  # one t3.medium running all month
    print(f"      1000 resumes/month: Fargate ~${fargate:.2f}   Lambda ~${lam:.2f}   EC2 (t3.medium 24x7) ~${ec2:.2f}")
    c.check("Fargate scale-to-zero estimate is far below always-on EC2", fargate < ec2 / 10)
    c.check("estimate is under the $15-20/month claimed", fargate < 15)

tag = c.boto3.client("resourcegroupstaggingapi", region_name=c.REGION).get_resources(
    TagFilters=[{"Key": "Project", "Values": ["recruitflow"]}])["ResourceTagMappingList"]
c.check("resources tagged Project=recruitflow (for Cost Explorer filter)", len(tag) >= 15, f"{len(tag)} tagged")
try:
    ce = c.boto3.client("ce", region_name="us-east-1")
    r = ce.get_cost_and_usage(TimePeriod={"Start": (now - timedelta(days=1)).strftime("%Y-%m-%d"), "End": now.strftime("%Y-%m-%d")},
                              Granularity="DAILY", Metrics=["UnblendedCost"])
    print(f"      Cost Explorer (yesterday): ${float(r['ResultsByTime'][0]['Total']['UnblendedCost']['Amount']):.4f}")
    c.check("Cost Explorer reachable", True)
except Exception as e:  # noqa: BLE001
    c.check("Cost Explorer reachable", False, str(e)[:120])
finish("Phase 6")
