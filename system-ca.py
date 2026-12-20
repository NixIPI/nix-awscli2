# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

# ruff: noqa: F821
for path in (
    os.environ.get("NIX_SSL_CERT_FILE"),
    os.environ.get("SSL_CERT_FILE"),
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/cert.pem",
):
    if path and os.path.isfile(path):
        DEFAULT_CA_BUNDLE = path
        break


def where():
    return DEFAULT_CA_BUNDLE
