"""Local encrypted-input contract (v1.0.81); synthetic fixtures only, never decrypts."""
import base64
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "scripts/secrets-check.sh"
MODULE = ROOT / "nix/modules/secrets.nix"
FIXTURE = ROOT / "tests/fixtures/secrets/synthetic-input.yaml"
SENTINEL = "SENTINEL-PLAINTEXT-VALUE-81"


def declared() -> list[str]:
    block = MODULE.read_text(encoding="utf-8").split("secretNames = [", 1)[1].split("];", 1)[0]
    return re.findall(r'"([^"]+)"', block)


ENV = {**os.environ, "SECRETS_CHECK_PYTHON": sys.executable}
VALIDATOR = ROOT / "scripts/secrets_input_check.py"


def run(*args: str, cwd: Path = ROOT):
    return subprocess.run(["bash", str(CHECK), *args], cwd=cwd, capture_output=True, text=True, env=ENV)


def validate(path: Path, tmp_path: Path, *extra: str):
    """Run the Python validator directly with an Age placeholder."""
    result = subprocess.run(
        [sys.executable, "-s", str(VALIDATOR), "--input", str(path), "--age-key", str(key(tmp_path)), *extra],
        capture_output=True, text=True,
    )
    assert "Traceback" not in result.stderr, result.stderr  # a crash must never pass as a rejection
    return result


def mutated(tmp_path: Path, old: str, new: str, name: str = "m.yaml") -> Path:
    text = FIXTURE.read_text()
    assert old in text, old
    out = tmp_path / name
    out.write_text(text.replace(old, new, 1))
    return out


def enc_line(leaf: str) -> str:
    return next(l for l in FIXTURE.read_text().splitlines() if l.strip().startswith(f"{leaf}:"))


def key(tmp_path: Path) -> Path:
    path = tmp_path / "keys.txt"
    path.write_text("# synthetic identity placeholder\n", encoding="utf-8")
    return path


def test_synthetic_fixture_covers_exactly_the_declared_secrets(tmp_path):
    names = declared()
    assert len(names) == 7
    result = run("--input", str(FIXTURE), "--age-key", str(key(tmp_path)))
    assert result.returncode == 0, result.stderr
    assert "values were not decrypted or printed" in result.stdout
    assert "Not cryptographic validation" in result.stdout
    for name in names:
        top, leaf = name.split("/")
        assert re.search(rf"(?m)^{top}:\n(?:    .*\n)*?    {leaf}: ENC\[", FIXTURE.read_text())


def test_fixture_is_synthetic_and_not_decryptable():
    text = FIXTURE.read_text()
    assert "SYNTHETIC FIXTURE" in text
    assert "age1synthetic" in text
    assert not re.search(r"age1[0-9a-z]{58}\b", text)  # no real-length recipient
    assert "AGE-SECRET-KEY" not in text


def test_missing_input_fails_closed(tmp_path):
    result = run("--input", str(tmp_path / "absent.yaml"))
    assert result.returncode == 1
    assert "missing" in result.stderr


def test_missing_age_identity_fails_closed(tmp_path):
    result = run("--input", str(FIXTURE), "--age-key", str(tmp_path / "no-keys.txt"))
    assert result.returncode == 1
    assert "Age identity" in result.stderr


def test_plaintext_leaf_is_rejected_without_echoing_the_value(tmp_path):
    bad = tmp_path / "plain.yaml"
    bad.write_text(FIXTURE.read_text().replace(
        next(l for l in FIXTURE.read_text().splitlines() if "goodreads_api_key" in l),
        f"    goodreads_api_key: {SENTINEL}",
    ))
    result = run("--input", str(bad), "--age-key", str(key(tmp_path)))
    assert result.returncode == 1
    assert "malformed ENC" in result.stderr
    assert SENTINEL not in result.stdout + result.stderr


def test_unencrypted_yaml_without_sops_metadata_is_rejected(tmp_path):
    bad = tmp_path / "plain.yaml"
    bad.write_text("mcp:\n    postgres_dsn: ENC[AES256_GCM,data:AAAA,iv:AAAA,tag:AAAA,type:str]\n")
    result = run("--input", str(bad))
    assert result.returncode == 1
    assert "SOPS metadata" in result.stderr


def test_declared_secret_missing_from_input_is_rejected(tmp_path):
    lines = [l for l in FIXTURE.read_text().splitlines() if "grafana_password" not in l]
    partial = tmp_path / "partial.yaml"
    partial.write_text("\n".join(lines) + "\n")
    result = run("--input", str(partial), "--age-key", str(key(tmp_path)))
    assert result.returncode == 1
    assert "mcp/grafana_password" in result.stderr


