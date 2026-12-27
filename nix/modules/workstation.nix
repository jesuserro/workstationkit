{ lib, pkgs, ... }:

let
  executable = source: {
    inherit source;
    executable = true;
  };
  codexTemplate = ../../config/home/codex-config.toml;
  codexSync = ../../scripts/codex-config-sync.py;
  # These scripts resolve their real path and load a sibling CLI / relative
  # helper. Keep that layout together in the immutable store.
  promptLaunchers = pkgs.runCommand "ai-prompt-launchers" { } ''
    mkdir -p "$out/local/bin" "$out/scripts/lib"
    cp ${../../local/bin/ai-prompt} "$out/local/bin/ai-prompt"
    cp ${../../local/bin/prompt-detect-errors} "$out/local/bin/prompt-detect-errors"
    cp ${../../local/bin/prompt-plan-safe-change} "$out/local/bin/prompt-plan-safe-change"
    cp ${../../local/bin/prompt-understand-context} "$out/local/bin/prompt-understand-context"
    cp ${../../scripts/lib/prompt-vault-common.sh} "$out/scripts/lib/prompt-vault-common.sh"
    chmod +x "$out/local/bin/"*
  '';
  # Thin DevXKit delegators (v1.1.0 baseline): agent-status/agent-tail exec the
  # pinned DevXKit CLI with argv untouched and fail closed (exit 3) when it is
  # missing or older than the minimum stable release 1.1.0. The shared gate stays
  # beside the wrappers in the immutable store.
  agentObservability = pkgs.runCommand "agent-observability" { } ''
    mkdir -p "$out/bin" "$out/lib"
    cp ${../../scripts/lib/devxkit_delegator.sh} "$out/lib/devxkit_delegator.sh"
    for cmd in status tail; do
      printf '#!${pkgs.runtimeShell}\nset -euo pipefail\n. %s\ndevxkit_delegator_run agent-%s 3 agent %s "$@"\n' \
        "$out/lib/devxkit_delegator.sh" "$cmd" "$cmd" > "$out/bin/agent-$cmd"
      chmod +x "$out/bin/agent-$cmd"
    done
  '';
in
{
  # Official Cursor CLI file store: persistent across WSL shells and HM
  # generations, owned only by the CLI. Vercel uses its native XDG data store.
  # No credential store is linked, initialized or migrated by Home Manager.
  home.sessionVariables.AGENT_CLI_CREDENTIAL_STORE = "file";

  home.file = {
    ".cursor/mcp.json" = {
      source = ../../config/home/cursor-mcp.json;
      force = true;
    };
    # Codex mutates this file with [hooks.state] approvals. Keep the authored
    # template declarative, while activation owns only initialization and an
    # explicit, approval-preserving update (CODEX_CONFIG_UPDATE=1).
    ".codex/config.declarative.toml" = {
      source = codexTemplate;
      force = true;
    };
    ".config/opencode/opencode.json" = {
      source = ../../config/home/opencode.json;
      force = true;
    };
    ".config/ai/prompts" = {
      source = ../../ai/assets/prompts;
      recursive = true;
    };
    ".config/ai/rules" = {
      source = ../../ai/assets/rules;
      recursive = true;
    };

    ".gitconfig" = {
      source = ../../config/home/gitconfig;
      force = true;
    };
    ".gitignore" = {
      source = ../../config/home/gitignore;
      force = true;
    };
    ".gitmessage" = {
      source = ../../config/home/gitmessage;
      force = true;
    };

    ".local/bin/agent-status" = executable "${agentObservability}/bin/agent-status";
    ".local/bin/agent-tail" = executable "${agentObservability}/bin/agent-tail";
    ".local/bin/ai-prompt" = executable "${promptLaunchers}/local/bin/ai-prompt";
    ".local/bin/codex-mcp-github" = executable ../../local/bin/codex-mcp-github;
    ".local/bin/git-ai-wrapper" = executable ../../local/bin/git-ai-wrapper;
    ".local/bin/git-set-ai-author" = executable ../../scripts/git-set-ai-author.sh;
    ".local/bin/github-identity-check" = executable ../../bin/github-identity-check;
    ".local/bin/mcp-filesystem-launcher" = executable ../../bin/mcp-filesystem-launcher;
    ".local/bin/mcp-git-launcher" = executable ../../bin/mcp-git-launcher;
    ".local/bin/mcp-gitnexus-launcher" = executable ../../bin/mcp-gitnexus-launcher;
    ".local/bin/mcp-grafana-launcher" = executable ../../bin/mcp-grafana-launcher;
    ".local/bin/mcp-minio-launcher" = executable ../../bin/mcp-minio-launcher;
    ".local/bin/mcp-postgres-launcher" = executable ../../bin/mcp-postgres-launcher;
    ".local/bin/mcp-python-launcher" = executable ../../bin/mcp-python-launcher;
    ".local/bin/playwright-docker" = executable ../../bin/playwright-docker;
    ".local/bin/wsk-cursor-agent" = executable ../../bin/wsk-cursor-agent;
    ".local/bin/docker-wsl-doctor" = executable ../../scripts/docker_wsl_doctor.py;
    ".local/bin/pkc-cursor-worktree" = executable ../../scripts/pkc-cursor-worktree.sh;
    ".local/bin/pkc-firstmate-visible" = executable ../../scripts/pkc-firstmate-visible.sh;
    ".local/bin/pkc-firstmate-note" = executable ../../scripts/pkc-firstmate-note.sh;
    # Install Python entrypoints directly (not thin bash launchers): HM does
    # not place sibling scripts beside ~/.local/bin entries.
    ".local/bin/pkc-firstmate-health" = executable ../../scripts/pkc_firstmate_health.py;
    ".local/bin/pkc-firstmate-delivery" = executable ../../scripts/pkc_firstmate_delivery.py;
    ".local/bin/pkc-firstmate-bootstrap" = executable ../../scripts/pkc_firstmate_bootstrap.py;
    ".local/bin/pkc-opencode-go-smoke" = executable ../../scripts/opencode_go_smoke.py;
    ".local/bin/prompt-detect-errors" = executable "${promptLaunchers}/local/bin/prompt-detect-errors";
    ".local/bin/prompt-plan-safe-change" =
      executable "${promptLaunchers}/local/bin/prompt-plan-safe-change";
    ".local/bin/prompt-understand-context" =
      executable "${promptLaunchers}/local/bin/prompt-understand-context";
  };

  home.activation.codexConfig = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    ${pkgs.python3}/bin/python3 ${codexSync} \
      --template ${codexTemplate} \
      --target "$HOME/.codex/config.toml" \
      ''${CODEX_CONFIG_UPDATE:+--update}
  '';
}
