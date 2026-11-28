{ ... }:

{
  # Opt-in per host; office never enables it (HOME Desktop Commander WSL).
  imports = [ ./home-mcp-tunnel.nix ];

  targets.genericLinux = {
    enable = true;
    gpu.enable = false;
  };
}
