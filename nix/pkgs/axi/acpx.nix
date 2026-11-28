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
  pname = "acpx";
  version = "0.19.4";
  hash = "sha256-zLHkrRyxRoSTdprzoroN9q7/tOHhdlQfHyMfPsV4IxE=";
  npmDepsHash = "sha256-JdNaaEbSe6hiUlqkxg0WBPREmhhJ9ULSzQZmYuanwPA=";
}
