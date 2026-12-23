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
  npmDepsHash = "sha256-89W08P2RV5Qt+Pope6+yE/mVv6Y+AgB/VZN8G1qJjww=";
}
