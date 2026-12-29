#!/usr/bin/env bash
# Start CSCD under Gunicorn. Run from the repository root on the Linux host.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  echo "Missing .env — copy .env.example to .env and set production values." >&2
  exit 1
fi

# Load secrets / paths without exporting comments.
set -a
# shellcheck disable=SC1091
source .env
set +a

: "${CSCD_DATABASE_PATH:?CSCD_DATABASE_PATH must be set in .env}"
: "${CSCD_UPLOAD_FOLDER:?CSCD_UPLOAD_FOLDER must be set in .env}"

case "${CSCD_DATABASE_PATH}" in
  *legal_approvals.db)
    # Allow only when not the repo-root original file.
    if [[ "$(realpath -m "${CSCD_DATABASE_PATH}")" == "$(realpath -m "${ROOT}/legal_approvals.db")" ]]; then
      echo "Refusing to start: CSCD_DATABASE_PATH points at the project-root legal_approvals.db." >&2
      exit 1
    fi
    ;;
esac

mkdir -p "$(dirname "${CSCD_DATABASE_PATH}")" "${CSCD_UPLOAD_FOLDER}"
export PYTHONPATH="${ROOT}/server${PYTHONPATH:+:${PYTHONPATH}}"

exec gunicorn -c "${ROOT}/gunicorn.conf.py" wsgi:app
