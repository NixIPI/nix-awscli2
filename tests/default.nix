/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/

{
  pkgs,
  self,
  linters,
}:
let
  inherit (pkgs)
    awscli2
    fetchFromGitHub
    fetchurl
    lib
    python3
    runCommand
    ;
  inherit (awscli2) libraries pins testTools;
  inherit (pkgs.stdenv) hostPlatform;

  check =
    name: nativeBuildInputs: script:
    runCommand "awscli2-${name}" {
      inherit nativeBuildInputs;
      env = {
        AWS_ACCESS_KEY_ID = "AKIDEXAMPLE"; # not a leak: AWS' public example key, test-only
        AWS_SECRET_ACCESS_KEY = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"; # not a leak: AWS' public example key, test-only
        AWS_DEFAULT_REGION = "us-east-1";
        AWS_EC2_METADATA_DISABLED = "true";
        PAGER = "cat";
      };
      __darwinAllowLocalNetworking = true;
    } "export HOME=$TMPDIR\n${builtins.readFile script}\ntouch $out";

  # Upstream's leak tests ask ps how much memory a process uses, which nixpkgs' for macOS isn't allowed to say
  memoryPs = pkgs.writeShellScriptBin "ps" ''
    [ "$1 $3 $4" = "-p -o rss" ] || exec ${pkgs.unixtools.ps}/bin/ps "$@"
    exec ${(python3.withPackages (packages: [ packages.psutil ])).interpreter} -c '
    import psutil, sys
    print("RSS", psutil.Process(int(sys.argv[1])).memory_info().rss // 1024, sep="\n")' "$2"
  '';

  # Runs upstream's tests on a copy of the installed package, with the modules it leaves out that they need
  upstreamTests =
    name: tools: command:
    runCommand "awscli2-${name}"
      {
        nativeBuildInputs = [
          awscli2
          (testTools.python tools)
          (if hostPlatform.isDarwin then memoryPs else pkgs.unixtools.ps)
        ];
        __darwinAllowLocalNetworking = true;
      }
      ''
        ${testTools.environment}
        mkdir installed
        cp -r --no-preserve=mode --preserve=timestamps ${awscli2}/${python3.sitePackages}/awscli installed/
        for module in ${toString awscli2.buildOnly}; do
          cp --no-preserve=mode ${awscli2.src}/awscli/$module.py installed/awscli/$module.py
        done
        export PYTHONPATH=$PWD/installed TESTS_REMOVE_REPO_ROOT_FROM_PATH=true
        cp -r --no-preserve=mode ${awscli2.src}/. source
        cd source/tests
        ${command} -Wignore::DeprecationWarning --numprocesses=$NIX_BUILD_CORES
        touch $out
      '';

  localstub = python3.pkgs.buildPythonPackage {
    pname = "localstub";
    inherit (pins.test.localstub) version;
    format = "wheel";
    src = fetchurl { inherit (pins.test.localstub) url hash; };
    dependencies = with python3.pkgs; [
      anyio
      cryptography
      httptools
      rich
      trustme
      # It needs none of what nixpkgs gives it, which includes another urllib3 than the CLI's
      (truststore.overridePythonAttrs {
        dependencies = [ ];
        doCheck = false;
      })
    ];
  };

  installer =
    arch: file:
    fetchurl {
      url = "https://awscli.amazonaws.com/awscli-exe-linux-${arch}-${pins.version}.zip${
        lib.optionalString (file == "signature") ".sig"
      }";
      hash = pins.installers.${arch}.${file};
    };

  # It cuts a download short and expects that error, but the CLI tries again and reports the next one
  staleTest = "tests/blackbox/test_cp_command.py::test_download_content_length_mismatch_fails";

  # AWS' installer has a Python of its own, which isn't always the version that nixpkgs is on
  pythons =
    lib.filter
      (
        python:
        lib.versionAtLeast python.version "3.13"
        && builtins.match "[0-9]+\\.[0-9]+\\.[0-9]+" python.version != null
      )
      (
        lib.attrValues (
          lib.filterAttrs (name: _: builtins.match "python3[0-9]+" name != null) pkgs.pythonInterpreters
        )
      );

  # Sets $installer, and $python to one that reads its modules
  pickPython = ''
    installer=${installer "x86_64" "hash"}
    for candidate in ${toString (map (python: python.interpreter) pythons)}; do
      if $candidate -I ${./supply-chain/signed.py} --reads $installer; then
        python=$candidate
      fi
    done
    if [ -z "''${python:-}" ]; then
      echo "nixpkgs has no Python of the version in AWS' installer" >&2
      exit 1
    fi
  '';

  awscrtTree = fetchFromGitHub {
    owner = "awslabs";
    repo = "aws-crt-python";
    tag = "v${pins.awscrtTree.version}";
    fetchSubmodules = true;
    inherit (pins.awscrtTree) hash;
  };

  previous = fetchFromGitHub {
    owner = "aws";
    repo = "aws-cli";
    tag = pins.previous.version;
    inherit (pins.previous) hash;
  };

  # Every download, for reproducible.sh to repeat. Nix doesn't when it already has a file with that hash
  sources =
    lib.mapAttrs (_: pin: fetchurl { inherit (pin) url hash; }) (
      pins.libraries // pins.build // pins.test
    )
    // {
      inherit awscrtTree previous;
      cli = awscli2.src;
      installer-x86_64 = installer "x86_64" "hash";
      installer-x86_64-signature = installer "x86_64" "signature";
      installer-aarch64 = installer "aarch64" "hash";
      installer-aarch64-signature = installer "aarch64" "signature";
    };

  reviewWith =
    option:
    runCommand "awscli2-review${option}"
      {
        nativeBuildInputs = [
          python3
          pkgs.semgrep
        ];
        inherit previous;
        env.SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
      }
      ''
        export HOME=$TMPDIR
        python3 -I ${./supply-chain/review.py} --old $previous --since ${pins.previous.version} \
          --new ${awscli2.src} --rules ${../.semgrep/upstream.yml} \
          --reviewed ${./supply-chain/reviewed.txt} ${option} | tee $out
      '';

  librariesToCheck = lib.concatMapStringsSep " " (library: "--library ${library}") (
    lib.attrValues libraries
  );
