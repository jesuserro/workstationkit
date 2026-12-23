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
  pname = "tasks-axi";
  version = "0.2.6";
  hash = "sha256-kzQv5sga9RZpvYonP56ImjY0KISHc8yQe64fcak5Cdk=";
  npmDepsHash = "sha256-K5r7MZJE9k2ZuDYHAFLhMzNg+JxCfx+voZpj8qtZGMA=";
}
