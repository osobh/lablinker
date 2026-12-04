"""Analysis jobs that run on the data in an isolated sandbox.

A job gets copies of only the files it is approved to read, runs in a separate
process with no environment, its own folder and resource limits, and returns a
new dataset linked to its sources. The originals are never touched, and the new
dataset waits for a person's review before it counts as published.
"""

from __future__ import annotations

import json
import os
import resource
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import db, events
from .config import settings
from .review import raise_flag

WORKER = Path(__file__).with_name("sandbox_worker.py")
AGENT = "analysis"


def _limits() -> None:
    # macOS rejects RLIMIT_AS (ValueError), which used to fail every job there. Apply each limit
    # independently; on Linux (the Docker/hosted path) all three apply. Skipped limits are a
    # dev-machine weakening only and are noted in the README.
    for name, value in (("RLIMIT_CPU", 120), ("RLIMIT_AS", 3 * 1024**3), ("RLIMIT_NOFILE", 256)):
        try:
            resource.setrlimit(getattr(resource, name), (value, value))
        except (ValueError, OSError):
            pass


def start_recount(threshold_factor: float = 2.5, min_area: int = 20, requested_by: str = "scientist",
                  wait: bool = False) -> dict:
    job_id = db.new_id("job")
    params = {"threshold_factor": threshold_factor, "min_area": min_area}
    db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
               [job_id, "recount", db.dumps(params), "queued", requested_by, "", "{}", None, time.time(), None])
    events.publish("job.queued", f"Re-count requested by {requested_by} (stricter count, x{threshold_factor:g})",
                   agent=AGENT, job_id=job_id, params=params)
    events.audit(requested_by, "requested job", f"recount x{threshold_factor:g}", job_id=job_id)
    t = threading.Thread(target=_run, args=(job_id, params, requested_by), daemon=True)
    t.start()
    if wait:
        t.join()
    return db.one("SELECT * FROM jobs WHERE id = ?", [job_id])


