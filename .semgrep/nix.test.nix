/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/

{
  # ok: only-nixpkgs
  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
  # ruleid: only-nixpkgs
  inputs.other.url = "github:someone/something";
  # ruleid: no-settings-for-others
  nixConfig.extra-substituters = [ "https://example.net" ];
  # ok: only-pinned-fetches
  a = fetchurl { inherit (pin) url hash; };
  # ruleid: only-pinned-fetches
  b = builtins.fetchTarball "https://example.net";
  # ruleid: only-pinned-fetches
  c = fetchPypi { };
  # ruleid: no-made-up-hashes
  d = lib.fakeHash;
  # ruleid: no-made-up-hashes
  e.hash = "";
  # ruleid: stays-in-the-sandbox
  __noChroot = true;
  # ok: stays-in-the-sandbox
  __darwinAllowLocalNetworking = true;
  # ruleid: tests-stay-on
  disabledTests = [ "test_something" ];
  # ruleid: tests-stay-on
  f = "python -m pytest --deselect something";
  # ok: tests-stay-on
  g = "python -m pytest unit functional";
}
