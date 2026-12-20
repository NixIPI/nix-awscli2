/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/

{
  inputs.nix-awscli2.url = "github:jaxxen-dev/nix-awscli2";

  outputs =
    { nix-awscli2, ... }:
    let
      inherit (nix-awscli2.inputs) nixpkgs;
      forAllSystems = nixpkgs.lib.genAttrs (builtins.attrNames nix-awscli2.packages);
    in
    {
      devShells = forAllSystems (
        system:
        let
          pkgs = import nixpkgs {
            inherit system;
            overlays = [ nix-awscli2.overlays.default ];
          };
        in
        {
          default = pkgs.mkShell { packages = with pkgs; [ awscli2 ]; };
        }
      );

      packages = forAllSystems (system: {
        default = nix-awscli2.packages.${system}.awscli2;
      });
    };
}