def _run(job_id: str, params: dict, requested_by: str) -> None:
    job_dir = settings.data_dir / "jobs" / job_id
    (job_dir / "input").mkdir(parents=True, exist_ok=True)
    images = db.query("SELECT f.*, m.experiment, m.condition, m.replicate, m.value AS original_count "
                      "FROM files f JOIN measurements m ON m.source_file = f.filename AND m.method = 'image_count' "
                      "WHERE f.kind = 'cell_image' AND f.sensitivity = 'internal' ORDER BY f.filename")
    # Only images whose experiment has no open item waiting for a person: "approved data only".
    open_targets = [f["target"] for f in db.query("SELECT target FROM flags WHERE status = 'open'")]
    def waiting(img: dict) -> bool:
        code = img["experiment"]
        return any(t == f"exp:{code}" or t.startswith(f"cond:{code}:") or t == f"file:{img['id']}" for t in open_targets)
    held = sorted({img["experiment"] for img in images if waiting(img)})
    images = [img for img in images if not waiting(img)]
    if held:
        events.publish("job.progress", "Left out until their open items are decided: " + ", ".join(held), agent=AGENT, job_id=job_id)
    if not images:
        msg = "Nothing is approved to recount yet: decide the open items first" + (f" ({', '.join(held)})" if held else "")
        db.execute("UPDATE jobs SET status = 'failed', log = ?, finished_at = ? WHERE id = ?", [msg, time.time(), job_id])
        events.publish("job.failed", msg, agent=AGENT, job_id=job_id)
        return
    inputs = []
    for img in images:
        local = f"{img['id']}.png"
        shutil.copyfile(img["path"], job_dir / "input" / local)
        inputs.append({"file_id": img["id"], "filename": img["filename"], "local_name": local,
                       "experiment": img["experiment"], "condition": img["condition"],
                       "replicate": img["replicate"], "original_count": img["original_count"]})
    (job_dir / "job.json").write_text(json.dumps({"params": params, "inputs": inputs}))
    db.execute("UPDATE jobs SET status = 'running' WHERE id = ?", [job_id])
    events.publish("job.running", f"Safe workspace started with {len(inputs)} approved pictures: its own folder, no connection to the database",
                   agent=AGENT, job_id=job_id, inputs=len(inputs))

    log_lines = []
    # Minimal environment: no secrets, no database settings. LD_LIBRARY_PATH is the one pass-through,
    # because Pythons built with a shared libpython (CI tool caches, some distros) cannot start without it.
    env = {"PATH": "/usr/bin:/bin", "HOME": str(job_dir)}
    if os.environ.get("LD_LIBRARY_PATH"):
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    proc = subprocess.Popen([sys.executable, "-I", str(WORKER), str(job_dir)], cwd=job_dir,
                            env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, preexec_fn=_limits)
    for line in proc.stdout:
        log_lines.append(line.strip())
        try:
            msg = json.loads(line)
            events.publish("job.progress", f"{msg['progress']}: {msg['cell_count']} cells (strict)",
                           agent=AGENT, job_id=job_id, **msg)
        except (json.JSONDecodeError, KeyError):
            pass
        if settings.demo_pace:
            time.sleep(settings.demo_pace * 0.4)
    proc.wait(timeout=180)
    err = proc.stderr.read()
    if proc.returncode != 0:
        db.execute("UPDATE jobs SET status = 'failed', log = ?, finished_at = ? WHERE id = ?",
                   ["\n".join(log_lines) + "\n" + err[-2000:], time.time(), job_id])
        events.publish("job.failed", "The re-count failed", agent=AGENT, job_id=job_id)
        return

    results = json.loads((job_dir / "results.json").read_text())["results"]
    dataset_id = db.new_id("ds")
    summary = _summarize(results)
    name = f"Strict recount (threshold x{params['threshold_factor']:g})"
    db.execute("INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?)",
               [dataset_id, name, "derived", db.dumps([r["file_id"] for r in results]), db.dumps(params),
                db.dumps(summary), "pending_review", f"Analysis agent for {requested_by}", time.time()])
    for r in results:
        db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   [db.new_id("m"), r["experiment"], r["condition"], r["replicate"], r["filename"], "cell_count",
                    r["cell_count"], "cells/field", "strict_count", dataset_id, "pending", time.time()])
    node = f"dataset:{dataset_id}"
    db.upsert_node(node, "dataset", name, {"dataset_id": dataset_id, "status": "pending_review", **params})
    for r in results:
        db.add_edge(node, f"file:{r['file_id']}", "derived_from", created_by="Analysis agent")
    db.execute("UPDATE jobs SET status = 'done', log = ?, result = ?, dataset_id = ?, finished_at = ? WHERE id = ?",
               ["\n".join(log_lines), db.dumps(summary), dataset_id, time.time(), job_id])
    events.publish("dataset.new", f"New results: {name}, linked to the {len(results)} pictures they came from",
                   agent=AGENT, dataset_id=dataset_id, job_id=job_id)
    events.publish("graph.update", "New results added to the map", agent=AGENT)
    raise_flag(kind="publish_dataset", rule="approvals", severity="info", agent=AGENT,
               title=f"Please review the new results: {name}",
               detail="Made in a separate safe workspace from copies of the approved pictures. The originals are unchanged. "
                      "Approve to share these results with the lab.",
               target=node, proposal={"action": "publish_derived_dataset", "dataset_id": dataset_id,
                                      "requested_by": requested_by, "summary": "Publish this dataset to the lab"})


def _summarize(results: list[dict]) -> dict:
    groups: dict[str, dict] = {}
    for r in results:
        key = f"{r['experiment']}|{r['condition']}"
        g = groups.setdefault(key, {"experiment": r["experiment"], "condition": r["condition"],
                                    "original": [], "strict": []})
        g["original"].append(r["original_count"])
        g["strict"].append(r["cell_count"])
    rows = []
    for g in groups.values():
        o = sum(g["original"]) / len(g["original"])
        s = sum(g["strict"]) / len(g["strict"])
        rows.append({"experiment": g["experiment"], "condition": g["condition"], "n": len(g["strict"]),
                     "original_mean": round(o, 1), "strict_mean": round(s, 1),
                     "change_pct": round((s - o) / o * 100, 1) if o else None})
    return {"groups": sorted(rows, key=lambda r: (r["experiment"], r["condition"] or ""))}
