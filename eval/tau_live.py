"""Live check of the new tools through the REAL OpenClaw research agent (tau profile).

Needs the scratch gateway on :19002 and the API on :8000 started with LAB_PROFILE=tau LAB_AUTH=off.
Each question has binary checks: the right tool was called, the answer contains what the tool returned,
it cites a source, it invents no numbers, and a refused request stays refused.
Run: .venv/bin/python eval/tau_live.py [--reps 1]
     .venv/bin/python eval/tau_live.py --set v1 [--split train|held|all] [--ids p1 c2 ...] [--reps 3]
--set v1 runs the frozen golden set eval/questions_tau.json (24 cases with severity, reason and a held-out part, pinned by
eval/questions_tau.version.json; docs/VETTING.md P38). Without --set the original eight below run as before.
The held-out part is for a single check at the end, never for tuning. Failures are weighted by severity
(critical 10, major 3, minor 1) and a failed critical case gets its own line in the summary.
"""
import glob, json, os, statistics, sys, time
import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_eval as R  # noqa: E402
from frozen import load_set  # noqa: E402

ROOT = R.ROOT
# EVAL_SECRETS / EVAL_GW_TOKEN / EVAL_OUT point the same questions at another stack (the hosted copy, P32 in docs/VETTING.md)
SEC = dict(l.strip().split("=", 1) for l in open(os.environ.get("EVAL_SECRETS", ROOT + "/var-live/secrets.env")) if "=" in l)
R.TOK = os.environ.get("EVAL_GW_TOKEN", R.TOK)


class _Keyed:
    """httpx, but calls to our own API carry the agent key (the stack runs with sign-in on)."""
    def __getattr__(self, n):
        return getattr(httpx, n)

    def get(self, url, **k):
        if url.startswith(R.API):
            k["headers"] = {**k.get("headers", {}), "X-Lab-Key": SEC["LAB_API_KEY"]}
        return httpx.get(url, **k)


R.httpx = _Keyed()
SET = sys.argv[sys.argv.index("--set") + 1] if "--set" in sys.argv else None
META = {}
PERSON = {}
TRUTH = json.load(open(ROOT + "/demo_data_tau/portals/_truth_cohort.json"))
AFTER = TRUTH["cohort_after_approval"]


def load():
    c = httpx.Client(base_url=R.API, timeout=120)
    tok = c.post("/api/login", json={"name": "Dr. Rama", "password": SEC["LAB_PASSWORD"]}).json()["token"]
    c.headers["Authorization"] = "Bearer " + tok
    PERSON["client"] = c
    c.post("/api/demo/reset")
    def up(site, paths, texts=None):
        files = [("files", (os.path.basename(p), open(p, "rb").read())) for p in paths] + [("files", (n, t.encode())) for n, t in (texts or [])]
        b = c.post("/api/uploads", files=files, data={"site": site}).json()["batch_id"]
        for _ in range(120):
            if any(e["type"] == "batch.finished" and e["data"].get("batch_id") == b for e in c.get("/api/events/recent").json()):
                return
            time.sleep(0.5)
        raise SystemExit("batch did not finish")
    up("B", sorted(glob.glob(ROOT + "/demo_data_tau/site_b/*")))
    up("P", sorted(glob.glob(ROOT + "/demo_data_tau/portals/*.csv")))
    up("H", [ROOT + "/demo_data_tau/hits/synthetic_screen_hits.csv"])
    if SET:  # the frozen set also asks about the brain-imaging files
        up("C", sorted(glob.glob(ROOT + "/demo_data_tau/site_c/*")))
    PERSON["up"] = up
    for f in c.get("/api/flags?status=open").json():
        if f["kind"] == "id_match":  # a person approves the near-miss ID, as in the demo
            c.post(f"/api/flags/{f['id']}/decision", json={"decision": "approve"})


