#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail

aws --version
aws s3 help >help.txt
grep -q 'high-level' help.txt
aws ec2 run-instances --generate-cli-skeleton >skeleton.json
grep -q '"InstanceType"' skeleton.json

aws configure set region eu-west-1 --profile test
region=$(aws configure get region --profile test)
[ "$region" = eu-west-1 ]

aws s3 presign s3://example-bucket/key | grep -F X-Amz-Algorithm=AWS4-HMAC-SHA256
aws s3 presign s3://arn:aws:s3::123456789012:accesspoint/mfzwi23gnjvgw.mrap/key \
  | grep -F X-Amz-Algorithm=AWS4-ECDSA-P256-SHA256
