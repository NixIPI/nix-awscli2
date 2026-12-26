/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/

{
  lib,
  stdenv,
  python3,
  fetchFromGitHub,
  fetchurl,
  runCommand,
  cacert,
  cmake,
  perl,
  groff,
  less,
  installShellFiles,
  libredirect,
  strip-nondeterminism,
  tzdata,
  versionCheckHook,
  runUnitTests ? true,
}:

let
  pins = import ./pins.nix;

  src = fetchFromGitHub {
    owner = "aws";
    repo = "aws-cli";
    tag = pins.version;
    inherit (pins) hash;
  };

  package =
    pname:
    {
      version,
      url,
      hash,
    }:
    python3.pkgs.buildPythonPackage (
      {
        inherit pname version;
        src = fetchurl { inherit url hash; };
        doCheck = false;
        dontCheckRuntimeDeps = true;
      }
      // (
        if lib.hasSuffix ".whl" url then
          { format = "wheel"; }
        else
          {
            pyproject = true;
            build-system = [ python3.pkgs.setuptools ];
          }
      )
      // lib.optionalAttrs (pname == "awscrt") {
        nativeBuildInputs = [ cmake ] ++ lib.optional (!stdenv.hostPlatform.isDarwin) perl;
        dontUseCmakeConfigure = true;
        # aws-lc's entropy source has to be built without optimization, which fortify needs
        hardeningDisable = [ "fortify" ];
      }
    );

  libraries = lib.mapAttrs package pins.libraries;

  certificates = "${cacert}/etc/ssl/certs/ca-no-trust-rules-bundle.crt";

  trustSystemCertificates = ''
    ln -sf ${certificates} awscli/botocore/cacert.pem
    cat ${./system-ca.py} >>awscli/botocore/httpsession.py
  '';

  testTools = {
    python =
      extra:
      python3.withPackages (
        ps:
        lib.attrValues libraries
        ++ (with ps; [
          jsonschema
          mock
          pytest
          pytest-xdist
        ])
        ++ extra ps
      );

    # What the sandbox lacks: time zones, and CA certificates at one of the system paths where awscrt looks
    environment = ''
      export HOME=$TMPDIR LANG=C.UTF-8 TZDIR=${tzdata}/share/zoneinfo
    ''
    + lib.optionalString stdenv.hostPlatform.isLinux ''
      export LD_PRELOAD=${libredirect}/lib/libredirect.so
      export NIX_REDIRECTS=/etc/pki/tls/certs/ca-bundle.crt=${cacert}/etc/ssl/certs/ca-bundle.crt
    '';
  };

  # Tests run in a derivation of their own, where they can't change the package
  unitTests =
    runCommand "awscli2-unit-tests-${pins.version}"
      {
        nativeBuildInputs = [ (testTools.python (_: [ ])) ];
        __darwinAllowLocalNetworking = true;
      }
      ''
        cp -r --no-preserve=mode ${src} source
        cd source
        ${trustSystemCertificates}
        ${testTools.environment}
        python -m pytest tests/unit -Wignore::DeprecationWarning --numprocesses=$NIX_BUILD_CORES
        touch $out
      '';

  # Not in the installers AWS signs, and only used to build and test the CLI
  buildOnly = [
    "__main__"
    "autocomplete/autogen"
    "autocomplete/generator"
    "autocomplete/local/indexer"
    "autocomplete/serverside/indexer"
    "testutils"
  ];
in
python3.pkgs.buildPythonApplication {
  pname = "awscli2";
  inherit (pins) version;
  pyproject = true;

  inherit src;

  env = lib.optionalAttrs runUnitTests { UNIT_TESTS = "${unitTests}"; };

  # Upstream's test files are gone before any of its code runs
  postPatch = ''
    find . -mindepth 1 -maxdepth 1 ! -name awscli ! -name backends ! -name bin \
      ! -name pyproject.toml ! -name README.rst ! -name LICENSE.txt -exec rm -r {} +
    ${trustSystemCertificates}
  '';

  build-system = [ (package "flit-core" pins.build.flit-core) ];

  dependencies = lib.attrValues libraries;

  nativeBuildInputs = [
    installShellFiles
    strip-nondeterminism
  ];

  makeWrapperArgs = [
    "--unset"
    "NIX_PYTHONPATH"
    "--unset"
    "PYTHONPATH"
    "--suffix"
    "PATH"
    ":"
    (lib.makeBinPath [
      groff
      less
    ])
  ];

  postBuild = ''
    strip-nondeterminism --type zip dist/*.whl
  '';

  # Upstream's build script ran, so check that it installed the source and nothing else
  postInstall = ''
    installed=$out/${python3.sitePackages}/awscli
    find $out -name __pycache__ -prune -exec rm -r {} +
    diff -r -x ac.index -x cacert.pem -x httpsession.py ${src}/awscli $installed
    cat ${src}/awscli/botocore/httpsession.py ${./system-ca.py} | diff - $installed/botocore/httpsession.py
    diff ${certificates} $installed/botocore/cacert.pem
    rm $installed/{${lib.concatStringsSep "," buildOnly}}.py $out/bin/aws.cmd
    python -m compileall -q $installed

    installShellCompletion --cmd aws \
      --bash <(echo "complete -C $out/bin/aws_completer aws") \
      --zsh <(printf '%s\n' '#compdef aws' 'autoload -U +X bashcompinit && bashcompinit' \
        "complete -C $out/bin/aws_completer aws")
  '';

  postFixup = ''
    rm $out/nix-support/propagated-build-inputs
  '';

  pythonImportsCheck = [ "awscli" ];

  # The Python project is called awscli, not awscli2
  dontCheckPythonMetadata = true;

  nativeInstallCheckInputs = [ versionCheckHook ];

  passthru = {
    inherit
      pins
      libraries
      testTools
      unitTests
      buildOnly
      certificates
      ;
  };

  meta = {
    description = "Unified tool to manage your AWS services (AWS CLI v2)";
    homepage = "https://aws.amazon.com/cli/";
    changelog = "https://github.com/aws/aws-cli/blob/${pins.version}/CHANGELOG.rst";
    license = lib.licenses.asl20;
    mainProgram = "aws";
    platforms = lib.platforms.unix;
  };
}
