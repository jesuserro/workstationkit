{
  config,
  lib,
  pkgs,
  pkcPackages,
  ...
}:
let
  cfg = config.services.home-mcp-tunnel;
  # Single version source shared with scripts/install-home-mcp-tunnel.sh.
  pins = lib.importJSON ../../config/home-mcp-tunnel/pins.json;
  sourceRoot = ../../.;
  prepareRuntimes = pkgs.writeShellScript "prepare-home-mcp-tunnel-runtimes" ''
    export PATH="${
      lib.makeBinPath [
        pkcPackages.nodejs
        pkgs.curl
        pkgs.unzip
        pkgs.coreutils
        pkgs.diffutils
        pkgs.gawk
      ]
    }:$PATH"
    export XDG_DATA_HOME="${config.xdg.dataHome}"
    exec ${pkgs.bash}/bin/bash "${sourceRoot}/scripts/install-home-mcp-tunnel.sh"
  '';
  releases = "${config.xdg.dataHome}/home-mcp-tunnel/releases";
  # Same immutable identity as the installer: version plus npm lock digest.
  dcLockId = "lock-${
    builtins.substring 0 16 (builtins.hashFile "sha256" ../../config/home-mcp-tunnel/package-lock.json)
  }";
  entrypoint = "${releases}/desktop-commander-${pins.desktopCommander.version}-${dcLockId}/node_modules/@wonderwhy-er/desktop-commander/dist/index.js";
  tunnelClient = "${releases}/tunnel-client-${pins.tunnelClient.version}/tunnel-client";
  # Private, operator-written 0600 file with CONTROL_PLANE_TUNNEL_ID and
  # CONTROL_PLANE_API_KEY. Never managed, created or read by Home Manager.
  runtimeEnv = "${config.xdg.configHome}/home-mcp-tunnel/runtime.env";
  publicHostPlaceholder = "home-host";
  # tunnel-client passes its environment to the stdio child. Strip the tunnel
  # credentials so DC tools (start_process env, ...) cannot reveal them.
  mcpCommand = lib.concatStringsSep " " [
    "${pkgs.coreutils}/bin/env"
    "-u CONTROL_PLANE_API_KEY"
    "-u CONTROL_PLANE_TUNNEL_ID"
    "${pkcPackages.nodejs}/bin/node"
    entrypoint
  ];
in
{
  options.services.home-mcp-tunnel = {
    enable = lib.mkEnableOption ''
      the HOME Desktop Commander WSL user service: pinned Desktop Commander
      over stdio, supervised by OpenAI tunnel-client (Secure MCP Tunnel).
      Stays inactive until the runtimes are installed and the private runtime
      environment exists. See docs/runbooks/home-mcp-tunnel.md
    '';
    hostName = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "[A-Za-z0-9-]+");
      default = null;
      description = ''
        Only this host may run the tunnel; its credentials are host-bound.
        No module default: the profile must name the host, and enabling the
        service without it fails evaluation. The public HOME profile uses an
        inert placeholder; a provisioned activation rejects that placeholder.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = cfg.hostName != null;
        message = "services.home-mcp-tunnel.hostName must be set when the tunnel is enabled.";
      }
    ];

    # A public build may retain the placeholder for credential-free CI. Once
    # the tunnel is provisioned, fail before Home Manager's write boundary if
    # the private selector was omitted or does not match the kernel hostname.
    # Values are deliberately never printed.
    home.activation.validateHomeMcpTunnelHost = lib.hm.dag.entryBefore [ "writeBoundary" ] ''
      if [[ -e ${lib.escapeShellArg runtimeEnv} ]]; then
        if [[ ${lib.escapeShellArg cfg.hostName} == ${lib.escapeShellArg publicHostPlaceholder} ]]; then
          echo "HOME MCP tunnel: activation refused; private host selector is missing." >&2
          exit 1
        fi
        actual_host="$(${pkgs.coreutils}/bin/cat /proc/sys/kernel/hostname)"
        if [[ "$actual_host" != ${lib.escapeShellArg cfg.hostName} ]]; then
          echo "HOME MCP tunnel: activation refused; private host selector does not match this host." >&2
          exit 1
        fi
        unset actual_host
      fi
    '';

    # Stage and verify the pinned releases after Home Manager's write boundary,
    # but before linking the generation or reloading units. `run` preserves
    # Home Manager's dry-run contract.
    home.activation.installHomeMcpTunnelRuntimes =
      lib.hm.dag.entryBetween [ "linkGeneration" ] [ "writeBoundary" ]
        ''
          run "${prepareRuntimes}"
        '';

    # Expose the same installer to maintenance before Home Manager can
    # change its profile at the write boundary.
    home.extraBuilderCommands = ''
      ln -s ${prepareRuntimes} "$out/prepare-home-mcp-tunnel-runtimes"
    '';

    systemd.user.services.home-mcp-tunnel = {
      Unit = {
        Description = "HOME Desktop Commander WSL (OpenAI Secure MCP Tunnel, stdio)";
        ConditionHost = cfg.hostName;
        ConditionPathExists = [
          runtimeEnv
          tunnelClient
          entrypoint
        ];
      };
      Service = {
        Type = "simple";
        # Structural settings are flags so the private environment file cannot
        # override them (tunnel-client precedence: flags > environment).
        ExecStart = lib.concatStringsSep " " [
          tunnelClient
          "run"
          "\"--mcp.command=${mcpCommand}\""
          "--mcp.oauth-discovery=disabled"
          "--health.listen-addr=${pins.healthListenAddr}"
          "--log.format=json"
          "--log.level=info"
        ];
        EnvironmentFile = runtimeEnv;
        WorkingDirectory = config.home.homeDirectory;
        Environment = [
          # Same DC tool resolution as the DC Remote unit (previous review): Nix first,
          # then Linux, and only Windows PowerShell for interop.
          "PATH=${config.home.profileDirectory}/bin:/nix/var/nix/profiles/default/bin:${config.home.homeDirectory}/.local/bin:/usr/local/bin:/usr/bin:/bin:/mnt/c/Windows/System32/WindowsPowerShell/v1.0"
        ];
        # DC tools inherit this mask; the private runtime env stays 0600.
        UMask = "0022";
        # tunnel-client restarts a failed stdio child itself; systemd restarts
        # the client. Stdio tunnels must never overlap: one unit, one instance.
        Restart = "on-failure";
        RestartSec = 10;
        TimeoutStopSec = 30;
        KillMode = "control-group";
      };
      Install.WantedBy = [ "default.target" ];
    };
  };
}
