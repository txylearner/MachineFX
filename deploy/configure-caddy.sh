#!/usr/bin/env bash
# 为 chatbot 生成 /etc/caddy/Caddyfile：域名 + 临时 Basic Auth + 反向代理。
# 用法：sudo bash /srv/chatbot/app/deploy/configure-caddy.sh
set -euo pipefail

APP_DIR="/srv/chatbot/app"
TEMPLATE="${APP_DIR}/deploy/Caddyfile"
TARGET="/etc/caddy/Caddyfile"

die() { printf '错误：%s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || die "请用 root 或 sudo 运行本脚本。"
command -v caddy >/dev/null 2>&1 || die "未找到 caddy，请先运行 deploy/install.sh。"
[[ -f "${TEMPLATE}" ]] || die "缺少模板：${TEMPLATE}"

echo "Caddy 版本：$(caddy version | awk '{print $1}')"
echo "提示：请先确保域名 A 记录已指向本服务器公网 IP，且 80/443 已放行。"

read -r -p "站点域名（例如 chat.example.com）: " DOMAIN
DOMAIN="${DOMAIN#http://}"
DOMAIN="${DOMAIN#https://}"
DOMAIN="${DOMAIN%/}"
[[ "${DOMAIN}" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] \
    || die "域名格式不正确：${DOMAIN}"

read -r -p "临时 Basic Auth 用户名 [lab]: " BASIC_USER
BASIC_USER="${BASIC_USER:-lab}"
[[ "${BASIC_USER}" =~ ^[A-Za-z0-9._-]+$ ]] || die "用户名只能包含字母、数字和 . _ -"

while true; do
    read -r -s -p "临时 Basic Auth 密码（至少 12 位）: " BASIC_PASSWORD; echo
    read -r -s -p "再输入一次密码: " CONFIRM; echo
    if [[ "${BASIC_PASSWORD}" != "${CONFIRM}" ]]; then
        echo "两次输入的密码不一致，请重试。"
        continue
    fi
    if (( ${#BASIC_PASSWORD} < 12 )); then
        echo "密码至少需要 12 位，请重试。"
        continue
    fi
    break
done

HASH="$(caddy hash-password --plaintext "${BASIC_PASSWORD}")"
[[ -n "${HASH}" ]] || die "生成密码哈希失败。"

if [[ -f "${TARGET}" ]]; then
    BACKUP="${TARGET}.bak.$(date +%Y%m%d%H%M%S)"
    cp -a "${TARGET}" "${BACKUP}"
    chmod 600 "${BACKUP}"
    echo "已备份旧配置到 ${BACKUP}"
fi

DOMAIN="${DOMAIN}" BASIC_USER="${BASIC_USER}" BASIC_HASH="${HASH}" \
    python3 - "${TEMPLATE}" "${TARGET}" <<'PY'
import os
import sys
from pathlib import Path

source = Path(sys.argv[1])
text = source.read_text(encoding="utf-8")
for placeholder, env_name in (
    ("__DOMAIN__", "DOMAIN"),
    ("__BASIC_USER__", "BASIC_USER"),
    ("__BASIC_HASH__", "BASIC_HASH"),
):
    text = text.replace(placeholder, os.environ[env_name])
if "__" in text and any(
    marker in text for marker in ("__DOMAIN__", "__BASIC_USER__", "__BASIC_HASH__")
):
    sys.exit("Caddyfile 模板中仍有未替换的占位符")
Path(sys.argv[2]).write_text(text, encoding="utf-8")
PY
chmod 644 "${TARGET}"

caddy validate --config "${TARGET}" --adapter caddyfile
systemctl enable caddy >/dev/null 2>&1 || true
systemctl reload caddy 2>/dev/null || systemctl restart caddy
sleep 1
if ! systemctl is-active --quiet caddy; then
    journalctl -u caddy -n 80 --no-pager >&2 || true
    die "Caddy 启动失败，请检查日志。"
fi

echo
echo "Caddy 已配置。首次 HTTPS 证书签发通常需要几十秒。"
echo "浏览器访问：https://${DOMAIN}（Basic Auth 用户名：${BASIC_USER}）"
echo "查看证书/代理日志：journalctl -u caddy -f"
