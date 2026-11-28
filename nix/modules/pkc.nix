{
  config,
  lib,
  pkcPackages,
  ...
}:

# PKC Wave 3 (previous review): reproducible Pi + Herdr + Treehouse + FirstMate prereqs.
# FirstMate remains an external pinned checkout (see config/firstmate-pin).
# lavish-axi is intentionally deferred (presentation-only).
{
  imports = [
    ./memex.nix
  ];

  # Memex CLI + conservative ~/.memex/config.toml (previous review). Daemon stays off.
  programs.memex.enable = true;

  home = {
    packages = [
      # Pi from narrowly pinned nixpkgs-pi (1.0.0), not primary nixos-26.05.
      pkcPackages.pi
      pkcPackages.herdr
      pkcPackages.treehouse
      # Native official Claude Code; login data remains mutable and private.
      pkcPackages.claude
      # FirstMate COMMON_TOOLS prerequisites (detect-only must clear MISSING).
      pkcPackages.nodejs
      pkcPackages.no-mistakes
      pkcPackages.gh-axi
      pkcPackages.chrome-devtools-axi
      pkcPackages.tasks-axi
      pkcPackages.quota-axi
      # No Mistakes native cursor ACP bridge (not FirstMate COMMON_TOOLS).
      pkcPackages.acpx
    ];

    sessionVariables = {
      # Mutable FirstMate operational home (state/data/config/projects).
      # Kept separate from the pinned code checkout under XDG_DATA_HOME.
      FM_HOME = "${config.xdg.stateHome}/firstmate";
      FIRSTMATE_SRC = "${config.xdg.dataHome}/firstmate-src";
      # Preferred runtime backend; upstream remains substitutable.
      FM_BACKEND = "herdr";
      # Nix owns the executable; disable built-in updates and paid overage UI.
      DISABLE_UPDATES = "1";
      DISABLE_EXTRA_USAGE_COMMAND = "1";
    };

    # One authored personal-policy AGENTS.md (config/pkc/AGENTS.md), materialized
    # only where harnesses actually load global context. Do not fork FirstMate's
    # own AGENTS.md. Applies after human HM activation; bootstrap may also
    # symlink the same source for pre-activation smoke.
    file = {
      ".pi/agent/AGENTS.md".source = ../../config/pkc/AGENTS.md;
      ".codex/AGENTS.md".source = ../../config/pkc/AGENTS.md;
    };
  };
}
