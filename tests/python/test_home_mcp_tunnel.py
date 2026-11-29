"""HOME Desktop Commander WSL tunnel contracts, evaluated without starting it."""

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config" / "home-mcp-tunnel"
PINS = json.loads((CONFIG / "pins.json").read_text())
INSTALL = ROOT / "scripts" / "install-home-mcp-tunnel.sh"
SMOKE = ROOT / "scripts" / "smoke-home-mcp-tunnel.py"
RELEASES = "/home/jesus/.local/share/home-mcp-tunnel/releases"
DC_VERSION = PINS["desktopCommander"]["version"]
TC_VERSION = PINS["tunnelClient"]["version"]
ENTRYPOINT = (
    f"{RELEASES}/desktop-commander-{DC_VERSION}"
    "/node_modules/@wonderwhy-er/desktop-commander/dist/index.js"
)
TUNNEL_CLIENT = f"{RELEASES}/tunnel-client-{TC_VERSION}/tunnel-client"
RUNTIME_ENV = "/home/jesus/.config/home-mcp-tunnel/runtime.env"


@pytest.fixture(scope="module")
def evaluated():
    expression = r"""
      let
        f = builtins.getFlake (toString ./.);
        home = f.homeConfigurations."jesus@home-wsl".config;
        office = f.homeConfigurations."jesus@office-wsl".config;
      in {
        defaults = builtins.mapAttrs (_: h:
          h.config.systemd.user.services ? home-mcp-tunnel
        ) f.homeConfigurations;
        unit = home.systemd.user.services.home-mcp-tunnel;
        runtimeActivation = home.home.activation.installHomeMcpTunnelRuntimes;
        hostActivation = home.home.activation.validateHomeMcpTunnelHost;
        runtimeBuilder = home.home.extraBuilderCommands;
        officeRuntimeBuilder = office.home.extraBuilderCommands;
        officeHasTunnel = office.systemd.user.services ? home-mcp-tunnel;
        homeHasRemote = home.systemd.user.services ? desktop-commander-remote;
        officeHasRemote = office.systemd.user.services ? desktop-commander-remote;
        files = builtins.attrNames home.home.file;
      }
    """
    result = subprocess.run(
        ["nix", "eval", "--impure", "--json", "--expr", expression],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "WORKSTATIONKIT_HOME_MCP_HOST": "synthetic-home"},
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _exec_start(evaluated) -> list[str]:
    exec_start = evaluated["unit"]["Service"]["ExecStart"]
    assert len(exec_start) == 1
    # systemd unquotes a whole-word "..." item like a POSIX shell does here.
    return shlex.split(exec_start[0])


def _mcp_command(evaluated) -> list[str]:
    commands = [
        arg.removeprefix("--mcp.command=")
        for arg in _exec_start(evaluated)
        if arg.startswith("--mcp.command=")
    ]
    assert len(commands) == 1
    return commands[0].split()


def test_service_exists_only_on_home_wsl(evaluated):
    assert evaluated["defaults"] == {
        "jesus@home-wsl": True,
        "jesus@office-wsl": False,
    }


def test_unit_keeps_private_host_and_path_conditions(evaluated):
    unit = evaluated["unit"]["Unit"]
    assert unit["ConditionHost"] == "synthetic-home"
    assert unit["ConditionPathExists"] == [RUNTIME_ENV, TUNNEL_CLIENT, ENTRYPOINT]
    assert evaluated["unit"]["Service"]["EnvironmentFile"] == RUNTIME_ENV

    # Stage runtimes after the write boundary but before generation linking
    # and systemd reload; use Home Manager's dry-run-aware command helper.
    activation = evaluated["runtimeActivation"]
    assert "writeBoundary" in activation["after"]
    assert "linkGeneration" in activation["before"]
    command = shlex.split(activation["data"])
    assert command[0] == "run"
    (preparer,) = command[1:]
    assert preparer.startswith("/nix/store/")
    assert (
        f'ln -s {preparer} "$out/prepare-home-mcp-tunnel-runtimes"'
        in (evaluated["runtimeBuilder"])
    )
    assert "prepare-home-mcp-tunnel-runtimes" not in evaluated["officeRuntimeBuilder"]

    for directive in ("After", "Wants", "Requires"):
        assert not {"network.target", "network-online.target"}.intersection(
            unit.get(directive, [])
        )


