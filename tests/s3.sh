#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail

port=$((20000 + RANDOM % 20000))
endpoint=https://localhost:$port

# On macOS, awscrt leaves certificates to Apple's TLS, which only takes ones made for servers
certificate() {
  openssl req -x509 -newkey rsa:2048 -nodes -days 2 -config /dev/null "$@" 2>/dev/null
}
certificate -subj '/CN=Test CA' -addext 'basicConstraints=critical,CA:TRUE' \
  -addext 'keyUsage=critical,keyCertSign' -addext 'subjectKeyIdentifier=hash' \
  -keyout ca-key.pem -out ca.pem
certificate -subj '/CN=localhost' -CA ca.pem -CAkey ca-key.pem \
  -addext 'basicConstraints=critical,CA:FALSE' -addext 'keyUsage=critical,digitalSignature' \
  -addext 'extendedKeyUsage=serverAuth' -addext 'subjectAltName=DNS:localhost' \
  -addext 'subjectKeyIdentifier=hash' -addext 'authorityKeyIdentifier=keyid' \
  -keyout key.pem -out cert.pem

mkdir server sidecar
versitygw --port "localhost:$port" --cert "$PWD/cert.pem" --key "$PWD/key.pem" \
  --access "$AWS_ACCESS_KEY_ID" --secret "$AWS_SECRET_ACCESS_KEY" \
  posix --sidecar "$PWD/sidecar" "$PWD/server" >server.log 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
until (exec 3<>"/dev/tcp/localhost/$port") 2>/dev/null; do
  if ! kill -0 "$server" 2>/dev/null; then
    cat server.log >&2
    exit 1
  fi
  sleep 0.2
done

s3() {
  aws --endpoint-url "$endpoint" --cli-connect-timeout 10 s3 "$@"
}

aws configure set s3.addressing_style path
for _ in $(seq 60); do
  if SSL_CERT_FILE=$PWD/ca.pem s3 ls >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

mkdir tree
head -c 40000000 /dev/urandom >tree/large
echo small >tree/small

for client in classic crt; do
  echo "» $client"
  aws configure set s3.preferred_transfer_client "$client"

  SSL_CERT_FILE=$PWD/ca.pem s3 mb "s3://$client"
  if AWS_MAX_ATTEMPTS=1 s3 cp tree/small "s3://$client/untrusted" 2>error.txt; then
    echo "$client accepted a certificate it can't trust" >&2
    exit 1
  fi
  grep -iE 'certificate|TLS' error.txt

  (
    export SSL_CERT_FILE=$PWD/ca.pem
    s3 cp --no-progress tree/large "s3://$client/large"
    s3 cp --no-progress "s3://$client/large" large
    cmp tree/large large
    s3 sync --no-progress tree "s3://$client/tree"
    s3 sync --no-progress "s3://$client/tree" "copy-$client"
    diff -r tree "copy-$client"
    s3 ls --recursive "s3://$client" | grep -F tree/small
    s3 rm --recursive "s3://$client"
    s3 rb "s3://$client"
  )
done