in
{
  inherit awscli2;

  installed = upstreamTests "installed" (_: [ ]) "python -m pytest unit functional";

  blackbox = upstreamTests "blackbox" (ps: [
    localstub
    ps.pytest-asyncio
  ]) "python ${./classic_s3.py} python -m pytest blackbox --deselect ${staleTest}"; # nosemgrep: tests-stay-on

  override =
    let
      overridden = awscli2.override {
        python3 = pkgs.python313;
        runUnitTests = false;
      };
    in
    runCommand "awscli2-override" { nativeBuildInputs = [ overridden ]; } ''
      export HOME=$TMPDIR
      aws --version | grep -F "aws-cli/${awscli2.version} Python/${pkgs.python313.version} "
      touch $out
    '';

  cli = check "cli" [ awscli2 ] ./cli.sh;

  completion = check "completion" [
    awscli2
    pkgs.bashInteractive
    pkgs.zsh
  ] ./completion.sh;

  s3 = check "s3" [
    awscli2
    pkgs.openssl
    pkgs.versitygw
  ] ./s3.sh;

  signed =
    runCommand "awscli2-signed"
      {
        nativeBuildInputs = [ pkgs.gnupg ];
        pins = builtins.toJSON pins;
        passAsFile = [ "pins" ];
      }
      ''
        signed=${./supply-chain/signed.py}
        ${python3.interpreter} -I $signed --bytecode ${awscli2} ${toString (lib.attrValues libraries)}
        ${pickPython}
        $python -I $signed --installer $installer --signature ${installer "x86_64" "signature"} \
          --source ${awscli2.src} --package ${awscli2} --system-ca ${../system-ca.py} \
          --certificates ${awscli2.certificates} --pins $pinsPath ${librariesToCheck}
        touch $out
      ''
    // {
      inherit sources;
    };
}
// lib.optionalAttrs hostPlatform.isLinux {
  compiled =
    runCommand "awscli2-compiled"
      {
        nativeBuildInputs = [
          python3
          pkgs.binutils-unwrapped
        ];
      }
      ''
        python3 -I ${./supply-chain/compiled.py} \
          --installer ${installer hostPlatform.parsed.cpu.name "hash"} \
          --awscrt-archive ${libraries.awscrt.src} --awscrt-tree ${awscrtTree} \
          --library ${awscli2} ${librariesToCheck}
        touch $out
      '';

  behavior =
    runCommand "awscli2-behavior"
      {
        nativeBuildInputs = [
          python3
          pkgs.groff
          pkgs.openssl
        ];
      }
      ''
        python3 -I ${./supply-chain/behavior.py} --package ${awscli2} \
          --faketime ${pkgs.libfaketime}/lib/libfaketime.so.1
        touch $out
      '';
}
// lib.optionalAttrs (hostPlatform.system == "x86_64-linux") {
  review = reviewWith "" // {
    findings = reviewWith "--list";
  };

  attacks =
    pkgs.runCommandCC "awscli2-attacks"
      {
        nativeBuildInputs = [
          pkgs.binutils-unwrapped
          pkgs.gnupg
          pkgs.groff
          pkgs.openssl
          pkgs.semgrep
        ];
        pins = builtins.toJSON pins;
        release = builtins.toJSON {
          awscrt_archive = libraries.awscrt.src;
          awscrt_tree = awscrtTree;
          inherit (awscli2) certificates;
          compiled_libraries = "${libraries.awscrt} ${libraries.ruamel-yaml-clib}";
          faketime = "${pkgs.libfaketime}/lib/libfaketime.so.1";
          installer = installer "x86_64" "hash";
          libraries = toString (lib.attrValues libraries);
          package = awscli2;
          python = python3.interpreter;
          rules = ../.semgrep/upstream.yml;
          signature = installer "x86_64" "signature";
          source = awscli2.src;
          system_ca = ../system-ca.py;
        };
        passAsFile = [
          "pins"
          "release"
        ];
        env.SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
      }
      ''
        export HOME=$TMPDIR RELEASE=$releasePath PINS=$pinsPath
        ${pickPython}
        $python -I ${./supply-chain}/attacks.py
        touch $out
      '';

  workflow =
    runCommand "nix-awscli2-workflow"
      {
        nativeBuildInputs = [
          pkgs.jq
          python3
        ];
      }
      ''
        python3 -I ${./workflow.py} ${self}
        touch $out
      '';

  lint =
    runCommand "nix-awscli2-lint"
      {
        nativeBuildInputs = linters;
        env = {
          RUFF_NO_CACHE = "true";
          SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
        };
      }
      ''
        export HOME=$TMPDIR
        cd ${self}
        find . -name '*.nix' -exec nixfmt --check {} +
        statix check .
        deadnix --fail .
        shellcheck .github/*.sh .semgrep/run.sh ci.sh update.sh tests/*.sh
        ruff format --check .
        ruff check .
        actionlint .github/workflows/*.yml
        zizmor --offline --no-progress .github/workflows
        bash .semgrep/run.sh
        gitleaks dir --redact --no-banner .
        reuse lint
        touch $out
      '';
}