def test_explicit_empty_leaf_is_allowed(tmp_path):
    text = FIXTURE.read_text()
    line = next(l for l in text.splitlines() if "minio_access_key" in l)
    emptied = tmp_path / "empty.yaml"
    emptied.write_text(text.replace(line, '    minio_access_key: ""'))
    assert run("--input", str(emptied), "--age-key", str(key(tmp_path))).returncode == 0


def candidate_tree(tmp_path: Path) -> Path:
    root = tmp_path / "candidate"
    (root / "nix/modules").mkdir(parents=True)
    shutil.copy(MODULE, root / "nix/modules/secrets.nix")
    return root


def test_candidate_mode_accepts_a_tree_without_payload(tmp_path):
    root = candidate_tree(tmp_path)
    shutil.copy(ROOT / ".sops.yaml.example", root / ".sops.yaml")
    result = run("--candidate", "--root", str(root))
    assert result.returncode == 0, result.stderr


def test_candidate_mode_rejects_encrypted_payload_and_real_recipient(tmp_path):
    root = candidate_tree(tmp_path)
    (root / "secrets.sops.yaml").write_text(FIXTURE.read_text())
    assert run("--candidate", "--root", str(root)).returncode == 1
    (root / "secrets.sops.yaml").unlink()
    (root / ".sops.yaml").write_text("creation_rules:\n  - age: age1" + "q" * 58 + "\n")
    result = run("--candidate", "--root", str(root))
    assert result.returncode == 1
    assert "Age recipient" in result.stderr


def test_module_is_opt_in_fail_closed_and_keeps_runtime_paths():
    text = MODULE.read_text(encoding="utf-8")
    assert "mkEnableOption" in text  # opt-in, no silent default
    assert "validateSopsFiles = inStore" in text  # runtime path is never read at evaluation
    assert 'entryBefore [ "writeBoundary" ]' in text  # refuses before any write
    assert "exit 1" in text
    assert "defaultSymlinkPath" not in text  # runtime paths stay the sops-nix default
    assert 'age.keyFile = "${config.xdg.configHome}/sops/age/keys.txt"' in text
    # A Nix path literal for the operator file would copy ciphertext to the store.
    assert not re.search(r"(?m)^\s*sopsFile\s*=\s*\./", text)


def test_real_profiles_opt_in_explicitly():
    for host in ("home-wsl", "office-wsl"):
        text = (ROOT / f"nix/hosts/{host}.nix").read_text(encoding="utf-8")
        assert "workstation.secrets.enable = true;" in text, host
        assert "../modules/secrets.nix" in text, host


def test_repository_contract_passes_without_decrypting():
    result = run("--ci")
    assert result.returncode == 0, result.stderr
    assert "OK sops-nix declarations are present." in result.stdout


# --- Strict structural validation (Director reproduction: malformed ENC / extra quoted keys) ---

MALFORMED_ENC = {
    "no-closing-bracket": lambda v: v[:-1],
    "trailing-plaintext": lambda v: v + "tail",
    "leading-plaintext": lambda v: "x" + v,
    "bad-base64-data": lambda v: re.sub(r"data:[^,]+", "data:!!!!", v),
    "empty-data": lambda v: re.sub(r"data:[^,]+", "data:", v),
    "short-iv": lambda v: re.sub(r"iv:[^,]+", "iv:" + base64.b64encode(b"x" * 8).decode(), v),
    "short-tag": lambda v: re.sub(r"tag:[^,]+", "tag:" + base64.b64encode(b"x" * 4).decode(), v),
    "unknown-type": lambda v: v.replace("type:str", "type:evil"),
    "wrong-cipher": lambda v: v.replace("AES256_GCM", "NONE"),
    "marker-only": lambda v: "ENC[AES256_GCM,",
}


def test_every_malformed_ciphertext_marker_is_rejected_without_leaking(tmp_path):
    line = enc_line("postgres_dsn")
    value = line.split(": ", 1)[1]
    for label, mutate in MALFORMED_ENC.items():
        bad = mutated(tmp_path, line, f"    postgres_dsn: {mutate(value)}", f"{label}.yaml")
        result = validate(bad, tmp_path)
        assert result.returncode == 1, label
        assert "mcp/postgres_dsn" in result.stderr, label
        assert value not in result.stdout + result.stderr, label


