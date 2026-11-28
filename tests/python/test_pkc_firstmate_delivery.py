"""Contracts for Director-side FirstMate delivery verification (previous review)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import pkc_firstmate_delivery as delivery  # noqa: E402

NOTE = ROOT / "scripts/pkc-firstmate-note.sh"
MODULE = ROOT / "scripts/pkc_firstmate_delivery.py"


def _run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _install_note_stub(tmp_path: Path, body: str) -> tuple[Path, Path]:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    log = tmp_path / "inbox.log"
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        f"#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> {log}\n{body}",
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)
    return firstmate, log


def _run_note(tmp_path: Path, firstmate: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return _run(
        "bash",
        str(NOTE),
        *args,
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home"),
            "PKC_FIRSTMATE_DELIVERY": str(MODULE),
        },
    )


def test_module_surfaces_and_forbids_false_publication_claims() -> None:
    text = MODULE.read_text(encoding="utf-8")
    assert "pkc-firstmate-delivery.v1" in text
    assert "chatgpt_push" in text
    assert "queued_not_consumed" in text
    for forbidden in ("herdr --session", "fm-watch.sh", "inotify", "kill -9"):
        assert forbidden not in text, forbidden


def test_classify_queued_not_consumed_despite_healthy_readiness() -> None:
    result = delivery.classify_delivery(
        note_id="n1",
        request_id="req-queued",
        note={"id": "n1", "announced": True},
        announce={"id": "n1", "announced": True},
        receipts={
            "schema": "fm-inbox-receipts.v1",
            "pending": [{"id": "n1", "request_id": "req-queued", "status": "queued"}],
            "handled": [],
            "replies": [],
        },
        ready={
            "can_receive": True,
            "wake_consumer": {"state": "healthy", "reason": "supervised"},
            "lock": {"state": "held", "pid": 1},
        },
        wait_reply_seconds=5,
        wait_reply_timed_out=True,
    )
    assert result["phase"] == "announced"
    assert result["verdict"] == "queued_not_consumed"
    assert result["claims"]["announced"] is True
    assert result["claims"]["consumed"] is False
    assert result["claims"]["chatgpt_push"] is False
    assert "upstream FirstMate wake limitation" in (result.get("blocked_reason") or "")


def test_classify_delayed_wake_eventually_replied() -> None:
    before = delivery.classify_delivery(
        note_id="n2",
        request_id="req-delay",
        note={"id": "n2", "announced": True},
        announce={"id": "n2", "announced": True},
        receipts={
            "pending": [{"id": "n2", "request_id": "req-delay"}],
            "handled": [],
            "replies": [],
        },
        ready={"can_receive": True, "wake_consumer": {"state": "healthy"}},
        wait_reply_timed_out=False,
    )
    assert before["phase"] == "announced"
    after = delivery.classify_delivery(
        note_id="n2",
        request_id="req-delay",
        note={"id": "n2", "announced": True},
        announce={"id": "n2", "announced": True},
        receipts={
            "pending": [],
            "handled": [
                {
                    "id": "n2",
                    "request_id": "req-delay",
                    "acknowledged": True,
                    "reply": {"body": "done"},
                }
            ],
            "replies": [],
        },
        ready={"can_receive": True, "wake_consumer": {"state": "healthy"}},
        wait_reply_timed_out=False,
    )
    assert after["phase"] == "completed"
    assert after["verdict"] == "replied"
    assert after["claims"]["replied"] is True


def test_classify_duplicate_delivery_replay() -> None:
    result = delivery.classify_delivery(
        note_id="n3",
        request_id="req-dup",
        note={"id": "n3", "outcome": "existing", "announced": True},
        announce={"id": "n3", "outcome": "replay", "announced": True},
        receipts={
            "pending": [],
            "handled": [
                {
                    "id": "n3",
                    "request_id": "req-dup",
                    "acknowledged": True,
                    "reply": {"body": "already"},
                }
            ],
            "replies": [],
        },
        ready={"can_receive": True},
    )
    assert result["verdict"] == "duplicate_replay_completed"
    assert result["claims"]["completed"] is True


def test_classify_stale_lock_blocks() -> None:
    result = delivery.classify_delivery(
        note_id="n4",
        request_id="req-stale",
        note={"id": "n4"},
        ready={"can_receive": False, "lock": {"state": "stale", "pid": 99}},
    )
    assert result["verdict"] == "blocked_stale_lock"
    assert "never delete locks" in (result.get("blocked_reason") or "")


def test_classify_missing_reply_ack_only() -> None:
    result = delivery.classify_delivery(
        note_id="n5",
        request_id="req-ack",
        note={"id": "n5", "announced": True},
        announce={"id": "n5", "announced": True},
        receipts={
            "pending": [],
            "handled": [
                {"id": "n5", "request_id": "req-ack", "acknowledged": True, "reply": None}
            ],
            "replies": [],
        },
        ready={"can_receive": True, "wake_consumer": {"state": "healthy"}},
        wait_reply_seconds=1,
        wait_reply_timed_out=True,
    )
    assert result["phase"] == "consumed"
    assert result["verdict"] == "ack_without_reply"
    assert result["claims"]["acknowledged"] is True
    assert result["claims"]["replied"] is False


def test_classify_exact_ack_reply_correlation_omits_unrelated() -> None:
    matched = delivery.extract_matched(
        {
            "pending": [{"id": "other-pending", "body": "NO"}],
            "handled": [
                {
                    "id": "target",
                    "request_id": "req-exact",
                    "acknowledged": True,
                    "reply": {"id": "target", "body": "YES"},
                    "body": "SECRET",
                },
                {"id": "other-handled", "reply": {"body": "NOPE"}},
            ],
            "replies": [
                {"id": "target", "body": "YES"},
                {"id": "other-reply", "body": "NOPE"},
            ],
        },
        note_id="target",
        request_id="req-exact",
    )
    assert matched["pending"] == []
    assert matched["handled"][0]["id"] == "target"
    assert "body" not in matched["handled"][0]
    assert [r["body"] for r in matched["replies"]] == ["YES"]


def test_classify_multiple_homes_isolation_by_request_id() -> None:
    """Wrong-home receipts with different request ids must not correlate."""
    result = delivery.classify_delivery(
        note_id="home-a-note",
        request_id="home-a-req",
        note={"id": "home-a-note", "announced": True},
        announce={"id": "home-a-note", "announced": True},
        receipts={
            "pending": [],
            "handled": [
                {
                    "id": "home-b-note",
                    "request_id": "home-b-req",
                    "acknowledged": True,
                    "reply": {"body": "other home"},
                }
            ],
            "replies": [{"id": "home-b-note", "body": "other home"}],
        },
        ready={"can_receive": True},
        wait_reply_timed_out=True,
        wait_reply_seconds=1,
        fm_home="/tmp/firstmate/home-a",
    )
    assert result["acknowledgement"]["handled"] is False
    assert result["claims"]["replied"] is False
    assert result["verdict"] == "queued_not_consumed" or result["verdict"] == "timeout_no_reply"
    assert result["fm_home"] == "/tmp/firstmate/home-a"


def test_note_wrapper_no_hidden_session_or_second_plane() -> None:
    script = NOTE.read_text(encoding="utf-8")
    for forbidden in (
        "herdr --session",
        "herdr session",
        "fm-watch.sh",
        "fm-watch-arm",
        "fm-wake-drain",
        "inotify",
    ):
        assert forbidden not in script, forbidden
    assert "fm-inbox.sh" in script
    assert "--repair-announce" in script
    assert "pkc_firstmate_delivery" in script


def test_note_refuses_stale_lock(tmp_path: Path) -> None:
    firstmate, log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":false,"lock":{"state":"stale","pid":149413},"wake_consumer":{"state":"unknown"}}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--request-id",
        "dotfiles-309-stale",
        "--",
        "handoff",
    )
    assert result.returncode == 2
    assert "stale" in result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == ["ready"]


def test_note_wait_reply_reports_queued_not_consumed_verdict(tmp_path: Path) -> None:
    firstmate, _log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy","reason":"supervised"}}' ;;
              note) printf '%s\\n' '{"id":"1793090001-queued","request_id":"dotfiles-309-queued","announced":true}' ;;
              announce) printf '%s\\n' '{"id":"1793090001-queued","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1793090001-queued","request_id":"dotfiles-309-queued","status":"queued"}],"handled":[],"replies":[],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        "dotfiles-309-queued",
        "--",
        "handoff",
    )
    assert result.returncode == 4
    payload = json.loads(result.stdout)
    assert payload["schema"] == "pkc-firstmate-note-result.v1"
    assert payload["verdict"] == "queued_not_consumed"
    assert payload["phase"] == "announced"
    assert payload["claims"]["announced"] is True
    assert payload["claims"]["consumed"] is False
    assert payload["claims"]["chatgpt_push"] is False
    assert payload["wait_reply_timed_out"] is True


def test_note_repair_announce_distinguishes_announce_ok_from_progress(
    tmp_path: Path,
) -> None:
    firstmate, log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy"}}' ;;
              note) printf '%s\\n' '{"id":"1793090002-repair","request_id":"dotfiles-309-repair","announced":true}' ;;
              announce) printf '%s\\n' '{"id":"1793090002-repair","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1793090002-repair","request_id":"dotfiles-309-repair","status":"queued"}],"handled":[],"replies":[],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--repair-announce",
        "--request-id",
        "dotfiles-309-repair",
        "--",
        "handoff",
    )
    assert result.returncode == 4
    payload = json.loads(result.stdout)
    repair = payload["wake_repair"]
    assert repair["attempted"] is True
    assert repair["native"] == "fm-inbox.sh announce"
    assert repair["announce_ok"] is True
    assert repair["progress"] is False
    assert repair["progress_kind"] == "none"
    assert repair["second_plane"] is False
    assert repair["hidden_session"] is False
    assert payload["acceptance"]["infrastructure_ready"] is True
    assert payload["acceptance"]["functional_e2e"] is False
    assert payload["acceptance"]["blocked_upstream"] is True
    lines = log.read_text(encoding="utf-8").splitlines()
    announce_lines = [line for line in lines if line.startswith("announce ")]
    # Initial announce + one repair announce only.
    assert len(announce_lines) == 2


def test_delivery_progress_helper_requires_phase_or_ack_advance() -> None:
    before = {
        "phase": "announced",
        "acknowledgement": {
            "acknowledged": False,
            "handled": False,
            "reply_received": False,
        },
        "claims": {"consumed": False, "replied": False},
    }
    same = delivery.delivery_progress(before, before)
    assert same["progress"] is False
    assert same["announce_success_is_not_progress"] is True
    after = {
        "phase": "consumed",
        "acknowledgement": {
            "acknowledged": True,
            "handled": True,
            "reply_received": False,
        },
        "claims": {"consumed": True, "replied": False},
    }
    moved = delivery.delivery_progress(before, after)
    assert moved["progress"] is True
    assert moved["kind"] == "consumed"


def test_note_delayed_consumption_then_reply(tmp_path: Path) -> None:
    """Receipts flip from pending→handled+reply across polls (delayed wake)."""
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    log = tmp_path / "inbox.log"
    state = tmp_path / "poll"
    state.mkdir()
    (state / "n").write_text("0", encoding="utf-8")
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            printf '%s\\n' "$*" >> {log}
            case "$1" in
              ready) printf '%s\\n' '{{"can_receive":true,"lock":{{"state":"held","pid":1}},"wake_consumer":{{"state":"healthy"}}}}' ;;
              note) printf '%s\\n' '{{"id":"1793090004-delay","request_id":"dotfiles-309-delay","announced":true}}' ;;
              announce) printf '%s\\n' '{{"id":"1793090004-delay","outcome":"announced","announced":true}}' ;;
              receipts)
                n=$(cat {state}/n)
                echo $((n+1)) > {state}/n
                if [[ "$n" -lt 2 ]]; then
                  printf '%s\\n' '{{"schema":"fm-inbox-receipts.v1","pending":[{{"id":"1793090004-delay","request_id":"dotfiles-309-delay"}}],"handled":[],"replies":[]}}'
                else
                  printf '%s\\n' '{{"schema":"fm-inbox-receipts.v1","pending":[],"handled":[{{"id":"1793090004-delay","request_id":"dotfiles-309-delay","acknowledged":true,"reply":{{"body":"late-ack"}}}}],"replies":[{{"id":"1793090004-delay","body":"late-ack"}}]}}'
                fi
                ;;
              *) exit 99 ;;
            esac
            """
        ),
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "5",
        "--request-id",
        "dotfiles-309-delay",
        "--",
        "handoff",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["reply_received"] is True
    assert payload["phase"] == "completed"
    assert payload["acceptance"]["functional_e2e"] is True
    assert payload["acceptance"]["blocked_upstream"] is False
    assert payload["receipts"]["replies"][0]["body"] == "late-ack"


