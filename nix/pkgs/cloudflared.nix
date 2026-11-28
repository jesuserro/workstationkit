{
  lib,
  stdenvNoCC,
  fetchurl,
}:

# Verified 2026-11-17 against the official release body AND asset digest:
# https://github.com/cloudflare/cloudflared/releases/tag/2026.11.1
# Keep one Home Manager owner; no flake.lock or agent CLI changes required.
stdenvNoCC.mkDerivation rec {
  pname = "cloudflared";
  version = "2026.11.1";
  src = fetchurl {
    url = "https://github.com/cloudflare/cloudflared/releases/download/${version}/cloudflared-linux-amd64";
    sha256 = "97bb3b02d23a5980fc9c15a1a270e692da1923f103f920d5b16d4931d5ab55e7";
  };
  dontUnpack = true;
  dontStrip = true;
  installPhase = ''
    runHook preInstall
    install -Dm755 "$src" "$out/bin/cloudflared"
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    "$out/bin/cloudflared" --version | grep -F "version ${version} "
    runHook postInstallCheck
  '';
  meta = {
    description = "Cloudflare Tunnel client (official release binary)";
    homepage = "https://github.com/cloudflare/cloudflared";
    license = lib.licenses.asl20;
    mainProgram = "cloudflared";
    platforms = [ "x86_64-linux" ];
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}
