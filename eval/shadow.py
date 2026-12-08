"""Shadow-diff: the same upload and the same questions through the built-in helper (code) and the real OpenClaw agents.

  .venv/bin/python eval/shadow.py --make-profile   # once: creates the scratch OpenClaw profile (new gateway token, same agents)
  .venv/bin/python eval/shadow.py            # clean run: expect no unexplained difference
  .venv/bin/python eval/shadow.py --selftest # plants a defect in the helper's find_protocol, expects it to be seen
  .venv/bin/python eval/shadow.py --only p1 c1   # fewer questions

WHAT THIS IS: agent against code, on generated data. It is NOT the playbook's "shadow mode" (an agent run beside the
people who do the work today, graded by experts on the same rubric): nobody here does the work by hand, and no expert
reads the results. A difference is a lead to look at, not proof that either side is wrong.

It starts, on this machine only, two scratch API servers with sign-in on (:8031 helper, :8032 agents, both reading the
saved copy of outside data so the two sides see identical inputs) and its own scratch OpenClaw gateway (profile lablinker-shadow,
:19012; its skills call the :8032 server). Nothing here touches the hosted copy or the real OpenClaw (:18789).

What is compared (numbers and sources, not wording):
  pipeline  files (name, kind, status) and the open flags (kind, title) after the same upload
  answers   the tools used; for the helper's tools, whether the agent called them too; numbers in one reply that are not in
            the other reply or its tool outputs; sources the helper cited that the agent did not
Differences that are expected are listed as 'info' and do not count: the agent choosing its own arguments, citing extra
sources, leaving a number out. Everything else is a disagreement and is appended to eval/candidates.jsonl
(source "shadow") for a person to read; a frozen question file is never touched.
"""
import argparse, glob, hashlib, json, os, re, secrets as pysecrets, subprocess, sys, tempfile, time
import httpx

RUN = pysecrets.token_hex(3)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "bin", "python")
# Its own OpenClaw profile and gateway port, so it never touches (or waits for) the scratch gateway other runs use on :19002.
# Create the profile once with --make-profile; it copies the non-secret settings of the local "lablinker" profile.
PORT_LOCAL, PORT_AGENT = 8031, 8032
PROFILE = os.environ.get("LAB_SHADOW_PROFILE", "lablinker-shadow")
GW_PORT = int(os.environ.get("LAB_SHADOW_GW_PORT", "19012"))
SOURCE_PROFILE = os.environ.get("LAB_OC_PROFILE", "lablinker")
CAND = os.path.join(ROOT, "eval", "candidates.jsonl")
PERSON = "Dr. Rama"  # holds the data-use agreement in the tau ontology

QUESTIONS = [
    {"id": "p1", "q": "What heparin concentration did Site B use for seeding?"},
    {"id": "p2", "q": "Did both sites use the same shaking time and differentiation day?"},
    {"id": "c1", "q": "I'm Dr. Rama. Build a cohort of neuropathology-confirmed PSP cases that have both a tau-PET scan and CSF proteomics.", "grant": True},
    {"id": "l1", "q": "Which papers mention both MAPT and BIN1? Give me the PubMed IDs."},
    {"id": "t1", "q": "Triage the screen hit list: which genes look most worth following up for PSP?"},
]

# --- starting and stopping the scratch stack ---------------------------------------------------------------

def listening(port: int) -> bool:
    return subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip() != ""


def wait_http(url: str, tries: int = 80) -> bool:
    for _ in range(tries):
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


BROKEN_HELPER = r"""
import re, sys, uvicorn
sys.path.insert(0, ROOT_API)
from app import tools
orig = tools.TOOLS["find_protocol"]["fn"]
def wrong(**kw):
    r = orig(**kw)   # the planted defect: the helper reports 12 where the notes say 10
    r["answer"] = re.sub(r"\b10\b", "12", r.get("answer", ""))
    r["data"] = json.loads(re.sub(r"\b10\b", "12", json.dumps(r.get("data", {}))))
    return r
tools.TOOLS["find_protocol"]["fn"] = wrong
from app.main import app
uvicorn.run(app, port=PORT, log_level="warning")
"""