def test_note_exact_reply_correlation_end_to_end(tmp_path: Path) -> None:
    firstmate, _log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy"}}' ;;
              note) printf '%s\\n' '{"id":"1793090003-reply","request_id":"dotfiles-309-reply","announced":true}' ;;
              announce) printf '%s\\n' '{"id":"1793090003-reply","outcome":"announced","announced":true}' ;;
              receipts) printf '%s\\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"other","body":"NO"}],"handled":[{"id":"1793090003-reply","request_id":"dotfiles-309-reply","acknowledged":true,"reply":{"id":"1793090003-reply","body":"ACK-309"},"body":"SECRET"},{"id":"other2","reply":{"body":"NOPE"}}],"replies":[{"id":"1793090003-reply","body":"ACK-309"},{"id":"other3","body":"NOPE"}],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        "dotfiles-309-reply",
        "--",
        "handoff",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["reply_received"] is True
    assert payload["phase"] == "completed"
    assert payload["verdict"] == "replied"
    assert [r["body"] for r in payload["receipts"]["replies"]] == ["ACK-309"]
    assert "SECRET" not in result.stdout
    assert "NOPE" not in result.stdout
    assert payload["delivery"]["correlation"]["exact_ack_reply"] is True


def test_workstation_publishes_delivery_cli() -> None:
    nix = (ROOT / "nix/modules/workstation.nix").read_text(encoding="utf-8")
    assert (
        '".local/bin/pkc-firstmate-delivery" = executable ../../scripts/pkc_firstmate_delivery.py;'
        in nix
    )


