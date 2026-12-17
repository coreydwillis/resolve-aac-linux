#!/usr/bin/env bash
set -euo pipefail

REPO_RAW_BASE="${RESOLVE_AAC_RAW_BASE:-https://raw.githubusercontent.com/coreydwillis/resolve-aac-linux/main}"
BIN_DIR="${HOME}/.local/bin"
DATA_DIR="${XDG_DATA_HOME:-${HOME}/.local/share}/resolve-aac"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"

mkdir -p "${BIN_DIR}" "${DATA_DIR}"

if [[ -n "${SCRIPT_DIR}" && -f "${SCRIPT_DIR}/resolve_aac.py" && -f "${SCRIPT_DIR}/sources.json" ]]; then
    echo "Installing resolve-aac from local directory: ${SCRIPT_DIR}"
    install -m 0755 "${SCRIPT_DIR}/resolve_aac.py" "${BIN_DIR}/resolve-aac"
    install -m 0644 "${SCRIPT_DIR}/sources.json" "${DATA_DIR}/sources.json"
else
    if ! command -v curl >/dev/null 2>&1; then
        echo "ERROR: curl is required for remote installation." >&2
        exit 1
    fi
    echo "Downloading resolve-aac from ${REPO_RAW_BASE}..."
    tmp_dir="$(mktemp -d)"
    trap 'rm -rf "${tmp_dir}"' EXIT
    curl -fsSL "${REPO_RAW_BASE}/resolve_aac.py" -o "${tmp_dir}/resolve-aac"
    curl -fsSL "${REPO_RAW_BASE}/sources.json" -o "${tmp_dir}/sources.json"
    install -m 0755 "${tmp_dir}/resolve-aac" "${BIN_DIR}/resolve-aac"
    install -m 0644 "${tmp_dir}/sources.json" "${DATA_DIR}/sources.json"
fi

echo "Installed: ${BIN_DIR}/resolve-aac"
echo "Manifest:  ${DATA_DIR}/sources.json"

case ":${PATH}:" in
    *":${BIN_DIR}:"*)
        echo "Ready. Run: resolve-aac doctor"
        ;;
    *)
        echo ""
        echo "Note: ${BIN_DIR} is not currently in your PATH."
        echo "Add this line to ~/.bashrc or ~/.zshrc, then open a new terminal:"
        echo "  export PATH=\"\${HOME}/.local/bin:\${PATH}\""
        ;;
esac
