#!/usr/bin/env python3
"""Command-line client for the Lab Linker API, used by every Lab Linker skill.

Standard library only, so it runs wherever OpenClaw runs.

  LAB_API_URL   base URL of the API (default http://localhost:8000)
  LAB_API_KEY   shared key, if the API requires one

Examples:
  lablinker.py tool find_experiment query="Site B today"
  lablinker.py tool compare_experiments
  lablinker.py tool run_recount threshold_factor=2.5 wait=true requested_by="Dr. Okafor"
  lablinker.py flags open
  lablinker.py stage extraction batch_ab12 token=<stage token from the task message>
  lablinker.py relay-approval flag_123 code=K7Q-4MD comment="checked the scope"
  lablinker.py upload B notes.txt image1.png
  lablinker.py files | graph | experiments | ontology | datasets
"""

import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = os.environ.get("LAB_API_URL", "http://localhost:8000").rstrip("/")
KEY = os.environ.get("LAB_API_KEY", "")
CALLER = os.environ.get("LAB_CALLER", "OpenClaw agent")


def request(method, path, body=None, headers=None):
    data = None
    hdrs = {"Accept": "application/json", **(headers or {})}
    if KEY:
        hdrs["X-Lab-Key"] = KEY
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    elif isinstance(body, bytes):
        data = body
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw[:1] in "[{" else raw
    except urllib.error.HTTPError as exc:
        sys.exit(f"Lab Linker API error {exc.code}: {exc.read().decode()[:500]}")
    except urllib.error.URLError as exc:
        sys.exit(f"Cannot reach the Lab Linker API at {BASE}: {exc.reason}")


def kv(args):
    out = {}
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            out[k] = v
    return out


def upload(site, paths):
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("site", site), ("actor", CALLER)):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for p in paths:
        path = Path(p)
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{path.name}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + path.read_bytes() + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    return request("POST", "/api/uploads", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def show(result):
    if isinstance(result, dict) and "answer" in result:
        print(result["answer"])
        if result.get("sources"):
            print("\nSources: " + ", ".join(map(str, result["sources"])))
    else:
        print(json.dumps(result, indent=2, default=str))


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "tool":
        show(request("POST", f"/api/tools/{rest[0]}", {"args": kv(rest[1:]), "caller": CALLER}))
    elif cmd == "tools":
        show(request("GET", "/api/tools"))
    elif cmd == "flags":
        status = rest[0] if rest else "open"
        for f in request("GET", f"/api/flags?status={status}"):
            print(f"[{f['id']}] {f['severity'].upper()}: {f['title']}\n    {f['detail']}\n"
                  f"    Proposed: {(f.get('proposal') or {}).get('summary')}")
    elif cmd == "relay-approval":
        # Agents cannot decide. A person mints a one-time code in the web app for ONE item and ONE decision;
        # the server records that person's name. Without a valid code this is refused.
        flag_id, args = rest[0], kv(rest[1:])
        if not args.get("code"):
            sys.exit("This needs code=<the one-time code the person copied from the review queue>. Agents never decide on their own.")
        show(request("POST", f"/api/flags/{flag_id}/decision", {"code": args["code"], "comment": args.get("comment", "")}))
    elif cmd == "stage":
        # A pipeline agent runs its one stage. The token in the task message is good for that stage only.
        name, batch, args = rest[0], rest[1], kv(rest[2:])
        if not args.get("token"):
            sys.exit("This needs token=<the stage token from your task message>.")
        show(request("POST", f"/api/pipeline/{batch}/{name}", {}, headers={"X-Stage-Token": args["token"]}))
    elif cmd == "upload":
        show(upload(rest[0], rest[1:]))
    elif cmd in ("files", "graph", "experiments", "ontology", "datasets", "agents", "status", "jobs"):
        show(request("GET", f"/api/{cmd}"))
    else:
        sys.exit(f"Unknown command {cmd}. Run with --help.")


if __name__ == "__main__":
    main(sys.argv[1:])