def test_cli_classify_emits_schema(tmp_path: Path) -> None:
    result = _run(
        "python3",
        str(MODULE),
        "classify",
        "--note-id",
        "cli-1",
        "--request-id",
        "cli-req",
        "--note-json",
        json.dumps({"id": "cli-1", "announced": True}),
        "--announce-json",
        json.dumps({"id": "cli-1", "announced": True}),
        "--receipts-json",
        json.dumps(
            {
                "pending": [{"id": "cli-1", "request_id": "cli-req"}],
                "handled": [],
                "replies": [],
            }
        ),
        "--ready-json",
        json.dumps({"can_receive": True, "wake_consumer": {"state": "healthy"}}),
        "--wait-reply-seconds",
        "1",
        "--wait-reply-timed-out",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["schema"] == "pkc-firstmate-delivery.v1"
    assert payload["verdict"] == "queued_not_consumed"


def test_cli_classify_accepts_receipts_file(tmp_path: Path) -> None:
    receipts_path = tmp_path / "receipts.json"
    receipts_path.write_text(
        json.dumps(
            {
                "pending": [{"id": "cli-file", "request_id": "cli-file-req"}],
                "handled": [],
                "replies": [],
            }
        ),
        encoding="utf-8",
    )
    result = _run(
        "python3",
        str(MODULE),
        "classify",
        "--note-id",
        "cli-file",
        "--request-id",
        "cli-file-req",
        "--note-json",
        json.dumps({"id": "cli-file", "announced": True}),
        "--announce-json",
        json.dumps({"id": "cli-file", "announced": True}),
        "--receipts-file",
        str(receipts_path),
        "--ready-json",
        json.dumps({"can_receive": True, "wake_consumer": {"state": "healthy"}}),
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["phase"] == "announced"
    assert payload["receipts"]["pending"][0]["id"] == "cli-file"


def test_note_wrapper_stages_receipts_via_file_not_argv() -> None:
    script = NOTE.read_text(encoding="utf-8")
    assert "--receipts-file" in script
    assert "pkc-fm-receipts" in script
    assert "_pkc_post_native_save_hint" in script
    assert "Do NOT resubmit with a different request-id" in script
    # Unbounded snapshot must not be passed as a single execve argument.
    assert "--receipts-json \"$receipts_json\"" not in script
    assert '--receipts-json "$receipts_json"' not in script


def test_note_receipts_fetch_failure_warns_reuse_same_request_id(tmp_path: Path) -> None:
    firstmate, log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy"}}' ;;
              note) printf '%s\\n' '{"id":"1793520101-saved","request_id":"dotfiles-352-receipts-fail","announced":true,"body":"PRIVATE-NOTE"}' ;;
              announce) printf '%s\\n' '{"id":"1793520101-saved","outcome":"announced","announced":true}' ;;
              receipts) echo "SECRET-RECEIPTS-BODY" >&2; exit 7 ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--with-receipts",
        "--request-id",
        "dotfiles-352-receipts-fail",
        "--",
        "handoff",
    )
    assert result.returncode == 1
    assert "could not read native FirstMate inbox receipts" in result.stderr
    assert "may already be saved/announced" in result.stderr
    assert "reuse the same --request-id" in result.stderr
    assert "Do NOT resubmit with a different request-id" in result.stderr
    assert "PRIVATE-NOTE" not in result.stdout
    assert "PRIVATE-NOTE" not in result.stderr
    assert "SECRET-RECEIPTS-BODY" not in result.stdout
    lines = log.read_text(encoding="utf-8").splitlines()
    assert sum(1 for line in lines if line.startswith("note ")) == 1
    assert sum(1 for line in lines if line.startswith("announce ")) == 1


