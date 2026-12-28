{
  lib,
  buildNpmPackage,
  fetchurl,
  nodejs,
  makeWrapper,
  runCommand,
}:

import ./mk-npm-cli.nix {
  inherit
    lib
    buildNpmPackage
    fetchurl
    nodejs
    makeWrapper
    runCommand
    ;
  pname = "quota-axi";
  version = "0.1.76";
  hash = "sha256-Uc6AHzueABhUt6SSiHdYW/MqOwCw+AIGqtLNtWFVAss=";
  npmDepsHash = "sha256-JQ5oENIm+8jVsyXMu60mXl5oigjSdZPxNs46XZqPZGo=";
  # Runtime-only lock: dist/ ships prebuilt, so dev tooling is not vendored.
  vendoredPackageJson = true;
}