def test_activation_reconciles_provisioned_host_before_write_boundary(evaluated):
    activation = evaluated["hostActivation"]
    assert "writeBoundary" in activation["before"]
    data = activation["data"]
    assert RUNTIME_ENV in data
    assert "/proc/sys/kernel/hostname" in data
    assert "home-host" in data
    assert "synthetic-home" in data
    assert "private host selector is missing" in data
    assert "does not match this host" in data
    assert "ConditionPathExists" not in data


def test_private_runtime_env_is_never_managed_or_inlined(evaluated):
    assert ".config/home-mcp-tunnel/runtime.env" not in evaluated["files"]
    assert not any(
        "home-mcp-tunnel" in path
        for path in evaluated["files"]
        if not path.endswith("home-mcp-tunnel.service")
    )
    rendered = json.dumps(evaluated["unit"])
    assert "CONTROL_PLANE_API_KEY=" not in rendered
    assert "CONTROL_PLANE_TUNNEL_ID=" not in rendered
    assert "sk-" not in rendered
    assert "--control-plane.api-key" not in rendered
    assert "http-raw" not in rendered
    assert "LOG_HTTP_RAW_UNSAFE" not in rendered


def test_tunnel_client_supervises_pinned_dc_over_stdio(evaluated):
    argv = _exec_start(evaluated)
    assert argv[:2] == [TUNNEL_CLIENT, "run"]
    assert "--mcp.oauth-discovery=disabled" in argv
    assert f"--health.listen-addr={PINS['healthListenAddr']}" in argv
    assert PINS["healthListenAddr"] == "127.0.0.1:49187"
    assert not any(arg.startswith("--allow-remote-ui") for arg in argv)
    command = _mcp_command(evaluated)
    assert re.fullmatch(r"/nix/store/[^/]+-coreutils-[^/]+/bin/env", command[0])
    assert re.fullmatch(r"/nix/store/[^/]+-nodejs-[^/]+/bin/node", command[-2])
    assert command[-1] == ENTRYPOINT


def test_dc_child_never_inherits_tunnel_credentials(evaluated):
    command = _mcp_command(evaluated)
    unset = {command[i + 1] for i, arg in enumerate(command) if arg == "-u"}
    assert unset == {"CONTROL_PLANE_API_KEY", "CONTROL_PLANE_TUNNEL_ID"}
    spec = importlib.util.spec_from_file_location("smoke", SMOKE)
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    assert set(smoke.SCRUBBED) == unset
    assert smoke.mcp_command("/n/node", Path("/e.js")).split()[1:] == [
        "-u",
        "CONTROL_PLANE_API_KEY",
        "-u",
        "CONTROL_PLANE_TUNNEL_ID",
        "/n/node",
        "/e.js",
    ]


def test_service_lifecycle_matches_single_stdio_owner(evaluated):
    service = evaluated["unit"]["Service"]
    assert service["Type"] == "simple"
    assert service["Restart"] == "on-failure"
    assert service["KillMode"] == "control-group"
    assert service["UMask"] == "0022"
    assert service["WorkingDirectory"] == "/home/jesus"
    env = service["Environment"]
    path = next(e for e in env if e.startswith("PATH="))
    assert "/mnt/c/Windows/System32/WindowsPowerShell" in path
    assert evaluated["unit"]["Install"]["WantedBy"] == ["default.target"]