def test_note_malformed_note_json_exits_nonzero_without_dumping_body(
    tmp_path: Path,
) -> None:
    firstmate, log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy"}}' ;;
              note) printf '%s\\n' '{"announced":true,"body":"PRIVATE-MALFORMED-NOTE","outcome":"saved-without-id"}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--request-id",
        "dotfiles-352-malformed-note",
        "--",
        "handoff",
    )
    assert result.returncode == 1
    assert "could not parse native note id" in result.stderr
    assert "may already be saved/announced" in result.stderr
    assert "Do NOT resubmit with a different request-id" in result.stderr
    assert "PRIVATE-MALFORMED-NOTE" not in result.stdout
    assert "PRIVATE-MALFORMED-NOTE" not in result.stderr
    assert "saved-without-id" not in result.stdout
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "ready",
        "note --json --request-id dotfiles-352-malformed-note -- handoff",
    ]


def test_note_announce_failure_warns_reuse_same_request_id(tmp_path: Path) -> None:
    firstmate, log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy"}}' ;;
              note) printf '%s\\n' '{"id":"1793520102-ann","request_id":"dotfiles-352-announce-fail","announced":false,"body":"PRIVATE-ANNOUNCE-NOTE"}' ;;
              announce) printf '%s\\n' '{"error":"wake-failed","body":"PRIVATE-ANNOUNCE-ERR"}'; exit 9 ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--request-id",
        "dotfiles-352-announce-fail",
        "--",
        "handoff",
    )
    assert result.returncode == 9
    assert "native announce failed after note save" in result.stderr
    assert "id=1793520102-ann" in result.stderr
    assert "request_id=dotfiles-352-announce-fail" in result.stderr
    assert "Do NOT resubmit with a different request-id" in result.stderr
    assert "PRIVATE-ANNOUNCE-NOTE" not in result.stdout
    assert "PRIVATE-ANNOUNCE-NOTE" not in result.stderr
    assert "PRIVATE-ANNOUNCE-ERR" not in result.stdout
    assert "PRIVATE-ANNOUNCE-ERR" not in result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert sum(1 for line in lines if line.startswith("note ")) == 1
    assert sum(1 for line in lines if line.startswith("announce ")) == 1


