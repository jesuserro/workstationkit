"""Structured runtime reports preserve evidence and distinguish expected UNKNOWN."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("runtime_report", ROOT / "scripts/maintenance/runtime_report.py")
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


def capture():
    rows = {name: {"gate": "UNKNOWN", "auth": "STORED_UNVERIFIED", "execution": "NOT_PROBED"}
            for name in r.DISPLAY}
    rows["go"]["auth"] = "CREDENTIAL_AVAILABLE"
    rows["dc"].update(auth="TUNNEL_UNVERIFIED", execution="LOCAL_READY")
    for name in ("cursor", "vercel", "neon"):
        rows[name].update(gate="PASS", auth="VERIFIED", execution="VERIFIED_READONLY")
    rows["vercel"]["renewal"] = "RENEWED"
    return {"gate": "UNKNOWN", "policy": "NATIVE_RENEWAL_NO_MODEL_EXECUTION", "runtimes": rows}


def test_expected_unknown_and_renewed_are_not_warnings():
    md, events = r.build_section(capture(), None, None, 1)
    assert "No actionable runtime findings" in md
    assert "RENEWED" in md and "LOCAL_READY" in md
    assert all(row[0] == "CHECKED" for row in events)
    assert any(row[1] == "runtime Vercel" and row[3] == "RENEWED" for row in events)
    assert events[-1][3] == "UNKNOWN"


@pytest.mark.parametrize("kind", ["hold", "timeout", "malformed", "bad_exit", "inconsistent"])
def test_real_failures_are_actionable(kind):
    value = capture()
    rc = 1
    if kind == "hold":
        value["gate"] = "HOLD"
        value["runtimes"]["neon"].update(gate="HOLD", auth="AUTH_EXPIRED", recovery="RENEW_AVAILABLE",
                                         renewal="TRANSIENT_FAILURE")
    elif kind == "timeout":
        value["runtimes"]["codex"]["probes"] = {"version": {"state": "TIMEOUT"}}
    elif kind == "malformed":
        value["runtimes"]["go"] = "bad"
    elif kind == "bad_exit":
        rc = 2
    else:
        value["gate"] = "PASS"
    md, events = r.build_section(value, None, None, rc)
    assert "Actionable findings" in md
    assert events[-1][0] == "WARN"
    assert all(len(row) == 5 for row in events)


def test_hold_with_unknown_cause_never_claims_no_actionable():
    value = capture()
    value["gate"] = "HOLD"
    value["runtimes"]["neon"]["gate"] = "HOLD"
    md, events = r.build_section(value, None, None, 1)
    assert "HOLD without a recognized cause" in md
    assert events[-1][0] == "WARN"


def test_invalid_or_missing_capture_warns(tmp_path):
    p = tmp_path / "capture.json"
    assert r.load_document(str(p))[0] is None
    p.write_text("invalid")
    assert r.load_document(str(p))[0] is None
    p.write_text(json.dumps({"gate": "PASS", "runtimes": {"cursor": {"gate": "PASS"}}}))
    assert r.load_document(str(p))[0] is None
    md, events = r.build_section(None, None, "invalid evidence", 2)
    assert "invalid evidence" in md and events[0][0] == "WARN"


def test_tsv_has_no_empty_or_multiline_fields(tmp_path):
    p = tmp_path / "events.tsv"
    r.write_events(p, [["WARN", "runtime neon", "", "HOLD", "bad\tline\nnext"]])
    fields = p.read_text().splitlines()[1].split("\t")
    assert fields == ["WARN", "runtime neon", "-", "HOLD", "bad line next"]