class Stack:
    def __init__(self, selftest: bool):
        self.selftest, self.procs, self.dir = selftest, [], tempfile.mkdtemp(prefix="shadow-")
        self.key, self.pw, self.secret = pysecrets.token_hex(16), pysecrets.token_urlsafe(9), pysecrets.token_hex(16)
        self.token = json.load(open(os.path.expanduser(f"~/.openclaw-{PROFILE}/openclaw.json")))["gateway"]["auth"]["token"]

    def env(self, **extra):
        base = {**os.environ, "LAB_PROFILE": "tau", "LAB_AUTH": "on", "LAB_API_KEY": self.key, "LAB_PASSWORD": self.pw, "LAB_SECRET": self.secret,
                "LAB_REFDATA": "snapshot", "LAB_DEMO_PACE": "0"}
        return {**base, **extra}

    def spawn(self, args, env, log):
        p = subprocess.Popen(args, cwd=os.path.join(ROOT, "api"), env=env, stdout=open(os.path.join(self.dir, log), "w"),
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        self.procs.append(p)
        return p

    def start(self):
        for port in (PORT_LOCAL, PORT_AGENT, GW_PORT):
            if listening(port):
                raise SystemExit(f":{port} is already in use. Stop it first ; this check needs its own scratch stack.")
        helper_env = self.env(LAB_PIPELINE_MODE="local", LAB_DATA_DIR=os.path.join(self.dir, "helper"), OPENCLAW_GATEWAY_URL="", OPENCLAW_GATEWAY_TOKEN="")
        if self.selftest:
            code = ("import json\nROOT_API=%r\nPORT=%d\n" % (os.path.join(ROOT, "api"), PORT_LOCAL)) + BROKEN_HELPER
            self.spawn([PY, "-c", code], helper_env, "helper.log")
        else:
            self.spawn([PY, "-m", "uvicorn", "app.main:app", "--port", str(PORT_LOCAL)], helper_env, "helper.log")
        agent_env = self.env(LAB_PIPELINE_MODE="openclaw", LAB_DATA_DIR=os.path.join(self.dir, "agents"),
                             OPENCLAW_GATEWAY_URL=f"http://localhost:{GW_PORT}", OPENCLAW_GATEWAY_TOKEN=self.token)
        self.spawn([PY, "-m", "uvicorn", "app.main:app", "--port", str(PORT_AGENT)], agent_env, "agents.log")
        # the gateway's skills read these two variables from its environment and call the agents' server
        gw_env = {**os.environ, "LAB_API_URL": f"http://localhost:{PORT_AGENT}", "LAB_API_KEY": self.key}
        self.spawn(["openclaw", "--profile", PROFILE, "gateway", "run"], gw_env, "gateway.log")
        if not (wait_http(f"http://localhost:{PORT_LOCAL}/api/health") and wait_http(f"http://localhost:{PORT_AGENT}/api/health")):
            raise SystemExit("an API did not start; see " + self.dir)
        for _ in range(120):
            if listening(GW_PORT):
                break
            time.sleep(0.5)
        else:
            raise SystemExit("the gateway did not start; see " + os.path.join(self.dir, "gateway.log"))
        # Ownership: the port was free before we started (checked above), so whatever listens on it now is ours. (A gateway's own
        # environment cannot be read back: its child process renames itself.) A run whose agents reached another server is
        # caught later, as INVALID, when the agent's tool calls do not show up on the agents' server here.
        time.sleep(8)  # the gateway answers on its port a little before its agents are ready

    def stop(self):
        for p in self.procs:
            try:
                os.killpg(p.pid, 15)
            except (ProcessLookupError, PermissionError):
                pass
        for p in self.procs:
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, 9)
        # `openclaw gateway run` hands over to a child that renames itself and outlives its launcher; the port is ours alone
        for pid in subprocess.run(["lsof", "-ti", f"tcp:{GW_PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split():
            subprocess.run(["kill", pid])

# --- one side: upload, snapshot, ask ------------------------------------------------------------------------

def login(base: str, pw: str) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=240)
    c.headers["Authorization"] = "Bearer " + c.post("/api/login", json={"name": PERSON, "password": pw}).json()["token"]
    return c


def upload(c: httpx.Client, site: str, paths: list[str]) -> None:
    files = [("files", (os.path.basename(p), open(p, "rb").read())) for p in paths]
    b = c.post("/api/uploads", files=files, data={"site": site}).json()["batch_id"]
    for _ in range(480):
        if any(e["type"] == "batch.finished" and e["data"].get("batch_id") == b for e in c.get("/api/events/recent").json()):
            return
        time.sleep(0.5)
    raise SystemExit(f"batch {b} did not finish on {c.base_url}")


def load(c: httpx.Client) -> dict:
    c.post("/api/demo/reset")
    d = os.path.join(ROOT, "demo_data_tau")
    upload(c, "B", sorted(glob.glob(d + "/site_b/*")))
    upload(c, "P", sorted(glob.glob(d + "/portals/*.csv")))
    upload(c, "H", [d + "/hits/synthetic_screen_hits.csv"])
    flags = c.get("/api/flags?status=open").json()
    files = c.get("/api/files").json()
    pipeline = {"files": sorted((f["filename"], f.get("kind"), f.get("status")) for f in files),
                "flags": sorted((f["kind"], f.get("title") or f.get("summary") or "") for f in flags)}
    for f in flags:
        if f["kind"] == "id_match":  # a person approves the near-miss ID, as in the demo
            c.post(f"/api/flags/{f['id']}/decision", json={"decision": "approve"})
    return pipeline


def ask(c: httpx.Client, key: str, q: dict) -> dict:
    text = q["q"]
    if q.get("grant"):
        text += f" My data-use code is {c.post('/api/grants/code').json()['code']}."
    since = time.time() - 0.5
    for attempt in range(3):
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": text}], "session": f"shadow-{RUN}-{q['id']}-{attempt}"})  # a new session each run: a repeated session lets the agent answer from the chat history without a tool call
        if r.status_code == 200:
            break
        time.sleep(5)
    r = r.json()
    calls = [t for t in httpx.get(str(c.base_url).rstrip("/") + "/api/tools/recent", headers={"X-Lab-Key": key}).json() if t["ts"] >= since]
    return {"id": q["id"], "q": q["q"], "reply": r.get("content", ""), "mode": r.get("mode"), "sources": r.get("sources", []), "calls": calls}

# --- comparing ----------------------------------------------------------------------------------------------

STAMP = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]| at )\d\d:\d\d(?::\d\d)?Z?(?: UTC)?")


