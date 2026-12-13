#!/usr/bin/env python3
"""Phase 3 / Act 3 - scalability: scale from zero, scale OUT on backlog-per-task, scale back to zero.

Uploads 300 resumes (6 x the 50-file bulk set). With target 50 msgs/task one task would need
many minutes, so target tracking should add tasks. Takes ~10-15 min.
"""
from common import *  # noqa: F401,F403
import common as c

log("Phase 3: scalability (resetting state first)")
c.purge_all()
c.seed_jd()
N_SETS = 6
t0 = c.time.monotonic()
total = 0
for i in range(N_SETS):
    total += c.upload_dir(c.ROOT / "bulk-resumes", prefix=f"scale{i}/")
c.check("uploaded 300 resumes", total == 300, str(total))

peak_p = peak_s = 0
first_task = None
seen_scale_out_at = None
timeline = []


def tick():
    global peak_p, peak_s, first_task, seen_scale_out_at
    dp, rp = c.counts(c.PARSER)
    ds, rs = c.counts(c.SCORER)
    peak_p, peak_s = max(peak_p, rp), max(peak_s, rs)
    now = c.time.monotonic() - t0
    if first_task is None and rp > 0:
        first_task = now
    if seen_scale_out_at is None and rp > 1:
        seen_scale_out_at = now
    n = c.result_count()
    timeline.append((int(now), c.depth(c.OUT["parse_queue_url"]), c.depth(c.OUT["score_queue_url"]), rp, rs, n))
    print(f"      t={now:4.0f}s parse-q={timeline[-1][1]:3d} score-q={timeline[-1][2]:3d} parser={rp} scorer={rs} results={n}/300", flush=True)
    return n >= 300


ok, t = c.wait_for(tick, 1500, 20)
c.check("all 300 resumes scored", ok, f"{t:.0f}s")
c.check("scaled from ZERO (wake-from-zero)", first_task is not None, f"first Parser task at {first_task}s" if first_task else "never")
c.check("Parser scaled OUT beyond 1 task (backlog-per-task)", peak_p > 1, f"peak parser tasks={peak_p}, first >1 at {seen_scale_out_at}s")
print(f"      peak tasks: parser={peak_p} scorer={peak_s}  (scorer target 200/task -> usually stays at 1)")
c.check("Scorer independently scaled (started on its own)", peak_s >= 1)

log("waiting for scale-in to zero (drain-to-zero alarm needs 3 empty minutes)...")
ok, t = c.wait_for(lambda: c.counts(c.PARSER)[1] == 0 and c.counts(c.SCORER)[1] == 0, 900, 20)
c.check("both services back to ZERO tasks after drain", ok, f"{t:.0f}s after last result")
c.check("DLQs empty", c.depth(c.OUT["parse_dlq_url"]) == 0 and c.depth(c.OUT["score_dlq_url"]) == 0)
finish("Phase 3")
