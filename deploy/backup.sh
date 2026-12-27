#!/usr/bin/env bash
# 备份 chat.db、运行时 Key 文件、上传/生成文件目录与生产 .env；由 systemd timer 每天执行。
# 备份里包含明文密钥，默认权限 600/700，请勿上传到公开位置。
set -euo pipefail

APP_DIR="${APP_DIR:-/srv/chatbot/app}"
DATA_DIR="${DATA_DIR:-/srv/chatbot/data}"
BACKUP_DIR="${BACKUP_DIR:-/srv/chatbot/backups}"
ENV_FILE="${APP_DIR}/backend/.env"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
umask 077

read_env() {
    local key="$1" fallback="$2" value
    value="$(sed -n "s/^${key}=//p" "${ENV_FILE}" 2>/dev/null | tail -n 1 || true)"
    value="${value%\"}"
    value="${value#\"}"
    if [[ -z "${value}" ]]; then printf '%s' "${fallback}"; else printf '%s' "${value}"; fi
}

DB_PATH="${CHATBOT_DB_PATH:-$(read_env CHATBOT_DB_PATH "${DATA_DIR}/chat.db")}"
KEYS_PATH="${CHATBOT_PROVIDER_KEYS_PATH:-$(read_env CHATBOT_PROVIDER_KEYS_PATH "${DATA_DIR}/provider_keys.json")}"
FILES_DIR="${CHATBOT_FILES_DIR:-$(read_env CHATBOT_FILES_DIR "${DATA_DIR}/files")}"
STAMP="$(date +%Y%m%d-%H%M%S)"
TARGET="${BACKUP_DIR}/${STAMP}"

install -d -m 700 "${BACKUP_DIR}"
install -d -m 700 "${TARGET}"

if [[ -f "${DB_PATH}" ]]; then
    command -v sqlite3 >/dev/null 2>&1 || { echo "未找到 sqlite3" >&2; exit 1; }
    sqlite3 "${DB_PATH}" ".timeout 5000" ".backup '${TARGET}/chat.db'"
    chmod 600 "${TARGET}/chat.db"
fi
if [[ -f "${KEYS_PATH}" ]]; then
    cp -p "${KEYS_PATH}" "${TARGET}/provider_keys.json"
    chmod 600 "${TARGET}/provider_keys.json"
fi
if [[ -f "${ENV_FILE}" ]]; then
    cp -p "${ENV_FILE}" "${TARGET}/backend.env"
    chmod 600 "${TARGET}/backend.env"
fi
if [[ -d "${FILES_DIR}" ]]; then
    tar -czf "${TARGET}/files.tar.gz" -C "$(dirname "${FILES_DIR}")" "$(basename "${FILES_DIR}")"
    chmod 600 "${TARGET}/files.tar.gz"
fi

find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d -mtime +"${RETENTION_DAYS}" \
    -exec rm -rf -- {} +

echo "backup complete: ${TARGET}"