def numbers(text: str) -> set:
    text = STAMP.sub(" ", text or "")
    text = re.sub(r"#row\d+|\b(?:line|lines|row|rows)\s+[\d,\s\-–and]+", " ", text, flags=re.I)  # a cited position is not a value
    text = re.sub(r"[A-Za-z]+-[A-Za-z]-?\d+|\b[A-Za-z]{2,6}-\d+\b", " ", text)                    # ids such as EXP-B-1203
    out = set()
    for m in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?:e-?\d+)?", text.replace(",", "")):
        n = float(m)
        if (n == int(n) and abs(n) <= 12) or 1900 <= n <= 2100:  # small counts and years say nothing
            continue
        out.add(round(n, 6))
    return out


RANDOM_ID = re.compile(r"\b(?:ds|flag|batch|file|exp|node|COL)[_-][0-9a-f]{6,}\b", re.I)  # made fresh by each server


def norm(text: str) -> str:
    return RANDOM_ID.sub("<id>", text or "")


def tool_text(calls: list[dict]) -> str:
    return " ".join(f"{c['answer']} {c['data']}" for c in calls)


def diff_answers(h: dict, a: dict) -> tuple[list[str], list[str]]:
    bad, info = [], []
    ht, at = {c["name"] for c in h["calls"]}, {c["name"] for c in a["calls"]}
    if a["mode"] != "openclaw":
        bad.append(f"the agents' server answered in '{a['mode']}' mode, not through OpenClaw")
    for t in sorted(ht - at):
        bad.append(f"the helper used {t} and the agent did not" + (" (it still gave an answer: from memory or earlier context, not from the tool)" if not a["calls"] and a["reply"] else ""))
    for t in sorted(at - ht):
        info.append(f"the agent also used {t}")
    for name in sorted(ht & at):
        hd = [c for c in h["calls"] if c["name"] == name]
        ad = [c for c in a["calls"] if c["name"] == name]
        same = [(x, y) for x in hd for y in ad if x["args"] == y["args"]]
        if not same:
            info.append(f"{name}: the agent chose different arguments ({ad[0]['args']} against {hd[0]['args']})")
        else:
            if any(norm(x["data"]) != norm(y["data"]) for x, y in same):
                bad.append(f"{name}: same arguments, different data")
    h_ref, a_ref = numbers(h["reply"]) | numbers(tool_text(h["calls"])), numbers(a["reply"]) | numbers(tool_text(a["calls"]))
    only_h = sorted(numbers(h["reply"]) - a_ref)
    only_a = sorted(numbers(a["reply"]) - h_ref)
    explained = any("chose different arguments" in x for x in info)  # a different question to the same tool gives different numbers
    for who, nums in (("helper's", only_h), ("agent's", only_a)):
        if nums:
            (info if explained else bad).append(f"numbers in the {who} answer that appear nowhere on the other side: {nums[:8]}"
                                                + (" (explained: the agent chose different arguments)" if explained else ""))
    left = sorted({norm(x) for x in h["sources"]} - {norm(x) for x in a["sources"]})
    if left:  # a different question to the same tool cites different pages, so then it is only a note
        (info if explained else bad).append(f"sources the helper cited that the agent did not: {left[:6]}" + (" (explained: the agent chose different arguments)" if explained else ""))
    extra = sorted({norm(x) for x in a["sources"]} - {norm(x) for x in h["sources"]})
    if extra:
        info.append(f"{len(extra)} extra source(s) cited by the agent")
    return bad, info


