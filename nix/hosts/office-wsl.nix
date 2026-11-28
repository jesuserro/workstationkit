{ ... }:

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
}
