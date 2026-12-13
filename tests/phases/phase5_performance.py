#!/usr/bin/env python3
"""Phase 5 / Act 5 - performance: run scripts/load_test.py and verify every number the script promises."""
import re
import subprocess
import sys

from common import *  # noqa: F401,F403
import common as c

log("Phase 5: performance measurement (load test, 50 resumes)")
c.purge_all(); c.seed_jd()
p = subprocess.run([sys.executable, str(c.ROOT / "scripts" / "load_test.py"), "--count", "50"],
                   capture_output=True, text=True, timeout=1800)
out = p.stdout
print(out[-2500:])
if p.stderr.strip():
    print("STDERR:", p.stderr[-500:])
c.check("load_test.py exit code 0", p.returncode == 0)


def grab(label):
    m = re.search(rf"{label}\s+(.+)", out)
    return m.group(1).strip() if m else None


c.check("50/50 results in DynamoDB", "50/50" in out)
for label in ("Total drain time", "Throughput", "Parse queue drained at", "Score queue drained at",
              "Scaling response time", "Peak tasks", "End-to-end latency"):
    v = grab(label)
    c.check(f"report includes: {label}", bool(v) and "n/a" not in v, v or "missing")
for label in ("Parser processing latency", "Scorer processing latency"):
    v = grab(label)
    c.check(f"report includes: {label} (custom CloudWatch metric)", bool(v) and "n/a" not in v, v or "missing")

dash = c.cw.get_dashboard(DashboardName="recruitflow-dashboard")["DashboardBody"]
c.check("dashboard has latency + backlog-per-task panels", "ProcessingDuration" in dash and "Backlog per Task" in dash)
finish("Phase 5")