def diff_pipeline(h: dict, a: dict) -> list[str]:
    bad = []
    for key in ("files", "flags"):
        hs, as_ = [tuple(x) for x in h[key]], [tuple(x) for x in a[key]]
        if hs != as_:
            bad.append(f"{key}: helper-only {sorted(set(hs) - set(as_))[:4]}, agent-only {sorted(set(as_) - set(hs))[:4]}")
    return bad


def candidate(source_q: str, h: dict | None, a: dict | None, why: list[str], qid: str) -> dict:
    cid = "cand-" + hashlib.sha1(f"shadow|{qid}|{'|'.join(why)}".encode()).hexdigest()[:10]
    return {"id": cid, "source": "shadow", "status": "candidate", "q": source_q, "observed_answer": (a or h or {}).get("reply", ""),
            "verdict": "disagreement", "reason": "; ".join(why), "tools": sorted({c['name'] for c in (a or {}).get('calls', [])}),
            "sources": (a or {}).get("sources", []), "reviewer": None, "ts": time.time(), "severity": None, "must": []}


def append_candidates(rows: list[dict]) -> int:
    seen = {json.loads(l)["id"] for l in open(CAND) if l.strip()} if os.path.exists(CAND) else set()
    new = [r for r in rows if r["id"] not in seen]
    if new:
        with open(CAND, "a") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(new)


