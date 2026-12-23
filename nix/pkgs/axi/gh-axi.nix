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
  pname = "gh-axi";
  version = "0.1.35";
  hash = "sha256-9yWr5EfJkqPWzA2aYyWGcj7RzxbHlRpAvODHPgkD5q4=";
  npmDepsHash = "sha256-auWFQqB+LAoEWyde7o1gFvyMXI8LqjnI4sEhIUgmdiM=";
}
