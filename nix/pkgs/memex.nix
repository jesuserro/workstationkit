{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
  openssl,
}:

# Memex CLI for Dotfiles v1.0.26 (previous review).
# Upstream flake builds from source via rust-overlay with no binary cache; that
# is disproportionate for HM/CI (same reason Dotfiles uses herdr-nix binaries).
# Pin the audited GitHub release tarball instead; settings live in nix/modules/memex.nix.
stdenv.mkDerivation rec {
  pname = "memex";
  version = "0.31.1";

  src = fetchurl {
    url = "https://github.com/nicosuave/memex/releases/download/v${version}/memex-${version}-linux-x86_64.tar.gz";
    hash = "sha256-a4FP113vINvc6oRa7hn2O7HTZYHabk9xoxTSqah+d+0=";
  };

  nativeBuildInputs = lib.optionals stdenv.hostPlatform.isLinux [ autoPatchelfHook ];

  buildInputs = lib.optionals stdenv.hostPlatform.isLinux [
    openssl
    stdenv.cc.cc.lib
  ];

  sourceRoot = ".";

  installPhase = ''
    runHook preInstall
    install -Dm755 memex "$out/bin/memex"
    runHook postInstall
  '';

  meta = {
    description = "Local search engine for agent conversation history";
    homepage = "https://github.com/nicosuave/memex";
    license = lib.licenses.mit;
    mainProgram = "memex";
    platforms = [ "x86_64-linux" ];
  };
}
