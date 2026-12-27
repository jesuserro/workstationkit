{
  description = "WorkstationKit — declarative Nix/Home Manager workstation";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    # Fast-moving development CLIs only. Core HM/system libraries remain stable.
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixos-unstable";

    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    sops-nix = {
      url = "github:Mic92/sops-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    # Narrow Pi pin: nixos-26.05 still ships pi-coding-agent 0.75.4, which is
    # too stale for the pinned FirstMate revision (Pi APIs 0.84.x–1.0.x).
    # Moving ref; flake.lock owns the exact revision that packages 1.0.0.
    # Do not bump merely for FirstMate's 1.0.1 compatibility coverage.
    nixpkgs-pi.url = "github:NixOS/nixpkgs/master";

    # Official Herdr packaging from prebuilt GitHub Release binaries
    # (herdrdev/herdr-nix). Avoids the upstream source flake's Rust/Zig rebuild.
    # flake.lock pins the reviewed stable herdr-nix binary package revision;
    # PIN-FROZEN: routine updater jobs do not advance this compatibility input.
    herdr-nix.url = "github:herdrdev/herdr-nix";

    # Upstream Treehouse flake; follow our 26.05 nixpkgs (Go ≥ 1.25 available).
    # Pin the release tag and advance via reviewed lock/tag bumps.
    treehouse = {
      url = "github:kunchenguid/treehouse/v3.1.8";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      nixpkgs,
      nixpkgs-unstable,
      nixpkgs-pi,
      home-manager,
      sops-nix,
      herdr-nix,
      treehouse,
      ...
    }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      pkgsLatest = nixpkgs-unstable.legacyPackages.${system};
      # One reproducible Nix owner; official static upstream binaries avoid cold Rust builds.
      astralPackages = pkgs.callPackage ./nix/pkgs/astral-binaries.nix { };
      pkgsPi = nixpkgs-pi.legacyPackages.${system};
      # Only allow the official Claude Code CLI (unfree), not unrelated packages.
      pkgsClaude = import nixpkgs-unstable {
        inherit system;
        config.allowUnfreePredicate = pkg: nixpkgs.lib.getName pkg == "claude-code";
      };
      # Semantic Pi guard: flake.lock may advance nixpkgs-pi only while this
      # approved package version stays 1.0.0. A Pi version bump is an intentional
      # code change + review (see docs/PKC_TOOLCHAIN.md).
      pkcPackages =
        assert pkgsPi.pi-coding-agent.version == "1.0.0";
        {
          pi = pkgsPi.pi-coding-agent;
          herdr = herdr-nix.packages.${system}.default;
          treehouse = treehouse.packages.${system}.default;
          # Subscription-safe entrypoint: still execs the unmodified official CLI.
          # Fail closed if inherited API / cloud-provider auth could incur charges.
          claude = pkgs.writeShellScriptBin "claude" ''
            for name in \
              ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL \
              ANTHROPIC_FOUNDRY_API_KEY CLAUDE_CODE_OAUTH_TOKEN \
              CLAUDE_CODE_OAUTH_REFRESH_TOKEN CLAUDE_CODE_USE_BEDROCK \
              CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY; do
              if [ -n "$(${pkgs.coreutils}/bin/printenv "$name" 2>/dev/null || true)" ]; then
                echo "claude: $name is set; refusing possible non-Pro billing" >&2
                exit 64
              fi
            done
            export DISABLE_UPDATES=1 DISABLE_EXTRA_USAGE_COMMAND=1
            exec ${pkgsClaude.claude-code}/bin/claude "$@"
          '';
          # FirstMate universal-toolchain prerequisites (required). lavish-axi
          # stays deferred (presentation-only).
          nodejs = pkgs.nodejs;
          no-mistakes = pkgs.callPackage ./nix/pkgs/no-mistakes.nix { };
          # Memex: audited GitHub release binary (upstream flake is source/rust-overlay).
          memex = pkgs.callPackage ./nix/pkgs/memex.nix { };
          # ACP bridge for No Mistakes native cursor alias (cursor-agent acp).
          acpx = pkgs.callPackage ./nix/pkgs/axi/acpx.nix { };
          gh-axi = pkgs.callPackage ./nix/pkgs/axi/gh-axi.nix { };
          chrome-devtools-axi = pkgs.callPackage ./nix/pkgs/axi/chrome-devtools-axi.nix { };
          tasks-axi = pkgs.callPackage ./nix/pkgs/axi/tasks-axi.nix { };
          quota-axi = pkgs.callPackage ./nix/pkgs/axi/quota-axi.nix { };
        };
      mkWslProfile =
        module: extraArgs:
        home-manager.lib.homeManagerConfiguration {
          inherit pkgs;
          extraSpecialArgs = {
            inherit pkcPackages pkgsLatest astralPackages;
          }
          // extraArgs;
          modules = [
            sops-nix.homeManagerModules.sops
            module
          ];
        };
    in
    {
      homeConfigurations = {
        "jesus@home-wsl" = mkWslProfile ./nix/hosts/home-wsl.nix {
          # Private transport only. Pure/public evaluation sees null and keeps
          # the non-activatable placeholder; the validated wrapper supplies the
          # explicit local selector with `--impure` for a real HOME generation.
          homeMcpTunnelHost =
            let
              value = builtins.getEnv "WORKSTATIONKIT_HOME_MCP_HOST";
            in
            if value == "" then null else value;
        };
        "jesus@office-wsl" = mkWslProfile ./nix/hosts/office-wsl.nix { };
      };

      devShells.${system}.default = pkgs.mkShell {
        packages = with pkgs; [
          actionlint
          bats
          gitleaks
          python3
          python3Packages.pytest
          python3Packages.pyyaml
          # Type checkers for CI/devShell; pyright is intentionally not global.
          pyright
          astralPackages.ty
          shellcheck
          shfmt
          # Share the same pinned Astral uv with the Home Manager profiles.
          astralPackages.uv
          yamllint
          zsh
          # Same official osv-scanner derivation as the Home Manager profiles.
          (pkgs.callPackage ./nix/pkgs/osv-scanner.nix { })
        ];
      };
    };
}