def test_dc_remote_is_retired_and_tunnel_is_home_only(evaluated):
    assert evaluated["homeHasRemote"] is False
    assert evaluated["officeHasRemote"] is False
    assert evaluated["officeHasTunnel"] is False
    assert "desktop-commander-remote" not in json.dumps(evaluated["unit"])
    assert "Conflicts" not in evaluated["unit"]["Unit"]


def test_pins_lock_and_package_agree():
    package = json.loads((CONFIG / "package.json").read_text())
    lock = json.loads((CONFIG / "package-lock.json").read_text())
    name = PINS["desktopCommander"]["package"]
    assert name == "@wonderwhy-er/desktop-commander"
    assert package["dependencies"] == {name: DC_VERSION}
    assert lock["packages"][""]["dependencies"] == {name: DC_VERSION}
    entry = lock["packages"][f"node_modules/{name}"]
    assert entry["version"] == DC_VERSION
    assert entry["integrity"] == PINS["desktopCommander"]["integrity"]

    tunnel = PINS["tunnelClient"]
    assert tunnel["repository"] == "openai/tunnel-client"
    assert tunnel["version"] == TC_VERSION
    assert tunnel["asset"] == f"tunnel-client-v{TC_VERSION}-linux-amd64.zip"
    assert re.fullmatch(r"[0-9a-f]{64}", tunnel["sha256"])
    assert re.fullmatch(r"[0-9a-f]{40}", tunnel["gitSha"])


def test_lock_resolves_only_from_npm_registry_with_integrity():
    lock = json.loads((CONFIG / "package-lock.json").read_text())
    assert lock["lockfileVersion"] == 3
    for key, entry in lock["packages"].items():
        if not key:
            continue
        assert entry["resolved"].startswith("https://registry.npmjs.org/"), key
        assert entry["integrity"].startswith("sha512-"), key


def test_install_script_verifies_before_atomic_promotion():
    script = INSTALL.read_text()
    assert not re.search(r"\|\s*(ba|z)?sh\b", script)
    assert "--proto '=https'" in script
    assert "SHA256SUMS.txt" in script
    assert "sha256sum --check --quiet --strict" in script
    assert 'npm ci --prefix "$stage" --ignore-scripts' in script
    assert "pkg.version !== version" in script
    assert "dist/index.js" in script
    assert script.index('verify_dc "$stage"') < script.index(
        'promote "$stage" "$dc_target"'
    )
    assert 'mv -- "$1" "$2"' in script
    assert "pins.json" in script
    for forbidden in ("CONTROL_PLANE", "runtime.env", "systemctl", "gh auth"):
        assert forbidden not in script
    # Neither pinned version is duplicated outside pins.json.
    assert DC_VERSION not in script and TC_VERSION not in script


def test_install_script_passes_shellcheck():
    if shutil.which("shellcheck") is None:
        pytest.skip("shellcheck unavailable")
    subprocess.run(["shellcheck", str(INSTALL)], check=True)


def test_operator_doc_covers_activation_and_rollback():
    doc = (ROOT / "docs" / "runbooks" / "home-mcp-tunnel.md").read_text()
    for required in (
        "HOME Desktop Commander WSL",
        "Tunnels **Read** + **Use**",
        "chmod 600",
        "read -rs",
        "Add custom MCP server",
        "<home-host>",
        "services.home-mcp-tunnel.hostName",
        "never an office host",
        "Rollback",
        "Home Manager generation",
        "not initialized",
        "127.0.0.1:49187/readyz",
    ):
        assert required in doc, required


def test_pinned_versions_live_only_in_pins_json():
    """Reviewed bump PRs touch only the pins; nothing else may hardcode them."""
    for path in (
        ROOT / "docs" / "runbooks" / "home-mcp-tunnel.md",
        SMOKE,
        INSTALL,
        ROOT / "nix" / "modules" / "home-mcp-tunnel.nix",
        Path(__file__),
    ):
        text = path.read_text()
        for version in (DC_VERSION, TC_VERSION):
            assert version not in text, (path.name, version)
