#!/usr/bin/env bash
# Pause / resume Application Auto Scaling for both services.
#
# Needed for Act 4 / crash test 2 ("kill ALL workers"): without pausing, the
# wake-from-zero policy would restart a task as soon as it sees waiting messages,
# undoing your manual `desired-count 0`.
#
#   scripts/scaling.sh pause     # before crash test 2
#   scripts/scaling.sh resume    # after the demo of durability
#   scripts/scaling.sh status
set -euo pipefail
source "$(dirname "$0")/demo-env.sh" >/dev/null

action="${1:-status}"
for svc in "$PARSER_SERVICE" "$SCORER_SERVICE"; do
  rid="service/$CLUSTER/$svc"
  case "$action" in
    pause)  suspended=true ;;
    resume) suspended=false ;;
    status)
      aws application-autoscaling describe-scalable-targets --service-namespace ecs --resource-ids "$rid" \
        --query 'ScalableTargets[0].{service:ResourceId,min:MinCapacity,max:MaxCapacity,suspended:SuspendedState}' --output json
      continue ;;
    *) echo "usage: $0 pause|resume|status" >&2; exit 1 ;;
  esac
  aws application-autoscaling register-scalable-target \
    --service-namespace ecs --scalable-dimension ecs:service:DesiredCount --resource-id "$rid" \
    --suspended-state "DynamicScalingInSuspended=$suspended,DynamicScalingOutSuspended=$suspended,ScheduledScalingSuspended=$suspended"
  echo "autoscaling suspended=$suspended for $svc"
done
