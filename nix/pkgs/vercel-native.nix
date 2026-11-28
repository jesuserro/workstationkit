{
  lib,
  stdenvNoCC,
  stdenv,
  fetchurl,
  autoPatchelfHook,
}:
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "vercel-native-cli";
  version = "66.6.0";
  src = fetchurl {
    url = "https://registry.npmjs.org/@vercel/vc-native-linux-x64/-/vc-native-linux-x64-${finalAttrs.version}.tgz";
    hash = "sha256-X99pqrxDKWDhe5EuUjcXj1t+RLioukmggvtnF9qS3DE=";
  };
  nativeBuildInputs = [ autoPatchelfHook ];
  buildInputs = [ stdenv.cc.cc.lib ];
  unpackPhase = ''
    tar -xzf "$src"
  '';
  installPhase = ''
    mkdir -p "$out/bin"
    install -m755 package/bin/vercel "$out/bin/vercel"
  '';
  doInstallCheck = true;
  dontStrip = true;
  installCheckPhase = ''
    HOME="$TMPDIR" "$out/bin/vercel" --version | grep -F "${finalAttrs.version}"
  '';
  meta = {
    description = "Official prebuilt native Vercel CLI for Linux x64";
    homepage = "https://vercel.com/docs/cli";
    license = lib.licenses.asl20;
    mainProgram = "vercel";
    platforms = [ "x86_64-linux" ];
  };
})
