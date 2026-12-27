{
  lib,
  buildNpmPackage,
  fetchurl,
  nodejs_24,
  makeWrapper,
  autoPatchelfHook,
  stdenv,
  openssl,
  zlib,
  runCommand,
}:
let
  # freshness-hold: 1.0.0-rc.2 release candidate; manual review required
  # HOLD: release candidate; no automatic updates.
  version = "1.0.0-rc.2";
  tarball = fetchurl {
    url = "https://registry.npmjs.org/cf/-/cf-${version}.tgz";
    hash = "sha256-c4OCQdD2M84FVifHJXG5P6ENjl/DBGtyxw8W3nknzfk=";
  };
  src = runCommand "cloudflare-cli-${version}-src" { } ''
    mkdir -p "$out"
    tar -xzf ${tarball} -C "$out" --strip-components=1
    # Published dist is prebuilt; retain upstream runtime metadata/dependencies,
    # except security override (#66): miniflare ws 8.21.0 -> 8.23.1 (upstream
    # miniflare's own later pin).
    cp ${./cloudflare-cli/package.json} "$out/package.json"
    cp ${./cloudflare-cli/package-lock.json} "$out/package-lock.json"
  '';
in
assert lib.versionAtLeast nodejs_24.version "24.22.0";
buildNpmPackage {
  pname = "cloudflare-cli"; # npm cf; unrelated to cloudflared and Wrangler.
  inherit version src;
  nodejs = nodejs_24;
  npmDepsHash = "sha256-kRfKnCohffBdbueQwINVHqXCuzgoUEOiPCDhw6gkXzY=";
  dontNpmBuild = true;
  npmRebuildFlags = [ "--ignore-scripts" ];
  npmPackFlags = [ "--ignore-scripts" ];
  nativeBuildInputs = [
    makeWrapper
    autoPatchelfHook
  ];
  buildInputs = [
    stdenv.cc.cc.lib
    openssl
    zlib
  ];
  # patchelf 0.15.2 corrupts the bundled libvips when rewriting its RPATH.
  # Preserve that library; patch its consumer and workerd with resolved Nix deps.
  # Node already loads the same Nix libstdc++/libgcc required by libvips.
  dontAutoPatchelf = true;
  postFixup = ''
    modules="$out/lib/node_modules/cf/node_modules"
    addAutoPatchelfSearchPath "$modules/@img/sharp-libvips-linux-x64/lib"
    autoPatchelf --no-recurse "$modules/@img/sharp-linux-x64/lib" "$modules/@cloudflare/workerd-linux-64/bin"
  '';
  postInstall = ''
    for command in cf cloudflare; do
      wrapProgram "$out/bin/$command" --prefix PATH : ${lib.makeBinPath [ nodejs_24 ]}
    done
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    export HOME="$TMPDIR/home" XDG_CONFIG_HOME="$TMPDIR/config" CI=1
    mkdir -p "$HOME" "$XDG_CONFIG_HOME"
    "$out/bin/cf" --version | grep -F '${version}'
    "$out/bin/cf" --help > "$TMPDIR/help"
    grep -i cloudflare "$TMPDIR/help"
    "$out/bin/cloudflare" --version | grep -F '${version}'
    # Verify the locked native runtime without starting a dev server.
    ${nodejs_24}/bin/node "$out/lib/node_modules/cf/node_modules/workerd/bin/workerd" --version
    (cd "$out/lib/node_modules/cf"; ${nodejs_24}/bin/node -e "require('sharp')")
    runHook postInstallCheck
  '';
  meta = {
    description = "Official Cloudflare CLI (cf), pinned release candidate";
    homepage = "https://github.com/cloudflare/cf";
    license = with lib.licenses; [
      mit
      asl20
    ];
    mainProgram = "cf";
    platforms = [ "x86_64-linux" ];
  };
}
