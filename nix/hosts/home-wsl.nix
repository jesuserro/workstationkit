{ config, lib, ... }:

{
  imports = [
    ../modules/base.nix
    ../modules/secrets.nix
    ../modules/shell.nix
    ../modules/pkc.nix
    ../modules/workstation.nix
    ../modules/wsl.nix
  ];

  # Real profiles expect the MCP/integration secrets: fail closed at activation
  # if the operator-supplied encrypted input is missing (docs/SECRETS_EXAMPLES.md).
  workstation.secrets.enable = true;

  # HOME Desktop Commander WSL: stdio DC behind OpenAI Secure MCP Tunnel.
  # Replaced a retired remote Desktop Commander service; see docs/runbooks/home-mcp-tunnel.md.
  services.home-mcp-tunnel.enable = true;
  # Host-bound profile selector; a local module may override it (lib.mkDefault).
  services.home-mcp-tunnel.hostName = lib.mkDefault "home-host";

  # Non-secret personal selectors, scoped to HOME (never the office profile).
  home.sessionVariables = {
    DOTFILES_VERCEL_SCOPE = lib.mkDefault "jesus-erro";
    DOTFILES_VERCEL_PROJECT = lib.mkDefault "jesuserro.com";
  };
  # systemd services do not source Home Manager's shell session variables.
  systemd.user.services.home-mcp-tunnel.Service.Environment = [
    "AGENT_CLI_CREDENTIAL_STORE=file"
    "DOTFILES_VERCEL_SCOPE=${config.home.sessionVariables.DOTFILES_VERCEL_SCOPE}"
    "DOTFILES_VERCEL_PROJECT=${config.home.sessionVariables.DOTFILES_VERCEL_PROJECT}"
  ];

  # Managed `cursor` for this host only: replaces the former unmanaged shim so
  # `cursor -n <worktree>` also works from the tunnel's minimal systemd PATH.
  home.file.".local/bin/cursor" = {
    source = ../../bin/cursor-wsl;
    executable = true;
    force = true;
  };

  # DevXKit v0.9.15 repository inventory (home only; never the office profile).
  # Non-forced: an existing ~/.config/devxkit/repos.toml wins and activation fails
  # closed instead of overwriting user state. Refresh stays explicit in DevXKit;
  # this file never triggers one. Contract:
  # tests/python/test_devxkit_consumer_inventory.py.
  home.file.".config/devxkit/repos.toml" = {
    source = ../../config/devxkit/repos.toml;
    force = false;
  };
}
