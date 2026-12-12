{
  lib,
  stdenvNoCC,
  fetchurl,
  gnutar,
  gzip,
  findutils,
  coreutils,
}:

# Official x86_64 Linux MUSL binaries, managed exclusively by Home Manager.
# SHA-256 hashes are taken from the corresponding Astral GitHub Release assets.
# These are static releases: no cargo, rustc, floating inputs, or CI Rust builds.
let
  mkAstralBinary =
    {
      pname,
      version,
      hash,
    }:
    stdenvNoCC.mkDerivation {
      inherit pname version;

      src = fetchurl {
        url = "https://github.com/astral-sh/${pname}/releases/download/${version}/${pname}-x86_64-unknown-linux-musl.tar.gz";
        inherit hash;
      };

      nativeBuildInputs = [
        gnutar
        gzip
        findutils
        coreutils
      ];

      dontConfigure = true;
      dontBuild = true;

      unpackPhase = ''
        runHook preUnpack
        mkdir unpacked
        tar -xzf "$src" -C unpacked
        runHook postUnpack
      '';

      installPhase = ''
        runHook preInstall
        binary="$(find unpacked -type f -name "${pname}" -print -quit)"
        test -n "$binary"
        install -Dm755 "$binary" "$out/bin/${pname}"
        ${lib.optionalString (pname == "uv") ''
          uvx="$(find unpacked -type f -name uvx -print -quit)"
          test -n "$uvx"
          install -Dm755 "$uvx" "$out/bin/uvx"
        ''}
        runHook postInstall
      '';

      meta = {
        description = "Pinned official Astral ${pname} binary";
        homepage = "https://github.com/astral-sh/${pname}";
        mainProgram = pname;
        platforms = [ "x86_64-linux" ];
      };
    };
in
{
  ruff = mkAstralBinary {
    pname = "ruff";
    version = "0.17.7";
    hash = "sha256-8b4RltZjyny0gJ/bn6FzmYfmtL3lo0s7aZ1IkZnNwhI=";
  };
  ty = mkAstralBinary {
    pname = "ty";
    version = "1.4.0";
    hash = "sha256-gOyHkHbCyX8zwZ8iYA6jpgvJv2MXA7600Xv7uP6nywE=";
  };
  uv = mkAstralBinary {
    pname = "uv";
    version = "0.13.14";
    hash = "sha256-nWQ7nXGV23dJlvnR6vajyp4KSN3tIVcgFMwLJO9VHCY=";
  };
}
