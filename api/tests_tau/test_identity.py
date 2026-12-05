"""Who a cohort is built for (P21), the verified Access name (P22) and what the audit keeps (P24).

Runs with the tau tests (own process: LAB_PROFILE=tau python -m pytest -q tests_tau). Auth is switched on per test.
"""

import json
import os
import time
from pathlib import Path

os.environ["LAB_PROFILE"] = "tau"
os.environ["LAB_REFDATA"] = "snapshot"
os.environ["LAB_DEMO_PACE"] = "0"
os.environ.setdefault("LAB_DATA_DIR", str(Path(__file__).resolve().parents[2] / "var-test-tau"))
os.environ["LAB_API_KEY"] = "agent-key-for-tests"
os.environ["LAB_PASSWORD"] = "lab-pass"

import jwt  # noqa: E402
import pytest  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.main import app  # noqa: E402

DEMO = Path(__file__).resolve().parents[2] / "demo_data_tau"
AGENT = {"X-Lab-Key": "agent-key-for-tests"}
ARGS = {"diagnosis": "PSP", "basis": "neuropath", "require": "tau_pet, csf_proteomics"}


@pytest.fixture()
def secured(monkeypatch):
    monkeypatch.setenv("LAB_AUTH", "on")
    auth._PASSWORD = "lab-pass"
    auth._codes.clear()
    with TestClient(app) as c:
        h = login(c, "Dr. Rama")
        c.post("/api/demo/reset", headers=h)
        files = [("files", (p.name, p.read_bytes())) for p in sorted((DEMO / "portals").glob("*.csv"))]
        batch = c.post("/api/uploads", files=files, data={"site": "P"}, headers=h).json()["batch_id"]
        end = time.time() + 60
        while time.time() < end and not any(e["type"] == "batch.finished" and e["data"].get("batch_id") == batch
                                            for e in c.get("/api/events/recent", headers=h).json()):
            time.sleep(0.3)
        yield c