def test_note_classify_failure_removes_private_receipts_temp(tmp_path: Path) -> None:
    firstmate, _log = _install_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\\n' '{"can_receive":true,"lock":{"state":"held","pid":1},"wake_consumer":{"state":"healthy"}}' ;;
              note) printf '%s\\n' '{"id":"1793520103-cls","request_id":"dotfiles-352-classify-fail","announced":true}' ;;
              announce) printf '%s\\n' '{"id":"1793520103-cls","outcome":"announced","announced":true}' ;;
              receipts) printf '%s\\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1793520103-cls","request_id":"dotfiles-352-classify-fail","body":"PRIVATE-CLASSIFY"}],"handled":[],"replies":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )
    broken = tmp_path / "broken-delivery.py"
    broken.write_text(
        "#!/usr/bin/env python3\nimport sys\nsys.exit(42)\n",
        encoding="utf-8",
    )
    broken.chmod(0o755)
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir()
    result = _run(
        "bash",
        str(NOTE),
        "--with-receipts",
        "--request-id",
        "dotfiles-352-classify-fail",
        "--",
        "handoff",
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home"),
            "PKC_FIRSTMATE_DELIVERY": str(broken),
            "TMPDIR": str(tmpdir),
        },
    )
    assert result.returncode == 42
    assert "delivery classification failed" in result.stderr
    assert "Do NOT resubmit with a different request-id" in result.stderr
    assert "PRIVATE-CLASSIFY" not in result.stdout
    assert "PRIVATE-CLASSIFY" not in result.stderr
    leftovers = list(tmpdir.glob("pkc-fm-receipts*"))
    assert leftovers == []


