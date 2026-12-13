#!/usr/bin/env python3
"""Phase 1 / Act 1 - prove these are real microservices (separate images, task defs, queues, scaling, IAM)."""
from common import *  # noqa: F401,F403
import common as c

log("Phase 1: microservices proof")
svcs = c.ecs.describe_services(cluster=c.CLUSTER, services=[c.PARSER, c.SCORER])["services"]
tds = {s["serviceName"]: s["taskDefinition"] for s in svcs}
c.check("two ECS services", len(svcs) == 2)
c.check("separate task definitions", len(set(tds.values())) == 2)

sizes = {}
for repo in ("recruitflow/parser", "recruitflow/scorer"):
    imgs = c.ecr.describe_images(repositoryName=repo)["imageDetails"]
    sizes[repo] = max(i["imageSizeInBytes"] for i in imgs) / 1e6
    print(f"      {repo}: {sizes[repo]:.0f} MB (compressed in ECR)")
c.check("separate ECR repositories / images", len(sizes) == 2 and all(v > 0 for v in sizes.values()))
c.check("parser image larger than scorer (heavier deps)", sizes["recruitflow/parser"] > sizes["recruitflow/scorer"])

for name, svc, want in (("parser", c.PARSER, 50), ("scorer", c.SCORER, 200)):
    pols = c.aas.describe_scaling_policies(ServiceNamespace="ecs", ResourceId=f"service/{c.CLUSTER}/{svc}")["ScalingPolicies"]
    tt = [p for p in pols if p["PolicyType"] == "TargetTrackingScaling"]
    tv = tt[0]["TargetTrackingScalingPolicyConfiguration"]["TargetValue"] if tt else None
    c.check(f"{name}: backlog-per-task target = {want}", tv == want, f"target={tv}")
    c.check(f"{name}: wake-from-zero + drain-to-zero policies", len([p for p in pols if p["PolicyType"] == "StepScaling"]) == 2)
    tgt = c.aas.describe_scalable_targets(ServiceNamespace="ecs", ResourceIds=[f"service/{c.CLUSTER}/{svc}"])["ScalableTargets"][0]
    c.check(f"{name}: min 0 / max 10 tasks", (tgt["MinCapacity"], tgt["MaxCapacity"]) == (0, 10))

# queues are independent contracts
c.check("4 distinct queues (2 + 2 DLQs)", len({c.OUT[k] for k in ("parse_queue_url", "score_queue_url", "parse_dlq_url", "score_dlq_url")}) == 4)

# least privilege, proven with IAM policy simulation
acct = c.boto3.client("sts").get_caller_identity()["Account"]
role = lambda n: f"arn:aws:iam::{acct}:role/recruitflow-{n}-task"  # noqa: E731


def allowed(role_arn, action, resource):
    r = c.iam.simulate_principal_policy(PolicySourceArn=role_arn, ActionNames=[action], ResourceArns=[resource])
    return r["EvaluationResults"][0]["EvalDecision"] == "allowed"


rt = f"arn:aws:dynamodb:{c.REGION}:{acct}:table/{c.OUT['results_table']}"
raw = f"arn:aws:s3:::{c.OUT['input_bucket']}/x"
c.check("parser CANNOT write results table", not allowed(role("parser"), "dynamodb:PutItem", rt))
c.check("scorer CAN write results table", allowed(role("scorer"), "dynamodb:PutItem", rt))
c.check("scorer CANNOT read raw input bucket", not allowed(role("scorer"), "s3:GetObject", raw))
c.check("parser CAN read raw input bucket", allowed(role("parser"), "s3:GetObject", raw))
finish("Phase 1")
