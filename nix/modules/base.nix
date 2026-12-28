{
  pkgs,
  pkgsLatest,
  astralPackages,
  ...
}:

{
  home = {
    username = "jesus";
    homeDirectory = "/home/jesus";
    stateVersion = "26.05";

    packages = with pkgs; [
      actionlint
      act
      # Official stable artifact; narrow pin while both nixpkgs locks lag.
      (pkgs.callPackage ../pkgs/cloudflared.nix { })
      # Pinned native Vercel CLI, distributed by Vercel; no npm-global owner.
      (pkgs.callPackage ../pkgs/vercel-native.nix { })
      (pkgs.callPackage ../pkgs/neon-cli.nix { })
      # Official npm cf release candidate; exact pin, automatic updates on HOLD.
      (pkgs.callPackage ../pkgs/cloudflare-cli.nix { })
      age
      ast-grep
      bats
      btop
      dua
      fd
      git
      gitleaks
      jq
      pkgs."yq-go" # Mike Farah yq; pkgs.yq is the unrelated Python implementation.
      taplo
      nixfmt
      (python3.withPackages (ps: [ ps.pyyaml ]))
      # ripgrep 16 from the already-locked unstable input; stable 26.05 ships 15.1.
      pkgsLatest.ripgrep
      shellcheck
      shfmt
      sops
      # Fast-moving agent CLIs from locked unstable; one Home Manager owner each.
      pkgsLatest.codex
      pkgsLatest.opencode
      # Rapid Python tooling from narrowly locked upstream nixpkgs; no global pip/uv duplication.
      astralPackages.uv
      astralPackages.ruff
      astralPackages.ty
      yamllint
      zsh
      # Priority security scanner: official pinned release binary (nixpkgs locks lag).
      (pkgs.callPackage ../pkgs/osv-scanner.nix { })
    ];
  };

  programs = {
    home-manager.enable = true;
    # Common GitHub CLI ownership (previous review). Auth stays in the local mutable
    # hosts.yml store; this module must not copy or print credentials.
    # settings only covers non-secret config.yml; hosts.yml remains untouched.
    gh = {
      enable = true;
      settings = {
        git_protocol = "https";
        aliases = {
          co = "pr checkout";
        };
        prompt = "enabled";
      };
    };

    bash = {
      enable = true;
      historyControl = [
        "ignoreboth"
        "erasedups"
      ];
      shellOptions = [
        "histappend"
        "checkwinsize"
      ];
    };

    vim = {
      enable = true;
      settings = {
        expandtab = true;
        ignorecase = true;
        number = true;
        shiftwidth = 4;
        smartcase = true;
        tabstop = 4;
      };
      extraConfig = ''
        set encoding=utf-8
        set hidden
        set incsearch
        set scrolloff=3
      '';
    };
  };
}
