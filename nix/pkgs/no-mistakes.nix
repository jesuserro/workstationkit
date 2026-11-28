{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
}:

# FirstMate prerequisite and canonical Dotfiles delivery gate (Wave 5 / previous review).
# Upstream has no flake; pin the latest stable Linux amd64 release binary.
stdenv.mkDerivation rec {
  pname = "no-mistakes";
  version = "1.84.0";

  src = fetchurl {
    url = "https://github.com/kunchenguid/no-mistakes/releases/download/v${version}/no-mistakes-v${version}-linux-amd64.tar.gz";
    hash = "sha256-sPuKnfQSxfofuSo1hP+h1NW01uDRc476L4uIMg+L8cI=";
  };

  nativeBuildInputs = lib.optionals stdenv.hostPlatform.isLinux [ autoPatchelfHook ];

  sourceRoot = ".";

  installPhase = ''
    runHook preInstall
    install -Dm755 no-mistakes "$out/bin/no-mistakes"
    runHook postInstall
  '';

  meta = {
    description = "Local AI validation gate CLI (FirstMate prerequisite)";
    homepage = "https://github.com/kunchenguid/no-mistakes";
    license = lib.licenses.mit;
    mainProgram = "no-mistakes";
    platforms = [ "x86_64-linux" ];
  };
}
