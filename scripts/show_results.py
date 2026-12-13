#!/usr/bin/env python3
"""Print the ranked candidate list (Act 2: 'sort by score descending').

Queries the results table's jd-score-index (hash=jd_id, range=score) newest
score first, so DynamoDB does the ranking — no client-side sort.
"""

import argparse

import boto3
from boto3.dynamodb.conditions import Key

from _common import load_outputs, pick, require


def main():
    ap = argparse.ArgumentParser(description="Show ranked candidates")
    ap.add_argument("--table")
    ap.add_argument("--jd-id", default="default")
    ap.add_argument("--top", type=int, default=0, help="Only show the top N (default: all)")
    ap.add_argument("--region")
    ap.add_argument("--config")
    args = ap.parse_args()

    out = load_outputs(args.config)
    table_name = pick(args.table, out, "results_table", "RESULTS_TABLE")
    region = pick(args.region, out, "aws_region", "AWS_REGION", "us-east-1")
    require(table=table_name)

    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    kwargs = {
        "IndexName": "jd-score-index",
        "KeyConditionExpression": Key("jd_id").eq(args.jd_id),
        "ScanIndexForward": False,  # highest score first
    }
    items = []
    while True:
        resp = table.query(**kwargs)
        items += resp["Items"]
        if "LastEvaluatedKey" not in resp or (args.top and len(items) >= args.top):
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    if args.top:
        items = items[: args.top]

    print(f"\nRanked candidates for JD '{args.jd_id}' — {len(items)} result(s)\n")
    print(f"{'#':>3}  {'Score':>6}  {'Recommendation':<16} {'Candidate':<28} Gap (missing required)")
    print("-" * 100)
    for i, it in enumerate(items, 1):
        gap = ", ".join(it.get("missing_required", [])) or "none"
        print(f"{i:>3}  {float(it['score']):>6.1f}  {it.get('recommendation', ''):<16} "
              f"{it.get('candidate_name', '')[:27]:<28} {gap}")


if __name__ == "__main__":
    main()
