/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/

{
  description = "The latest AWS CLI v2, as a nixpkgs overlay";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      inherit (nixpkgs) lib;
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAllSystems =
        f:
        lib.genAttrs systems (
          system:
          f (
            import nixpkgs {
              inherit system;
              overlays = [ self.overlays.default ];
            }
          )
        );
      lintersFor =
        pkgs: with pkgs; [
          actionlint
          deadnix
          gitleaks
          nixfmt
          reuse
          ruff
          semgrep
          shellcheck
          statix
          zizmor
        ];
    in
    {
      overlays.default = final: _: {
        awscli2 = final.callPackage ./package.nix { };
      };

      packages = forAllSystems (pkgs: {
        inherit (pkgs) awscli2;
        default = pkgs.awscli2;
      });

      checks = forAllSystems (
        pkgs:
        import ./tests {
          inherit pkgs self;
          linters = lintersFor pkgs;
        }
      );

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell { packages = [ pkgs.awscli2 ] ++ lintersFor pkgs; };
      });

      formatter = forAllSystems (pkgs: pkgs.nixfmt-tree);
    };
}