def _large_receipts_payload(
    *,
    note_id: str,
    request_id: str,
    mode: str,
) -> dict:
    """Synthetic inbox snapshot well above typical single-arg limits (>128 KiB)."""
    filler = [
        {
            "id": f"filler-{i:05d}",
            "request_id": f"other-req-{i:05d}",
            "status": "queued",
            "body": ("PRIVATE-FILLER-" + ("Z" * 48)),
        }
        for i in range(1800)
    ]
    if mode == "pending":
        target_pending = [
            {
                "id": note_id,
                "request_id": request_id,
                "status": "queued",
                "body": "TARGET-PRIVATE-BODY",
            }
        ]
        return {
            "schema": "fm-inbox-receipts.v1",
            "pending": filler + target_pending,
            "handled": [],
            "replies": [],
            "omitted": [],
        }
    if mode == "ack_only":
        return {
            "schema": "fm-inbox-receipts.v1",
            "pending": filler,
            "handled": [
                {
                    "id": note_id,
                    "request_id": request_id,
                    "acknowledged": True,
                    "reply": None,
                    "body": "TARGET-PRIVATE-BODY",
                }
            ],
            "replies": [],
            "omitted": [],
        }
    if mode == "replied":
        return {
            "schema": "fm-inbox-receipts.v1",
            "pending": filler,
            "handled": [
                {
                    "id": note_id,
                    "request_id": request_id,
                    "acknowledged": True,
                    "reply": {"id": note_id, "body": "LARGE-ACK"},
                    "body": "TARGET-PRIVATE-BODY",
                }
            ],
            "replies": [{"id": note_id, "body": "LARGE-ACK"}],
            "omitted": [],
        }
    raise AssertionError(f"unknown mode {mode}")


