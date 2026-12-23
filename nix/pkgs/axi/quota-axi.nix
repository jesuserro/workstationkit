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
  version = "0.1.67";
  hash = "sha256-JE1Lt46FPJOIz4cFI+iqpCAXLi1eIUoz7g/62S236JU=";
  npmDepsHash = "sha256-F53SF4UcTKHv5WrJnzVWlNShvRdiaBem23O2kEBqMk8=";
}