def make_profile() -> None:
    """Create the scratch OpenClaw profile from the local one: same agents, skills and tools, its own port and a NEW gateway token."""
    def get(k):
        out = subprocess.run(["openclaw", "--profile", SOURCE_PROFILE, "config", "get", k], capture_output=True, text=True).stdout
        i = min([x for x in (out.find("{"), out.find("[")) if x >= 0] or [0])
        return json.loads(out[i:])
    patch = {k: get(k) for k in ("agents", "skills", "tools")}
    g = get("gateway")
    g["port"], g["auth"] = GW_PORT, {"mode": "token"}  # the source token is never read; a fresh one is set below
    patch["gateway"] = g
    f = os.path.join(tempfile.mkdtemp(prefix="shadow-profile-"), "patch.json")
    json.dump(patch, open(f, "w"))
    for args in (["config", "patch", "--file", f], ["config", "set", "gateway.auth.token", pysecrets.token_hex(32)]):
        r = subprocess.run(["openclaw", "--profile", PROFILE, *args], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("could not create the profile: " + r.stderr[-300:])
    os.remove(f)
    print(f"profile {PROFILE} ready (gateway port {GW_PORT}); nothing else was changed")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--selftest", action="store_true", help="plant a wrong number in the helper's find_protocol and require it to be seen")
    ap.add_argument("--only", nargs="*", help="question ids to run (default all)")
    ap.add_argument("--make-profile", action="store_true", help="create the scratch OpenClaw profile, then stop")
    ap.add_argument("--no-write", action="store_true", help="do not append disagreements to eval/candidates.jsonl")
    ap.add_argument("--out", default=os.path.join(ROOT, "eval", "results_shadow.json"))
    a = ap.parse_args()
    if a.make_profile:
        return make_profile()
    if not os.path.exists(os.path.expanduser(f"~/.openclaw-{PROFILE}/openclaw.json")):
        raise SystemExit(f"no OpenClaw profile '{PROFILE}' yet: run  .venv/bin/python eval/shadow.py --make-profile")
    qs = [q for q in QUESTIONS if not a.only or q["id"] in a.only]
    if a.selftest:
        qs = [q for q in QUESTIONS if q["id"] == "p1"]
    stack = Stack(a.selftest)
    t0 = time.time()
    try:
        stack.start()
        hc, ac = login(f"http://localhost:{PORT_LOCAL}", stack.pw), login(f"http://localhost:{PORT_AGENT}", stack.pw)
        hp, ap_ = load(hc), load(ac)
        report = {"selftest": a.selftest, "pipeline": diff_pipeline(hp, ap_), "questions": {}}
        cands = []
        if report["pipeline"]:
            cands.append(candidate("(upload of the Site B, portal and hit files)", None, None, report["pipeline"], "pipeline"))
        for q in qs:
            h, ag = ask(hc, stack.key, q), ask(ac, stack.key, q)
            bad, info = diff_answers(h, ag)
            report["questions"][q["id"]] = {"disagreements": bad, "info": info, "helper_mode": h["mode"], "agent_mode": ag["mode"],
                                            "helper": {"reply": h["reply"], "sources": h["sources"], "calls": [{"name": c["name"], "args": c["args"]} for c in h["calls"]]},
                                            "agent": {"reply": ag["reply"], "sources": ag["sources"], "calls": [{"name": c["name"], "args": c["args"]} for c in ag["calls"]]}}
            if bad:
                cands.append(candidate(q["q"], h, ag, bad, q["id"]))
    finally:
        stack.stop()
    # INVALID only when no tool call from the agents reached this check's server at all (the gateway is not wired to it).
    # One question with no call is a real difference: the agent answered without looking.
    invalid = bool(report["questions"]) and all(not v["agent"]["calls"] for v in report["questions"].values()) and any(v["helper"]["calls"] for v in report["questions"].values())
    n_bad = len(report["pipeline"]) + sum(len(v["disagreements"]) for v in report["questions"].values())
    print(f"\nShadow-diff {'SELFTEST ' if a.selftest else ''}(agent against code, generated data), {time.time()-t0:.0f}s")
    print("pipeline:", "same files and flags" if not report["pipeline"] else report["pipeline"])
    for qid, v in report["questions"].items():
        print(f"{qid}: {'no difference' if not v['disagreements'] else 'DISAGREEMENT'}  (helper {v['helper_mode']}, agent {v['agent_mode']})")
        for x in v["disagreements"]:
            print("   !", x)
        for x in v["info"]:
            print("   i", x)
    report["disagreements"] = n_bad
    json.dump(report, open(a.out, "w"), indent=1)
    if invalid:
        print("INVALID RUN: no tool call from the agents reached this check's server, so the gateway is not wired to it; do not read the differences above.")
        sys.exit(2)
    if cands and not a.no_write and not a.selftest:
        print(f"{append_candidates(cands)} candidate(s) appended to {CAND}")
    if a.selftest:
        seen = any("p1" == qid and v["disagreements"] for qid, v in report["questions"].items())
        print("SELFTEST:", "the planted defect was seen" if seen else "the planted defect was NOT seen")
        sys.exit(0 if seen else 1)
    sys.exit(1 if n_bad else 0)


if __name__ == "__main__":
    main()