def test_extra_quoted_plaintext_keys_are_rejected(tmp_path):
    for old, new in (
        ("mcp:\n", f'mcp:\n    "{SENTINEL}": "{SENTINEL}"\n'),  # undeclared leaf in a known group
        ("mcp:\n", f"mcp:\n    extra: '{SENTINEL}'\n"),
        ("integrations:\n", f"integrations:\n    nested:\n        deep: {SENTINEL}\n"),
    ):
        result = validate(mutated(tmp_path, old, new), tmp_path)
        assert result.returncode == 1, new
        assert SENTINEL not in result.stdout + result.stderr  # neither value nor key echoed
    top = tmp_path / "top.yaml"
    top.write_text(FIXTURE.read_text().replace("sops:\n", f'"{SENTINEL}": "{SENTINEL}"\nsops:\n', 1))
    result = validate(top, tmp_path)
    assert result.returncode == 1 and SENTINEL not in result.stdout + result.stderr


def test_declared_leaf_must_be_a_string_ciphertext_not_a_structure_or_scalar(tmp_path):
    line = enc_line("grafana_username")
    for replacement in ("    grafana_username: 12345", "    grafana_username: [a, b]", "    grafana_username: {a: b}",
                        "    grafana_username: true", "    grafana_username: null", "    grafana_username: plain"):
        result = validate(mutated(tmp_path, line, replacement), tmp_path)
        assert result.returncode == 1, replacement


def test_duplicate_keys_anchors_aliases_and_multi_documents_are_rejected(tmp_path):
    line = enc_line("goodreads_api_key")
    dup = mutated(tmp_path, line, line + "\n" + line, "dup.yaml")
    assert "duplicate" in validate(dup, tmp_path).stderr
    anchored = mutated(tmp_path, line, line.replace(": ", ": &a ", 1), "anchor.yaml")
    assert validate(anchored, tmp_path).returncode == 1
    aliased = mutated(tmp_path, enc_line("minio_access_key"), "    minio_access_key: *a", "alias.yaml")
    assert validate(aliased, tmp_path).returncode == 1
    dup_sops = tmp_path / "dupsops.yaml"
    dup_sops.write_text(FIXTURE.read_text() + "\n".join(["---", "x: y"]) + "\n")
    assert "exactly one" in validate(dup_sops, tmp_path).stderr
    top_dup = tmp_path / "topdup.yaml"
    top_dup.write_text(FIXTURE.read_text().replace("mcp:\n", "integrations:\n    a: b\nmcp:\n", 1))
    assert "duplicate" in validate(top_dup, tmp_path).stderr


def test_root_and_metadata_schema_are_enforced(tmp_path):
    listed = tmp_path / "list.yaml"
    listed.write_text("- a\n- b\n")
    assert validate(listed, tmp_path).returncode == 1
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("mcp: [unclosed\n")
    assert "not valid YAML" in validate(bad_yaml, tmp_path).stderr
    for old, new in (
        ("    mac: ", "    macx: "),
        ("        - recipient: age1", "        - recipient: xx1"),
        ("            -----BEGIN AGE ENCRYPTED FILE-----\n", ""),
        ("    version: 3.9.0", "    version: 3.9.0\n    surprise: 1"),
    ):
        assert validate(mutated(tmp_path, old, new), tmp_path).returncode == 1, old
    no_age = mutated(tmp_path, "    age:\n", "    age: []\n    zz:\n")
    assert validate(no_age, tmp_path).returncode == 1


def test_explicit_empties_are_tolerated_for_declared_and_legacy_undeclared_leaves(tmp_path):
    ok = mutated(tmp_path, enc_line("minio_secret_key"), '    minio_secret_key: ""\n    minio_endpoint: ""')
    assert validate(ok, tmp_path).returncode == 0
    quoted_empty = mutated(tmp_path, enc_line("minio_access_key"), "    minio_access_key: ''", "q.yaml")
    assert validate(quoted_empty, tmp_path).returncode == 0


def test_validator_prefers_declared_names_and_checks_an_unlisted_group_as_unexpected(tmp_path):
    other = mutated(tmp_path, "integrations:\n", "integrations:\n", "same.yaml")
    assert validate(other, tmp_path).returncode == 0
    assert validate(other, tmp_path, "--require", "nogroup/leaf").returncode == 1


def test_activation_uses_exact_pinned_interpreter_not_ambient_path():
    text = MODULE.read_text(encoding="utf-8")
    assert "pkgs.python3.withPackages (ps: [ ps.pyyaml ])" in text
    assert "${python}/bin/python3 -I ${checker}" in text
    assert "scripts/secrets_input_check.py" in text
    assert "bash ${checker}" not in text
    assert "grep" not in text.split("home.activation", 1)[1]


def test_validator_script_states_it_is_not_cryptographic():
    doc = VALIDATOR.read_text(encoding="utf-8").split('"""', 2)[1]
    assert "does NOT authenticate or decrypt" in doc
    assert "yaml.safe_load" not in VALIDATOR.read_text(encoding="utf-8")  # strict loader only