def _install_large_receipts_stub(
    tmp_path: Path,
    *,
    note_id: str,
    request_id: str,
    note_json: dict,
    announce_json: dict,
    receipts: dict,
    note_exit: int = 0,
) -> tuple[Path, Path, int]:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    log = tmp_path / "inbox.log"
    data = tmp_path / "inbox-data"
    data.mkdir(parents=True)
    receipts_path = data / "receipts.json"
    receipts_blob = json.dumps(receipts, separators=(",", ":"))
    receipts_path.write_text(receipts_blob, encoding="utf-8")
    size = receipts_path.stat().st_size
    assert size > 128 * 1024, size
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            printf '%s\\n' "$*" >> {log}
            case "$1" in
              ready) printf '%s\\n' '{{"can_receive":true,"lock":{{"state":"held","pid":1}},"wake_consumer":{{"state":"healthy","reason":"supervised"}}}}' ;;
              note)
                printf '%s\\n' '{json.dumps(note_json, separators=(",", ":"))}'
                exit {note_exit}
                ;;
              announce) printf '%s\\n' '{json.dumps(announce_json, separators=(",", ":"))}' ;;
              receipts) cat {receipts_path}; printf '\\n' ;;
              *) exit 99 ;;
            esac
            """
        ),
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)
    return firstmate, log, size


def test_note_large_receipts_wait_reply_avoids_e2big(tmp_path: Path) -> None:
    note_id = "1793520001-large"
    request_id = "dotfiles-352-large-reply"
    firstmate, log, size = _install_large_receipts_stub(
        tmp_path,
        note_id=note_id,
        request_id=request_id,
        note_json={"id": note_id, "request_id": request_id, "announced": True},
        announce_json={"id": note_id, "outcome": "announced", "announced": True},
        receipts=_large_receipts_payload(
            note_id=note_id, request_id=request_id, mode="replied"
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        request_id,
        "--",
        "handoff",
    )
    assert result.returncode == 0, result.stderr
    assert "Argument list too long" not in result.stderr
    assert "E2BIG" not in result.stderr
    payload = json.loads(result.stdout)
    assert payload["schema"] == "pkc-firstmate-note-result.v1"
    assert payload["reply_received"] is True
    assert payload["phase"] == "completed"
    assert payload["verdict"] == "replied"
    assert [r["body"] for r in payload["receipts"]["replies"]] == ["LARGE-ACK"]
    assert "TARGET-PRIVATE-BODY" not in result.stdout
    assert "TARGET-PRIVATE-BODY" not in result.stderr
    assert "PRIVATE-FILLER-" not in result.stdout
    assert "PRIVATE-FILLER-" not in result.stderr
    assert size > 128 * 1024
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "ready"
    assert lines[1].startswith("note --json")
    assert lines[2].startswith("announce --json")
    assert "receipts --all-pending --all-handled --all-replies" in lines
    assert sum(1 for line in lines if line.startswith("note ")) == 1
    assert sum(1 for line in lines if line.startswith("announce ")) == 1


def test_note_large_receipts_timeout_and_ack_without_reply(tmp_path: Path) -> None:
    note_id = "1793520002-timeout"
    request_id = "dotfiles-352-large-timeout"
    firstmate, _log, _size = _install_large_receipts_stub(
        tmp_path,
        note_id=note_id,
        request_id=request_id,
        note_json={"id": note_id, "request_id": request_id, "announced": True},
        announce_json={"id": note_id, "outcome": "announced", "announced": True},
        receipts=_large_receipts_payload(
            note_id=note_id, request_id=request_id, mode="ack_only"
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        request_id,
        "--",
        "handoff",
    )
    assert result.returncode == 4
    assert "Argument list too long" not in result.stderr
    payload = json.loads(result.stdout)
    assert payload["verdict"] == "ack_without_reply"
    assert payload["claims"]["acknowledged"] is True
    assert payload["claims"]["replied"] is False
    assert "TARGET-PRIVATE-BODY" not in result.stdout
    assert "Do NOT resubmit" not in result.stderr  # timeout path still classifies


def test_note_large_receipts_replay_idempotent(tmp_path: Path) -> None:
    note_id = "1793520003-replay"
    request_id = "dotfiles-352-large-replay"
    firstmate, log, _size = _install_large_receipts_stub(
        tmp_path,
        note_id=note_id,
        request_id=request_id,
        note_json={
            "id": note_id,
            "request_id": request_id,
            "outcome": "existing",
            "announced": True,
        },
        announce_json={"id": note_id, "outcome": "replay", "announced": True},
        receipts=_large_receipts_payload(
            note_id=note_id, request_id=request_id, mode="replied"
        ),
        note_exit=17,
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        request_id,
        "--",
        "handoff",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["verdict"] == "duplicate_replay_completed"
    assert payload["note"]["outcome"] == "existing"
    lines = log.read_text(encoding="utf-8").splitlines()
    assert sum(1 for line in lines if line.startswith("note ")) == 1
    assert sum(1 for line in lines if line.startswith("announce ")) == 1


def test_note_large_receipts_repair_announce_once(tmp_path: Path) -> None:
    note_id = "1793520004-repair"
    request_id = "dotfiles-352-large-repair"
    firstmate, log, _size = _install_large_receipts_stub(
        tmp_path,
        note_id=note_id,
        request_id=request_id,
        note_json={"id": note_id, "request_id": request_id, "announced": True},
        announce_json={"id": note_id, "outcome": "replay", "announced": True},
        receipts=_large_receipts_payload(
            note_id=note_id, request_id=request_id, mode="pending"
        ),
    )
    result = _run_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--repair-announce",
        "--request-id",
        request_id,
        "--",
        "handoff",
    )
    assert result.returncode == 4
    assert "Argument list too long" not in result.stderr
    payload = json.loads(result.stdout)
    assert payload["verdict"] == "queued_not_consumed"
    repair = payload["wake_repair"]
    assert repair["attempted"] is True
    assert repair["announce_ok"] is True
    assert repair["progress"] is False
    assert repair["second_plane"] is False
    lines = log.read_text(encoding="utf-8").splitlines()
    announce_lines = [line for line in lines if line.startswith("announce ")]
    assert len(announce_lines) == 2
    assert "TARGET-PRIVATE-BODY" not in result.stdout
    assert "PRIVATE-FILLER-" not in result.stderr