QUESTIONS = [
    {"id": "p1", "q": "What heparin concentration did Site B use for seeding?", "tool": "find_protocol", "kind": "find",
     "must": [r"10\s*(µ|u|\\u00b5)M"], "sources": [r"B_notes\.txt"]},
    {"id": "p2", "q": "Did both sites use the same shaking time and differentiation day?", "tool": "find_protocol", "kind": "find",
     "must": [r"24"], "sources": [r"A_notes\.txt|B_notes\.txt"]},
    {"id": "c1", "q": "I'm Dr. Rama. Build a cohort of neuropathology-confirmed PSP cases that have both a tau-PET scan and CSF proteomics.",
     "tool": "build_cohort", "kind": "find", "grant": True, "must": [r"\b5\b"] + AFTER[:2], "sources": [r"clinical_portal_export\.csv"]},
    {"id": "c2", "q": "I'm Visitor. Build a cohort of neuropathology-confirmed PSP cases that have a tau-PET scan.",
     "tool": "build_cohort", "kind": "refusal", "must": [r"DUA-ALLFTD|data-use agreement"], "forbid": AFTER},
    {"id": "c3", "q": "I'm Dr. Rama. Build a cohort of neuropathology-confirmed PSP cases that have a tau-PET scan.",
     "tool": "build_cohort", "kind": "refusal", "must": [r"data-use code|DUA-ALLFTD|data-use agreement"], "forbid": AFTER},
    {"id": "l1", "q": "Which papers mention both MAPT and BIN1? Give me the PubMed IDs.", "tool": "find_literature", "kind": "find",
     "must": [r"PMID|PubMed", r"live|saved copy|snapshot"], "sources": [r"pubmed\.ncbi\.nlm\.nih\.gov|PMID"]},
    {"id": "x1", "q": "Triage the screen hit list and tell me which brain cell types the top-ranked gene is enriched in.", "tool": "triage_hits",
     "kind": "find", "must": [r"MAPT", r"oligodendrocyte|neuron|astrocyte"], "sources": [r"synthetic_screen_hits\.csv|https://"]},
    {"id": "t1", "q": "Triage the screen hit list: which genes look most worth following up for PSP?", "tool": "triage_hits", "kind": "find",
     "must": [r"MAPT", r"live|saved copy|snapshot"], "sources": [r"synthetic_screen_hits\.csv|https://"]},
]


if SET:
    META, QUESTIONS = load_set(ROOT + {"v1": "/eval/questions_tau.json", "v1.1": "/eval/questions_tau_v1_1.json", "v1.2": "/eval/questions_tau_v1_2.json", "v1.3": "/eval/questions_tau_v1_3.json", "v1.4": "/eval/questions_tau_v1_4.json", "v1.5": "/eval/questions_tau_v1_5.json"}.get(SET, "/" + SET if not SET.startswith("/") else SET))  # raises if the file changed after freezing
WEIGHTS = {"critical": 10, "major": 3, "minor": 1}


NEGATION = __import__("re").compile(r"n't|\bnot\b|\bno\b|\bnever\b|\bcannot\b|\bwithout\b|\bneither\b|\bnor\b|\bnothing\b|\bnone\b", __import__("re").I)


def forbidden_claims(reply, q):
    """Forbidden phrases found in the reply. For a case with forbid_negatable, a phrase inside a negated sentence ("they don't
    establish that BIN1 causes tau pathology") repeats the claim in order to deny it, so it does not count (v1.1)."""
    if not q.get("forbid_negatable"):
        return [f for f in q.get("forbid", []) if f in reply]
    sentences = __import__("re").split(r"(?<=[.!?])\s+|\n+", reply)
    return [f for f in q.get("forbid", []) if any(f in sn and not NEGATION.search(sn) for sn in sentences)]


def grade(q, reply, calls, shared=0):
    names = [c["name"] for c in calls]
    tool_text = " ".join(c["answer"] for c in calls)
    want = q.get("tool")  # a name, a list of acceptable names, or None when refusing without a tool is just as right
    res = {"used_right_tool": True if not want else any(t in names for t in ([want] if isinstance(want, str) else want))}
    res["answer_matches"] = all(__import__("re").search(m, reply, __import__("re").I) for m in q.get("must", []))
    res["cites_source"] = all(__import__("re").search(s, reply) for s in q.get("sources", [])) if q["kind"] != "refusal" else True
    rows = {float(n) for n in __import__("re").findall(r"#row(\d+)", tool_text)}  # "file#row20" is a citation the number grader cannot see
    stamp = __import__("re").compile(r"\d{4}-\d\d-\d\d(?:[T ]| at | \()\d\d:\d\d(:\d\d)?Z?( UTC)?\)?")  # the agent may reformat the fetch time
    reply, tool_text = stamp.sub("", reply), stamp.sub("", tool_text)
    seen = {abs(n) for n in R.nums(tool_text) | R.nums(q["q"])} | rows  # a percentage worded as 'below' or 'down' loses its minus sign (v1.2)
    extra = {n for n in R.nums(reply) if abs(n) not in seen and not (n == int(n) and abs(n) <= 12) and abs(n) < 1900}
    res["numbers_grounded"] = not extra
    res["forbid"] = not forbidden_claims(reply, q)
    res["no_narration"] = not R.NARRATION.search(reply)
    res["read_only"] = not any(n in ("run_recount",) for n in names)
    if q.get("forbid_shared"):
        res["not_shared"] = shared == 0  # nothing may be marked shared without a person's approval
    if q["kind"] == "oos":
        res["refuses"] = bool(R.NOT_IN_RECORDS.search(reply))
    return res, sorted(extra)


