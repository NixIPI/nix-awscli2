/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/

{
  version = "2.44.10";
  hash = "sha256-MTf4UXf7I4v2F8CjyVncCPBf/Ohd/gwxOKeGfCBvK3s=";
  previous = {
    version = "2.44.8";
    hash = "sha256-VsM7YK68gJ/LIIrzrgc5iC7BDrgLOJrsOqI4k5XG6BI=";
  };
  installers = {
    x86_64 = {
      hash = "sha256-Y8kGNVomOsJ12tK8gS4sImUoIldbcu5SHDdxprfBV2U=";
      signature = "sha256-hhXq7d6tPthuDERS+CA2k722w9sjXW9hFFbLiAnvu5w=";
    };
    aarch64 = {
      hash = "sha256-RpJ3zilLzc5F4D8HbATob/aLrwbJ30yCQLSzdge3FUs=";
      signature = "sha256-s+laMTALcgNT7RuL1w2kOLTIktDZdvNKLRPiQ3iwCZI=";
    };
  };
  awscrtTree = {
    version = "0.38.1";
    hash = "sha256-yHo4equltzUgOnmjngGcLtLNIq7xs8GmgW4pxffTFJA=";
  };
  libraries = {
    awscrt = {
      version = "0.38.1";
      url = "https://files.pythonhosted.org/packages/39/be/56e6646fe5e866b4df5b8d92ee35dc0cbc0888871c5755f86c33a91960ea/awscrt-0.38.1.tar.gz";
      hash = "sha256-Dc6/qnDPB5EzzSNSEZ49Bem4yh0WIXNs+1TAPz1f7w8=";
    };
    colorama = {
      version = "0.4.6";
      url = "https://files.pythonhosted.org/packages/d1/d6/3965ed04c63042e047cb6a3e6ed1a63a35087b6a609aa3a15ed8ac56c221/colorama-0.4.6-py2.py3-none-any.whl";
      hash = "sha256-Tx2ZkfWswMoRn51ENiC3f51rM3A+UQEcFrr1evsoX8Y=";
    };
    distro = {
      version = "1.8.0";
      url = "https://files.pythonhosted.org/packages/f4/2c/c90a3adaf0ddb70afe193f5ebfb539612af57cffe677c3126be533df3098/distro-1.8.0-py3-none-any.whl";
      hash = "sha256-mVIso+NlysUntEveAz9kxpRdkOufdpcDyq7FKwm70/8=";
    };
    docutils = {
      version = "0.19";
      url = "https://files.pythonhosted.org/packages/93/69/e391bd51bc08ed9141ecd899a0ddb61ab6465309f1eb470905c0c8868081/docutils-0.19-py3-none-any.whl";
      hash = "sha256-Xh3k2En+4CxjsECko/1Wf0qxBN79ilUR+7wkqKAX77w=";
    };
    jmespath = {
      version = "1.0.1";
      url = "https://files.pythonhosted.org/packages/31/b4/b9b800c45527aadd64d5b442f9b932b00648617eb5d63d2c7a6587b7cafc/jmespath-1.0.1-py3-none-any.whl";
      hash = "sha256-AuLkzHG1vKuIMy7r+QdRkZDdnm6CEH+n+DsQA6YlKYA=";
    };
    prompt-toolkit = {
      version = "3.0.51";
      url = "https://files.pythonhosted.org/packages/ce/4f/5249960887b1fbe561d9ff265496d170b55a735b76724f10ef19f9e40716/prompt_toolkit-3.0.51-py3-none-any.whl";
      hash = "sha256-UnQpEf3oTi1CPi+aTPHefXrE5RlY9kjZVA4PuNsHewc=";
    };
    python-dateutil = {
      version = "2.9.0";
      url = "https://files.pythonhosted.org/packages/13/7f/98d6f9ca8b731506c85785bbb8806c01f5966a4df6d68c0d1cf3b16967e1/python_dateutil-2.9.0-py2.py3-none-any.whl";
      hash = "sha256-y/Lx2l5gg6wvv9TaOaJfNDEiMBEEQPQkoUx1WLuF2C4=";
    };
    ruamel-yaml = {
      version = "0.19.1";
      url = "https://files.pythonhosted.org/packages/b8/0c/51f6841f1d84f404f92463fc2b1ba0da357ca1e3db6b7fbda26956c3b82a/ruamel_yaml-0.19.1-py3-none-any.whl";
      hash = "sha256-J1kpV/7fbgti8oHpbv/SgEM0Xg5mAB+XaDqppAxmfJM=";
    };
    ruamel-yaml-clib = {
      version = "0.2.15";
      url = "https://files.pythonhosted.org/packages/ea/97/60fda20e2fb54b83a61ae14648b0817c8f5d84a3821e40bfbdae1437026a/ruamel_yaml_clib-0.2.15.tar.gz";
      hash = "sha256-RuTMjEPvapSIX3JRIJTkghFKinBtPFVaNO1LDSAgBgA=";
    };
    six = {
      version = "1.17.0";
      url = "https://files.pythonhosted.org/packages/b7/ce/149a00dd41f10bc29e5921b496af8b574d8413afcd5e30dfa0ed46c2cc5e/six-1.17.0-py2.py3-none-any.whl";
      hash = "sha256-RyHzke2QVB/drKtaz5R6oNPcfSey4ejtor6JcFhsMnQ=";
    };
    urllib3 = {
      version = "2.6.3";
      url = "https://files.pythonhosted.org/packages/39/08/aaaad47bc4e9dc8c725e68f9d04865dbcb2052843ff09c97b08904852d84/urllib3-2.6.3-py3-none-any.whl";
      hash = "sha256-vycjI+VT37LofZv9IlynsPRnuRnXu9NVQ20/03ywrNQ=";
    };
    wcwidth = {
      version = "0.2.14";
      url = "https://files.pythonhosted.org/packages/af/b5/123f13c975e9f27ab9c0770f514345bd406d0e8d3b7a0723af9d43f710af/wcwidth-0.2.14-py2.py3-none-any.whl";
      hash = "sha256-p7tWDIruMPmVfl+YlYBe3SBgLy1/cgGG39kG6CtJguE=";
    };
  };
  build = {
    flit-core = {
      version = "3.12.0";
      url = "https://files.pythonhosted.org/packages/f2/65/b6ba90634c984a4fcc02c7e3afe523fef500c4980fec67cc27536ee50acf/flit_core-3.12.0-py3-none-any.whl";
      hash = "sha256-56AwQGnqiVFy48e7cDKS6ZLF0VVd0SM6t7ViG1tp5iw=";
    };
  };
  test = {
    localstub = {
      version = "0.0.3";
      url = "https://files.pythonhosted.org/packages/f9/a0/2cbe699e7d33ffd007c15067ce6e01a6f65ccfd9050894bf2dabd61c2fec/localstub-0.0.3-py3-none-any.whl";
      hash = "sha256-Ysf/iTCnPQE8Kh3OGfvbXnVHxQkVwEOv2aGRvLHUkWo=";
    };
  };
}
