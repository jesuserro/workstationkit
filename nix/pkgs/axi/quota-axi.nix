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
  version = "0.1.56";
  hash = "sha256-HV0WVOztQQCRKjVAIm6njvcRaUWcLTjgx3sCr6Mn0Ho=";
  npmDepsHash = "sha256-BT5JjYr5sXOu6oV/fV4eMv0OC/dVY6WDTzePayxlTaQ=";
}
