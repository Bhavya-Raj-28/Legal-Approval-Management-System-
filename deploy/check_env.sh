#!/usr/bin/env bash
# Validate production environment without starting the server or touching data.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  echo "FAIL: .env is missing (copy from .env.example)." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

fail=0
need() {
  local name="$1"
  if [[ -z "${!name:-}" ]]; then
    echo "FAIL: ${name} is not set."
    fail=1
  else
    echo "OK:   ${name} is set."
  fi
}

need CSCD_DATABASE_PATH
need CSCD_UPLOAD_FOLDER
need CSCD_PUBLIC_URL

if [[ -n "${CSCD_DATABASE_PATH:-}" ]]; then
  root_db="$(realpath -m "${ROOT}/legal_approvals.db")"
  cfg_db="$(realpath -m "${CSCD_DATABASE_PATH}")"
  if [[ "${cfg_db}" == "${root_db}" ]]; then
    echo "FAIL: CSCD_DATABASE_PATH must not be the project-root legal_approvals.db."
    fail=1
  else
    echo "OK:   CSCD_DATABASE_PATH is not the original project database."
  fi
  if [[ "${cfg_db,,}" == *onedrive* ]]; then
    echo "FAIL: CSCD_DATABASE_PATH must not be inside OneDrive."
    fail=1
  fi
fi

if [[ "${CSCD_COOKIE_SECURE:-}" =~ ^(yes|true|1)$ ]]; then
  echo "OK:   CSCD_COOKIE_SECURE is enabled."
else
  echo "WARN: CSCD_COOKIE_SECURE is not enabled (required behind HTTPS)."
fi

if [[ "${CSCD_TRUST_PROXY:-}" =~ ^(yes|true|1)$ ]]; then
  echo "OK:   CSCD_TRUST_PROXY is enabled."
else
  echo "WARN: CSCD_TRUST_PROXY is not enabled (recommended behind nginx)."
fi

if [[ "${CSCD_DISABLE_EMAIL:-}" =~ ^(yes|true|1)$ ]]; then
  echo "WARN: CSCD_DISABLE_EMAIL=yes — outbound mail is off."
elif [[ -z "${EMAIL:-}" || -z "${PASSWORD:-}" ]]; then
  echo "WARN: EMAIL/PASSWORD missing — mail will not send until configured."
else
  echo "OK:   SMTP credentials present."
fi

if [[ "${CSCD_ALLOW_SEED:-}" == "yes" ]]; then
  echo "FAIL: CSCD_ALLOW_SEED must not be yes in production."
  fail=1
fi

if [[ "${CSCD_EXPOSE_VERIFICATION_CODE:-}" =~ ^(yes|true|1)$ ]]; then
  echo "FAIL: CSCD_EXPOSE_VERIFICATION_CODE must not be enabled in production."
  fail=1
fi

if [[ $fail -ne 0 ]]; then
  echo "Environment check failed."
  exit 1
fi
echo "Environment check passed."
