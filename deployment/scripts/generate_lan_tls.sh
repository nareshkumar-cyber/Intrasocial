#!/usr/bin/env bash
set -euo pipefail

CERT_DIR="$(cd "$(dirname "$0")/../nginx" && pwd)/certs"
mkdir -p "$CERT_DIR"
HOST_NAME="${1:-intrasocial.local}"

openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout "$CERT_DIR/server.key" \
  -out "$CERT_DIR/server.crt" \
  -subj "/CN=${HOST_NAME}" \
  -addext "subjectAltName=DNS:${HOST_NAME},DNS:localhost,IP:127.0.0.1"

echo "Generated LAN TLS certificate at $CERT_DIR/server.crt and $CERT_DIR/server.key"
