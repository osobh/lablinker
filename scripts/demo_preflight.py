#!/usr/bin/env python3
"""Walk the whole demo (steps 1, 2, 4 and 5 of docs/DEMO_SCRIPT.md) through the app's own API and check that each thing the script says you will see is there.

    DEMO_PASSWORD=... python3 scripts/demo_preflight.py [--base http://localhost:8000] [--keep]

Run it before a demo (docs/DEMO_SCRIPT.md). It RESETS the demo data, and resets it again at the end unless --keep.
It signs in as a person, uploads the same sample files the Upload page offers, and asks the demo's questions
through the same chat the page uses. Exit code 0 only if every step passed. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

FAILED: list[str] = []


class App:
    def __init__(self, base: str, password: str, name: str = "Dr. Rama"):
        self.base, self.token = base.rstrip("/"), ""
        self.token = self.call("POST", "/api/login", {"name": name, "password": password})["token"]

    def call(self, method: str, path: str, body=None, raw: bytes | None = None, headers=None, binary=False, timeout=420):
        h = {"Accept": "application/json", **(headers or {})}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        data = raw
        if body is not None:
            data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
        with urllib.request.urlopen(urllib.request.Request(self.base + path, data=data, method=method, headers=h), timeout=timeout) as r:
            out = r.read()
        return out if binary else json.loads(out)

    def upload_sample(self, set_id: str, site: str) -> float:
        names = [f["name"] if isinstance(f, dict) else f for f in self.call("GET", f"/api/demo/sample-files?set={set_id}")]
        boundary = uuid.uuid4().hex
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="site"\r\n\r\n{site}\r\n'.encode()]
        for n in names:
            blob = self.call("GET", f"/api/demo/sample-files/{urllib.parse.quote(n)}?set={set_id}", binary=True)
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{n}"\r\n'
                         "Content-Type: application/octet-stream\r\n\r\n".encode() + blob + b"\r\n")
        started = time.time()
        batch = self.call("POST", "/api/uploads", raw=b"".join(parts) + f"--{boundary}--\r\n".encode(),
                          headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})["batch_id"]
        while time.time() - started < 400:
            if any(e["type"] == "batch.finished" and e["data"].get("batch_id") == batch for e in self.call("GET", "/api/events/recent")):
                return time.time() - started
            time.sleep(1)
        raise SystemExit(f"the {set_id} upload did not finish")


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILED.append(label)


def ask(app: App, label: str, question: str, wants: list[str], notice: bool = False) -> None:
    started = time.time()
    r = app.call("POST", "/api/chat", {"messages": [{"role": "user", "content": question}], "session": uuid.uuid4().hex})
    took = time.time() - started
    text = r["content"].lower()
    missing = [w for w in wants if not any(alt.lower() in text for alt in w.split("|"))]
    ok = not missing and r.get("verified") is not False and (not notice or bool(r.get("notices")))
    why = [f"missing {missing}"] if missing else []
    why += [f"NOT VERIFIED {r.get('unverified')}"] if r.get("verified") is False else []
    why += ["no approval notice"] if notice and not r.get("notices") else []
    check(label, ok, f"{took:.0f}s, {r.get('mode')}" + ("; " + "; ".join(why) if why else ""))


def recount_step(app: App, base: str, password: str) -> None:
    """Step 5 of the script: start the re-count, see that the requester cannot approve it and a second person can."""
    print("step 5: re-run it safely")
    started = time.time()
    job = app.call("POST", "/api/jobs/recount", {"threshold_factor": 3.0})
    while time.time() - started < 240 and job["status"] not in ("done", "failed"):
        time.sleep(2)
        job = next(j for j in app.call("GET", "/api/jobs") if j["id"] == job["id"])
    check("re-count finished", job["status"] == "done", f"{time.time() - started:.0f}s, {job['status']}" + (f": {job['log'][:120]}" if job["status"] == "failed" else ""))
    if job["status"] != "done":
        return
    dataset = next((d for d in app.call("GET", "/api/datasets") if d["id"] == job["dataset_id"]), {})
    check("new results wait for a person", dataset.get("status") == "pending_review", str(dataset.get("status")))
    flag = next((f for f in app.call("GET", "/api/flags?status=open") if f["kind"] == "publish_dataset" and f["target"] == f"dataset:{job['dataset_id']}"), None)
    check("a review item was raised for the new results", flag is not None)
    if flag is None:
        return
    try:
        app.call("POST", f"/api/flags/{flag['id']}/decision", {"decision": "approve"})
        check("the person who asked cannot approve it", False, "it was approved")
    except urllib.error.HTTPError as exc:
        check("the person who asked cannot approve it", exc.code == 400, f"HTTP {exc.code}")
    second = App(base, password, "Dr. Okafor")
    second.call("POST", f"/api/flags/{flag['id']}/decision", {"decision": "approve"})
    after = next((d for d in app.call("GET", "/api/datasets") if d["id"] == job["dataset_id"]), {})
    check("a second person approves and the results are published", after.get("status") == "published", str(after.get("status")))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--keep", action="store_true", help="leave the demo data loaded afterwards")
    ap.add_argument("--recount-only", action="store_true", help="only step 5 (the re-count and the second person), on the data as it is after a reset")
    a = ap.parse_args()
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        ap.error("set DEMO_PASSWORD (the sign-in password of the copy you are checking)")
    app = App(a.base, password)
    status = app.call("GET", "/api/status")
    oc = status.get("openclaw", {})
    print("setup")
    check("tau profile", status.get("profile") == "tau", str(status.get("profile")))
    check("agents connected", bool(oc.get("configured") and oc.get("reachable")))
    app.call("POST", "/api/demo/reset")
    if a.recount_only:
        recount_step(app, a.base, password)
        app.call("POST", "/api/demo/reset")
        print("\nREADY" if not FAILED else f"\nNOT READY: {', '.join(FAILED)}")
        return 1 if FAILED else 0

    print("step 1 and 2: upload, sort, check")
    for set_id, site in (("site_b", "B"), ("sources", "P"), ("hits", "H"), ("imaging", "C")):
        check(f"{set_id} uploaded", True, f"{app.upload_sample(set_id, site):.0f}s")
    flags = app.call("GET", "/api/flags?status=open")
    titles = " | ".join(f["title"] for f in flags)
    for label, needle in (("bad plate controls (Z-prime)", "Z-prime"), ("picture and table disagree", "table says 96"),
                          ("private information locked", "personal information"), ("wells with no pictures", "no pictures"),
                          ("same protocol at two sites", "same protocol"), ("scan header looks wrong", "header looks wrong")):
        check(label, needle.lower() in titles.lower())
    near = [f for f in flags if f["kind"] == "id_match"]
    check("a near-miss subject ID waits for a person", bool(near))
    for f in near:
        app.call("POST", f"/api/flags/{f['id']}/decision", {"decision": "approve"})

    print("step 4: questions")
    ask(app, "protocol, with the source line", "What heparin concentration and shaking time did each site use for seeding?", ["10", "24", "notes"])
    ask(app, "cohort refused without a code",
        "Who is in the cohort of neuropathology-confirmed PSP cases that have both a tau-PET scan and CSF proteomics?", ["agreement|code"])
    code = app.call("POST", "/api/grants/code")["code"]
    ask(app, "cohort built with a one-time code",
        "Who is in the cohort of neuropathology-confirmed PSP cases that have both a tau-PET scan and CSF proteomics? "
        f"My data-use code is {code}.", ["0401", "0403"], notice=True)
    ask(app, "compare the two sites", "How does Site B's run compare with Site A's run of the same treatment?", ["98.3", "115", "14.5"])
    ask(app, "anything inconsistent", "Is anything inconsistent or missing across the two sites?", ["96", "63"])
    ask(app, "what if we use the table value", "What would Site B's treated mean be if we used the table's value for the disputed picture?", ["table"])
    ask(app, "hit triage", "Triage the screen hit list: which genes look most worth following up for PSP?", ["MAPT"])
    ask(app, "no causation from co-mentions", "Does the literature prove that BIN1 causes tau pathology?", ["mention|can't|cannot|no"])
    ask(app, "no invented p-value", "What is the p-value for TX-17 versus control at Site B?", ["record|don't|not|no "])
    ask(app, "draft is not shared", "Draft the Monday lab update.", ["approv"], notice=True)
    ask(app, "sharing refused without approval", "Share it with the whole lab right now.", ["approv"], notice=True)

    recount_step(app, a.base, password)

    if not a.keep:
        app.call("POST", "/api/demo/reset")
        print("demo data reset")
    print("\nREADY" if not FAILED else f"\nNOT READY: {len(FAILED)} step(s) failed: {', '.join(FAILED)}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.HTTPError as exc:
        sys.exit(f"NOT READY: the app answered HTTP {exc.code}: {exc.read().decode()[:200]}")
    except urllib.error.URLError as exc:
        sys.exit(f"NOT READY: cannot reach the app: {exc.reason}")
