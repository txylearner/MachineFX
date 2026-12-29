#!/usr/bin/env bash
# 为 chatbot 生成 /etc/caddy/Caddyfile：域名 + HTTPS 自动证书 + 反向代理。
# 登录门禁由应用自身提供；本脚本不再配置 Basic Auth。
# 用法：sudo bash /srv/chatbot/app/deploy/configure-caddy.sh [域名]
set -euo pipefail

APP_DIR="/srv/chatbot/app"
TEMPLATE="${APP_DIR}/deploy/Caddyfile"
TARGET="/etc/caddy/Caddyfile"

die() { printf '错误：%s\n' "$*" >&2; exit 1; }
restore_previous() {
    if [[ -n "${BACKUP:-}" && -f "${BACKUP}" ]]; then
        cp -a "${BACKUP}" "${TARGET}"
        chmod 644 "${TARGET}"
        systemctl reload caddy 2>/dev/null || systemctl restart caddy 2>/dev/null || true
        echo "已恢复旧 Caddyfile：${BACKUP}" >&2
    fi
}

[[ "${EUID}" -eq 0 ]] || die "请用 root 或 sudo 运行本脚本。"
command -v caddy >/dev/null 2>&1 || die "未找到 caddy，请先运行 deploy/install.sh。"
[[ -f "${TEMPLATE}" ]] || die "缺少模板：${TEMPLATE}"
[[ "$#" -le 1 ]] || die "用法：$0 [域名]"

echo "Caddy 版本：$(caddy version | awk '{print $1}')"
echo "提示：请先确保域名 A 记录已指向本服务器公网 IP，且 80/443 已放行。"

DOMAIN="${1:-}"
if [[ -z "${DOMAIN}" ]]; then
    read -r -p "站点域名（例如 chat.example.com）: " DOMAIN
fi
DOMAIN="${DOMAIN#http://}"
DOMAIN="${DOMAIN#https://}"
DOMAIN="${DOMAIN%/}"
[[ "${DOMAIN}" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] \
    || die "域名格式不正确：${DOMAIN}"

# 先写入临时文件并校验，避免无效配置覆盖线上正在工作的 Caddyfile。
NEW_CONFIG="$(mktemp)"
trap 'rm -f "${NEW_CONFIG}"' EXIT
DOMAIN="${DOMAIN}" python3 - "${TEMPLATE}" "${NEW_CONFIG}" <<'PY'
import os
import sys
from pathlib import Path

source = Path(sys.argv[1])
text = source.read_text(encoding="utf-8")
text = text.replace("__DOMAIN__", os.environ["DOMAIN"])
if "__DOMAIN__" in text:
    sys.exit("Caddyfile 模板中仍有未替换的占位符")
Path(sys.argv[2]).write_text(text, encoding="utf-8")
PY

caddy validate --config "${NEW_CONFIG}" --adapter caddyfile

BACKUP=""
if [[ -f "${TARGET}" ]]; then
    BACKUP="${TARGET}.bak.$(date +%Y%m%d%H%M%S)"
    cp -a "${TARGET}" "${BACKUP}"
    chmod 600 "${BACKUP}"
    echo "已备份旧配置到 ${BACKUP}（旧配置可能含 Basic Auth 哈希，请妥善保管）。"
fi

install -m 644 "${NEW_CONFIG}" "${TARGET}"
systemctl enable caddy >/dev/null 2>&1 || true
if ! systemctl reload caddy 2>/dev/null; then
    if ! systemctl restart caddy; then
        restore_previous
        die "Caddy 重载/重启失败，请检查 journalctl -u caddy。"
    fi
fi
sleep 1
if ! systemctl is-active --quiet caddy; then
    journalctl -u caddy -n 80 --no-pager >&2 || true
    restore_previous
    die "Caddy 启动失败，已尝试恢复旧配置，请检查日志。"
fi

echo
echo "Caddy 已配置（HTTPS + 反向代理；不再启用 Basic Auth）。"
echo "首次 HTTPS 证书签发通常需要几十秒。"
echo "浏览器访问：https://${DOMAIN}（使用应用内登录账号；不开放注册）"
if [[ -n "${BACKUP}" ]]; then
    echo "旧配置备份：${BACKUP}（确认稳定后可删除）"
fi
echo "尚未初始化登录账号时运行："
echo "  cd ${APP_DIR}/backend && sudo -u chatbot .venv/bin/python -m chatbot.cli.account init"
echo "查看证书/代理日志：journalctl -u caddy -f"
