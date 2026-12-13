#!/usr/bin/env bash
# Load the demo's resource names into your shell:
#
#     source scripts/demo-env.sh
#
# Then the demo commands work as written:
#     aws s3 cp ./test-resumes/ s3://$INPUT_BUCKET/ --recursive
#     aws ecs describe-services --cluster $CLUSTER --services $PARSER_SERVICE $SCORER_SERVICE
#
# Reads terraform-outputs.json (run `make outputs` first).

_root="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
_file="$_root/terraform-outputs.json"
if [ ! -f "$_file" ]; then
  echo "terraform-outputs.json not found — run: make outputs" >&2
  return 1 2>/dev/null || exit 1
fi

eval "$(python3 - "$_file" <<'PY'
import json, sys
o = {k: v["value"] for k, v in json.load(open(sys.argv[1])).items()}
names = {
    "AWS_REGION": "aws_region", "INPUT_BUCKET": "input_bucket", "PROCESSED_BUCKET": "processed_bucket",
    "PARSE_QUEUE": "parse_queue_url", "SCORE_QUEUE": "score_queue_url",
    "PARSE_DLQ": "parse_dlq_url", "SCORE_DLQ": "score_dlq_url",
    "RESULTS_TABLE": "results_table", "JD_TABLE": "jd_table", "CLUSTER": "ecs_cluster",
    "PARSER_SERVICE": "parser_service", "SCORER_SERVICE": "scorer_service",
}
for var, key in names.items():
    if key in o:
        print(f'export {var}="{o[key]}"')
PY
)"
export AWS_DEFAULT_REGION="${AWS_REGION:-us-east-1}"
echo "RecruitFlow env loaded: cluster=$CLUSTER  input=$INPUT_BUCKET"
