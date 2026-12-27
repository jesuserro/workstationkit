{
  lib,
  stdenvNoCC,
  fetchurl,
}:

# Priority security scanner: both locked nixpkgs lag (stable 2.3.3, unstable 2.7.0).
# Verified 2026-12-23: the official v2.8.1 release asset digest AND the release
# osv-scanner_SHA256SUMS line agree on this SHA-256. Static Go binary; no build.
# One owner shared by Home Manager and the devShell; no flake.lock change.
stdenvNoCC.mkDerivation rec {
  pname = "osv-scanner";
  version = "2.8.1";
  src = fetchurl {
    url = "https://github.com/google/osv-scanner/releases/download/v${version}/osv-scanner_linux_amd64";
    sha256 = "57f5f728d1d2e5fe74c38e9e900d3ce707316b206360cfc3a798eb997d183b1f";
  };
  dontUnpack = true;
  dontStrip = true;
  installPhase = ''
    runHook preInstall
    install -Dm755 "$src" "$out/bin/osv-scanner"
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    "$out/bin/osv-scanner" --version | grep -F "osv-scanner version: ${version}"
    runHook postInstallCheck
  '';
  meta = {
    description = "OSV vulnerability scanner (official release binary)";
    homepage = "https://github.com/google/osv-scanner";
    license = lib.licenses.asl20;
    mainProgram = "osv-scanner";
    platforms = [ "x86_64-linux" ];
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}
