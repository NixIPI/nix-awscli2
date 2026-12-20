#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail

aws=$(command -v aws)
share=${aws%/bin/aws}/share

COMP_LINE='aws s3 l' COMP_POINT=8 aws_completer | grep -x ls

bash --norc -euc "
  source '$share/bash-completion/completions/aws.bash'
  complete -p aws
" | grep -F aws_completer

zsh -f -c "
  fpath=('$share/zsh/site-functions' \$fpath)
  autoload -Uz compinit && compinit -u -d '$HOME/zcompdump'
  [[ \$_comps[aws] = _aws ]]
  source '$share/zsh/site-functions/_aws'
  complete -p aws 2>/dev/null || print -r -- \$_comps[aws]
" | grep -F aws
