{
  lib,
  buildNpmPackage,
  fetchurl,
  nodejs,
  makeWrapper,
  runCommand,
  pname,
  version,
  hash,
  npmDepsHash,
  # Opt-in: also overlay a vendored runtime-only package.json (upstream minus
  # scripts/devDependencies) so npm ci accepts a runtime-only vendored lock.
  vendoredPackageJson ? false,
  meta ? { },
}:

# Smallest reproducible packaging for axi CLIs that ship prebuilt dist/ on npm
# and have no upstream Nix flake. Vendored package-lock.json lives beside each
# package.nix; npmDepsHash is pinned; no global npm ownership.
let
  tarball = fetchurl {
    url = "https://registry.npmjs.org/${pname}/-/${pname}-${version}.tgz";
    inherit hash;
  };
  # fetchNpmDeps requires package-lock.json inside src; npm registry tarballs
  # omit it, so compose a fixed source with the vendored lock.
  src = runCommand "${pname}-${version}-src" { } (
    ''
      mkdir -p "$out"
      tar -xzf ${tarball} -C "$out" --strip-components=1
      cp ${./${pname}/package-lock.json} "$out/package-lock.json"
    ''
    + lib.optionalString vendoredPackageJson ''
      cp ${./${pname}/package.json} "$out/package.json"
    ''
  );
in
buildNpmPackage {
  inherit
    pname
    version
    src
    npmDepsHash
    ;

  # dist/ is already in the published tarball. npm ci already uses
  # --ignore-scripts; also ignore scripts on rebuild (esbuild optional
  # postinstall) and on npm pack (tasks-axi ships prepack→tsc; pack must not
  # rebuild from source in the sandbox).
  dontNpmBuild = true;
  npmFlags = [ "--omit=optional" ];
  npmRebuildFlags = [ "--ignore-scripts" ];
  npmPackFlags = [ "--ignore-scripts" ];

  nativeBuildInputs = [ makeWrapper ];

  # Ensure the CLI shebang resolves node from Nix.
  postInstall = ''
    wrapProgram "$out/bin/${pname}" --prefix PATH : ${lib.makeBinPath [ nodejs ]}
  '';

  meta = {
    description = "Pinned ${pname} CLI for FirstMate PKC bootstrap";
    homepage = "https://www.npmjs.com/package/${pname}";
    license = lib.licenses.mit;
    mainProgram = pname;
    platforms = lib.platforms.linux;
  }
  // meta;
}
