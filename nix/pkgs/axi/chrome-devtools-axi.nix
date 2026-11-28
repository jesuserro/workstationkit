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
  pname = "chrome-devtools-axi";
  version = "0.1.38";
  hash = "sha256-F86i+vN0l4XTtDFXh/tOnuat7TYP8eu7yqP2SPGwGJ8=";
  npmDepsHash = "sha256-PWoSRlsxhonJ8NoucmifJXLnXYMa8KwxWPEDSX/ezmU=";
}
