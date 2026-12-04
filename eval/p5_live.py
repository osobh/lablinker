"""P5 live check: Site B uploaded through the API with REAL OpenClaw agents running the four stages,
compared with the same upload run by the local code. Usage: p5_live.py <scratch dir> [token file; default: the profile file]
Needs the scratch gateway on :19002 (profile lablinker) with the four lab-* pipeline agents."""
import glob, json, os, subprocess, sys, time
import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRATCH = sys.argv[1]
TOKF = sys.argv[2] if len(sys.argv) > 2 else None
PY = os.path.join(ROOT, ".venv", "bin", "python")


def snap(data_dir):
    code = ("import json;from app import snapshot;print(json.dumps(snapshot.take(),default=str))")
    out = subprocess.run([PY, "-c", code], cwd=os.path.join(ROOT, "api"), capture_output=True, text=True,
                         env={**os.environ, "LAB_DATA_DIR": data_dir})
    return json.loads(out.stdout.strip().splitlines()[-1])


def local_run(data_dir):
    code = ("import os;from pathlib import Path;os.environ['LAB_DEMO_PACE']='0'\n"
            "from app import main, pipeline\nmain.db.con();main._load_baseline()\n"
            f"pipeline.ingest_folder('B', Path('{ROOT}/demo_data/site_b'), actor='live', wait=True, local=True)\n")
    r = subprocess.run([PY, "-c", code], cwd=os.path.join(ROOT, "api"), capture_output=True, text=True,
                       env={**os.environ, "LAB_DATA_DIR": data_dir, "LAB_AUTH": "off"})
    if r.returncode: sys.exit(r.stderr[-800:])


def main():
    dl, dg = os.path.join(SCRATCH, "p5-local"), os.path.join(SCRATCH, "p5-agents")
    for d in (dl, dg):
        subprocess.run(["rm", "-rf", d])
    local_run(dl)
    env = {**os.environ, "LAB_DATA_DIR": dg, "LAB_AUTH": "off", "LAB_DEMO_PACE": "0", "LAB_PIPELINE_MODE": "openclaw",
           "OPENCLAW_GATEWAY_URL": "http://localhost:19002", "OPENCLAW_GATEWAY_TOKEN": open(TOKF).read().strip() if TOKF else json.load(open(os.path.expanduser("~/.openclaw-lablinker/openclaw.json")))["gateway"]["auth"]["token"]}
    api = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", "8000"], cwd=os.path.join(ROOT, "api"), env=env,
                           stdout=open(os.path.join(SCRATCH, "p5-api.log"), "w"), stderr=subprocess.STDOUT)
    try:
        c = httpx.Client(base_url="http://localhost:8000", timeout=120)
        for _ in range(40):
            try:
                if c.get("/api/health").status_code == 200: break
            except httpx.HTTPError:
                time.sleep(0.5)
        files = [("files", (os.path.basename(p), open(p, "rb").read())) for p in sorted(glob.glob(ROOT + "/demo_data/site_b/*")) if not os.path.basename(p).startswith("_")]
        t = time.time()
        b = c.post("/api/uploads", files=files, data={"site": "B"}).json()["batch_id"]
        end, done = time.time() + 240, False
        while time.time() < end and not done:
            ev = c.get("/api/events/recent").json()
            done = any(e["type"] == "batch.finished" and e["data"].get("batch_id") == b for e in ev)
            if any(e["type"] == "batch.error" for e in ev): print("batch.error!", [e["message"] for e in ev if e["type"] == "batch.error"]); break
            time.sleep(1)
        secs = time.time() - t
        state = c.get(f"/api/pipeline/{b}").json()
        audit = [a for a in c.get("/api/audit").json() if a["action"] == "fallback"]
        print(f"finished={done} in {secs:.1f}s")
        print("stages done by:", {k: v["by"] for k, v in state["done"].items()})
        print("fallbacks:", [(a["target"], a["detail"]) for a in audit])
        steps = [(e["agent"], e["message"][:70]) for e in c.get("/api/events/recent").json() if e["type"] == "agent.step"][-6:]
        print("last steps:", steps)
    finally:
        api.terminate(); api.wait(timeout=10)
    a, g = snap(dl), snap(dg)
    diff = {k: {"only_local": [x for x in a[k] if x not in g[k]], "only_agents": [x for x in g[k] if x not in a[k]]}
            for k in a if [x for x in a[k] if x not in g[k]] or [x for x in g[k] if x not in a[k]]}
    print("sections:", {k: len(v) for k, v in g.items()})
    print("EQUAL" if not diff else "DIFFERENT: " + json.dumps(diff, indent=1)[:2500])


main()
