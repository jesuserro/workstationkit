{
  lib,
  buildNpmPackage,
  fetchurl,
  nodejs,
  makeWrapper,
  runCommand,
}:
let
  # Reviewed 2026-11-25: isolated Nix candidate and authenticated org project read PASS.
  version = "9.9.10";
  tarball = fetchurl {
    url = "https://registry.npmjs.org/neon/-/neon-${version}.tgz";
    hash = "sha256-v88lh1cLTz1MWBOLU+d/tdpFUOLflZBC2EKQ0klfBVo=";
  };
  src = runCommand "neon-cli-${version}-src" { } ''
    mkdir -p "$out"
    tar -xzf ${tarball} -C "$out" --strip-components=1
    # Published dist is prebuilt. Omit unpublished development workspace packages
    # from dependency resolution; runtime dependencies/bin remain upstream's.
    cp ${./neon-cli/package.json} "$out/package.json"
    cp ${./neon-cli/package-lock.json} "$out/package-lock.json"
  '';
in
buildNpmPackage {
  pname = "neon-cli"; # pkgs.neon is an unrelated WebDAV library.
  inherit version src;
  npmDepsHash = "sha256-wlxgmUwAPNbzIvjlKlkCuSfezCdXkF7nQG5OpGtOIiU=";
  dontNpmBuild = true;
  npmRebuildFlags = [ "--ignore-scripts" ];
  npmPackFlags = [ "--ignore-scripts" ];
  nativeBuildInputs = [ makeWrapper ];
  postInstall = ''
    wrapProgram "$out/bin/neon" --prefix PATH : ${lib.makeBinPath [ nodejs ]}
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    HOME="$TMPDIR" "$out/bin/neon" --version | grep -F '${version}'
    runHook postInstallCheck
  '';
  meta = {
    description = "Official Neon CLI (npm neon), with locked runtime dependencies";
    homepage = "https://neon.com/docs/reference/neon-cli";
    license = lib.licenses.asl20;
    mainProgram = "neon";
    platforms = lib.platforms.linux;
  };
}