def login(c, name):
    t = c.post("/api/login", json={"name": name, "password": "lab-pass"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def cohort(c, headers, **extra):
    r = c.post("/api/tools/build_cohort", headers=headers, json={"args": {**ARGS, **extra}, "caller": "test"})
    assert r.status_code == 200, r.text
    return r.json()


def refused(res):
    return "data-use agreement" in res["answer"] and not res["data"]


def granted(res):
    return bool(res["data"].get("manifest"))


# --- P21 -----------------------------------------------------------------------------------------

def test_a_listed_person_gets_the_cohort_and_an_unlisted_one_does_not(secured):
    c = secured
    assert granted(cohort(c, login(c, "Dr. Rama")))
    assert refused(cohort(c, login(c, "Mallory")))      # not listed: fail closed, not the old default
    assert refused(cohort(c, login(c, "Visitor")))
    assert granted(cohort(c, login(c, "dr rama")))      # the same person by the four-eyes name rule


def test_a_typed_requester_cannot_borrow_someone_elses_agreement(secured):
    c = secured
    res = cohort(c, login(c, "Mallory"), requested_by="Dr. Rama")  # the server uses the login, not the body
    assert refused(res) and "Mallory" in res["answer"]


def test_the_agent_key_alone_never_reads_a_restricted_source(secured):
    c = secured
    for name in ("Dr. Rama", "agent (OpenClaw)", "agent Dr. Rama"):
        assert refused(cohort(c, AGENT, requested_by=name)), name


def test_a_persons_one_time_code_lets_the_agent_run_one_request_as_them(secured):
    c = secured
    assert c.post("/api/grants/code", headers=login(c, "Mallory")).status_code == 403  # no agreement, no code
    rama = login(c, "Dr. Rama")
    code = c.post("/api/grants/code", headers=rama).json()["code"]
    res = cohort(c, AGENT, grant=code)
    assert granted(res)
    again = c.post("/api/tools/build_cohort", headers=AGENT, json={"args": {**ARGS, "grant": code}})
    assert again.status_code == 403  # single use
    # an approval code is not a data-use code, and a data-use code is not an approval code
    flag = next(f for f in c.get("/api/flags?status=open", headers=rama).json())
    approval = c.post(f"/api/flags/{flag['id']}/approval-code", headers=rama, json={"decision": "approve"}).json()["code"]
    assert c.post("/api/tools/build_cohort", headers=AGENT, json={"args": {**ARGS, "grant": approval}}).status_code == 403
    code = c.post("/api/grants/code", headers=rama).json()["code"]
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=AGENT, json={"code": code}).status_code == 403


def test_the_person_behind_a_granted_cohort_cannot_publish_it_and_no_one_can_log_in_as_the_agent(secured):
    c = secured
    rama = login(c, "Dr. Rama")
    code = c.post("/api/grants/code", headers=rama).json()["code"]
    assert granted(cohort(c, AGENT, grant=code))
    flag = next(f for f in c.get("/api/flags?status=open", headers=rama).json() if f["kind"] == "publish_dataset")
    assert flag["proposal"]["requested_by"] == "Dr. Rama"  # the person, not "agent"
    own = c.post(f"/api/flags/{flag['id']}/decision", headers=rama, json={"decision": "approve"})
    assert own.status_code == 400
    assert c.post(f"/api/flags/{flag['id']}/decision", headers=login(c, "Omar"), json={"decision": "approve"}).status_code == 200
    for name in ("agent (OpenClaw)", "Agent Smith", "АGENT x"):  # the last one starts with a Cyrillic A
        assert c.post("/api/login", json={"name": name, "password": "lab-pass"}).status_code == 400, name


# --- P22 -----------------------------------------------------------------------------------------

TEAM, AUD = "labteam", "aud-tag-123"


def _keypair(kid="k1"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return key, {**jwk, "kid": kid, "alg": "RS256", "use": "sig"}


def _token(key, kid="k1", aud=AUD, exp=3600, email="rama@example.org", iss=None):
    return jwt.encode({"aud": aud, "iss": iss or f"https://{TEAM}.cloudflareaccess.com", "email": email,
                       "exp": int(time.time()) + exp}, key, algorithm="RS256", headers={"kid": kid})


def test_access_jwt_gives_the_verified_name_and_bad_ones_fall_back_to_the_typed_name(secured, monkeypatch):
    c = secured
    key, jwk = _keypair()
    other, _ = _keypair()
    monkeypatch.setenv("LAB_ACCESS_TEAM_DOMAIN", TEAM)
    monkeypatch.setenv("LAB_ACCESS_AUD", AUD)
    monkeypatch.setenv("LAB_ACCESS_NAMES", json.dumps({"rama@example.org": "Dr. Rama"}))
    monkeypatch.setattr(auth, "_jwks", lambda: [jwk])
    typed = login(c, "Mallory")

    def who(token=None, extra=None):
        h = dict(typed, **({"Cf-Access-Jwt-Assertion": token} if token else {}), **(extra or {}))
        return c.get("/api/auth", headers=h).json()["name"]

    assert who() == "Mallory"                                        # no JWT: typed name
    assert who(_token(key)) == "Dr. Rama"                            # verified name replaces the typed one
    assert granted(cohort(c, dict(typed, **{"Cf-Access-Jwt-Assertion": _token(key)})))
    assert who(_token(other)) == "Mallory"                           # signed by a key Access never published
    assert who(_token(key, aud="someone-elses-app")) == "Mallory"    # wrong audience
    assert who(_token(key, exp=-10)) == "Mallory"                    # expired
    assert who(_token(key, iss="https://evil.cloudflareaccess.com")) == "Mallory"
    assert who(extra={"Cf-Access-Authenticated-User-Email": "rama@example.org"}) == "Mallory"  # the bare header is never trusted
    # a verified JWT does not replace the password: without a session it opens nothing
    assert c.get("/api/files", headers={"Cf-Access-Jwt-Assertion": _token(key)}).status_code == 401


def test_access_is_off_unless_configured(secured, monkeypatch):
    c = secured
    key, jwk = _keypair()
    monkeypatch.delenv("LAB_ACCESS_TEAM_DOMAIN", raising=False)
    monkeypatch.setattr(auth, "_jwks", lambda: [jwk])
    h = dict(login(c, "Mallory"), **{"Cf-Access-Jwt-Assertion": _token(key)})
    assert c.get("/api/auth", headers=h).json()["name"] == "Mallory"


# --- P24 -----------------------------------------------------------------------------------------

def test_audit_and_streams_keep_who_but_not_free_text_or_codes(secured):
    c = secured
    rama = login(c, "Dr. Rama")
    code = c.post("/api/grants/code", headers=rama).json()["code"]
    assert granted(cohort(c, AGENT, grant=code))
    typed_text = "ZEBRAQUERY protein aggregation in my private notebook"
    assert c.post("/api/tools/find_experiment", headers=AGENT, json={"args": {"query": typed_text}}).status_code == 200
    c.post("/api/chat", headers=rama, json={"messages": [{"role": "user", "content": "ZEBRACHAT who is in the cohort?"}]})
    flag = next(f for f in c.get("/api/flags?status=open", headers=rama).json())
    approval = c.post(f"/api/flags/{flag['id']}/approval-code", headers=rama, json={"decision": "approve"}).json()["code"]
    c.post(f"/api/flags/{flag['id']}/decision", headers=AGENT, json={"code": approval, "comment": "ZEBRACOMMENT because reasons"})
    everything = json.dumps([c.get("/api/audit?limit=1000", headers=rama).json(),
                             # the recent-calls list also keeps each tool's ANSWER (the eval harness grades against it),
                             # and an answer may quote the question back, so only the arguments are held to the rule
                             [{"name": t["name"], "args": t["args"]} for t in c.get("/api/tools/recent", headers=AGENT).json()],
                             # chat.message events are the shared window's live view of the conversation: shown on purpose, so not held to the rule
                             [e for e in c.get("/api/events/recent", headers=rama).json() if e["type"] != "chat.message"]])
    for secret in (code, approval, "ZEBRAQUERY", "ZEBRACHAT", "ZEBRACOMMENT"):
        assert secret not in everything, secret
    assert "Dr. Rama" in everything and "used tool build_cohort" in everything  # who and what stay
    assert "find_experiment" in everything