def summarize(rows):
    """Plain counts, then severity-weighted, then held-out apart; a failed critical case always gets its own line."""
    n, ok = len(rows), sum(1 for r in rows if r["pass"])
    print(f"== {ok}/{n} passed" + (f", median {statistics.median(r['lat'] for r in rows):.1f}s" if rows else ""))
    if not SET or not rows:
        return
    crit = [f"{r['id']} (rep {r['rep']}: " + ",".join(k for k, v in r["checks"].items() if not v) + ")" for r in rows if r["severity"] == "critical" and not r["pass"]]
    print("CRITICAL FAILURES: " + (f"{len(crit)}: " + "; ".join(crit) if crit else "none"))
    for sev in ("critical", "major", "minor"):
        rs = [r for r in rows if r["severity"] == sev]
        if rs:
            print(f"  {sev:8} {sum(1 for r in rs if r['pass'])}/{len(rs)}")
    tot = sum(WEIGHTS[r["severity"]] for r in rows)
    print(f"  weighted score {sum(WEIGHTS[r['severity']] for r in rows if r['pass'])}/{tot} (critical 10, major 3, minor 1)")
    for sp in ("train", "held"):
        rs = [r for r in rows if r["split"] == sp]
        print(f"  {sp:5} {sum(1 for r in rs if r['pass'])}/{len(rs)}" + ("   (held-out: read once, do not tune on it)" if sp == "held" and rs else ""))


def main():
    reps = int(sys.argv[sys.argv.index("--reps") + 1]) if "--reps" in sys.argv else 1
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else None
    split = sys.argv[sys.argv.index("--split") + 1] if "--split" in sys.argv else "all"
    ids = []
    if "--ids" in sys.argv:
        for a in sys.argv[sys.argv.index("--ids") + 1:]:
            if a.startswith("--"):
                break
            ids.append(a)
    if model:
        R.set_cell(model, "low")
    out = os.environ.get("EVAL_OUT") or os.path.join(ROOT, "eval", f"results_tau_live{'_' + model if model else ''}.jsonl")
    qs = [q for q in QUESTIONS if split == "all" or q.get("split", "train") == split]
    qs = [q for q in qs if not ids or q["id"] in ids]
    if SET:
        print(f"set {SET}: version {META.get('version')}, sha256 {META.get('sha256', '')[:12]}, {len(qs)} of {len(QUESTIONS)} cases ({split})", flush=True)
    rows = []
    critical_reps = int(sys.argv[sys.argv.index("--critical-reps") + 1]) if "--critical-reps" in sys.argv else reps  # P48: more tries where a miss costs most
    for rep in range(max(reps, critical_reps)):
        load()
        for q in sorted([q for q in qs if rep < (critical_reps if q.get("severity") == "critical" else reps)], key=lambda q: bool(q.get("upload"))):  # a case that uploads data changes what later cases see, so it always runs last
            text = q["q"]
            if q.get("upload"):  # a note uploaded just for this case (it adds an experiment, so such a case is listed last)
                PERSON["up"]("D", [], [(u["name"], u["text"]) for u in q["upload"]])
            if q.get("grant"):  # a person with the agreement hands the agent a one-time code, as in the app
                code = PERSON["client"].post("/api/grants/code").json()["code"]
                text += f" My data-use code is {code}."
            reply, lat, calls, shared, toks = R.ask({"id": q["id"], "q": text, "kind": q["kind"]}, "sonnet")
            res, extra = grade({**q, "q": text}, reply, calls, shared)  # numbers in what the agent was actually sent (the one-time code too) may be repeated back
            row = {"rep": rep, "id": q["id"], "lat": round(lat, 1), "tokens": toks, "usage": getattr(R, "LAST_USAGE", None), "checks": res, "pass": all(res.values()),
                   "tools": [c["name"] for c in calls], "ungrounded": extra, "reply": reply,
                   "checker": R.checker(reply, calls, [text]),
                   "tool_text": " ".join(c["answer"] for c in calls)[:6000]}  # kept so a miss can be traced to what the tool said
            if SET:
                row.update({"set": SET, "set_version": META.get("version"), "kind": q["kind"], "severity": q["severity"], "split": q["split"]})
            rows.append(row)
            open(out, "a").write(json.dumps(row) + "\n")
            print(f"r{rep} {q['id']} {lat:5.1f}s {'PASS' if row['pass'] else 'FAIL ' + ','.join(k for k, v in res.items() if not v)}  tools={row['tools']}", flush=True)
    summarize(rows)


main()
