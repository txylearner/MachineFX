#!/usr/bin/env bash
# Ubuntu 22.04 服务器安装/更新脚本（针对 /srv/chatbot/app 布局）。
# 用法：把发布包解压到 /srv/chatbot/app，然后运行：
#   sudo bash /srv/chatbot/app/deploy/install.sh
set -euo pipefail

APP_DIR="/srv/chatbot/app"
DATA_DIR="/srv/chatbot/data"
BACKUP_DIR="/srv/chatbot/backups"
APP_USER="chatbot"
VENV="${APP_DIR}/backend/.venv"
ENV_FILE="${APP_DIR}/backend/.env"
export DEBIAN_FRONTEND=noninteractive

log() { printf '\n==> %s\n' "$*"; }
die() { printf '错误：%s\n' "$*" >&2; exit 1; }
append_env_if_missing() {
    local key="$1" value="$2"
    if ! grep -q "^${key}=" "${ENV_FILE}" 2>/dev/null; then
        printf '\n%s=%s\n' "${key}" "${value}" >> "${ENV_FILE}"
        echo "已向已有 .env 追加 ${key}"
    fi
}

[[ "${EUID}" -eq 0 ]] || die "请用 root 或 sudo 运行本脚本。"

RELEASE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[[ "${RELEASE_ROOT}" == "${APP_DIR}" ]] || \
    die "请先把发布包解压到 ${APP_DIR}，再在 ${APP_DIR} 下运行：sudo bash deploy/install.sh"
[[ -f "${APP_DIR}/frontend/dist/index.html" ]] || \
    die "缺少 frontend/dist/index.html：请在本地执行 npm run build 后重新打包上传。"

if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "22.04" ]]; then
        echo "提示：本脚本针对 Ubuntu 22.04 编写，当前系统为 ${PRETTY_NAME:-unknown}，继续安装。" >&2
    fi
fi

log "安装基础软件包"
apt-get update
apt-get install -y --no-install-recommends \
    ca-certificates curl gnupg software-properties-common \
    python3 python3-venv python3-pip sqlite3 openssl

log "检查 Python 3.12（Ubuntu 22.04 默认只有 Python 3.10）"
if ! command -v python3.12 >/dev/null 2>&1; then
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update
    apt-get install -y --no-install-recommends python3.12 python3.12-venv
fi
command -v python3.12 >/dev/null 2>&1 || die "Python 3.12 安装失败，请检查 deadsnakes PPA 是否可用。"

log "检查 Caddy（HTTPS 自动证书与反向代理）"
if ! command -v caddy >/dev/null 2>&1; then
    install -d -m 0755 /usr/share/keyrings /etc/apt/sources.list.d
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | \
        gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
        > /etc/apt/sources.list.d/caddy-stable.list
    chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
        /etc/apt/sources.list.d/caddy-stable.list
    apt-get update
    apt-get install -y --no-install-recommends caddy
fi
command -v caddy >/dev/null 2>&1 || die "Caddy 安装失败。"
echo "Caddy 版本：$(caddy version | awk '{print $1}')"

log "创建运行用户与数据目录"
if ! id -u "${APP_USER}" >/dev/null 2>&1; then
    useradd --system --home-dir /srv/chatbot --no-create-home --shell /usr/sbin/nologin "${APP_USER}"
fi
install -d -o "${APP_USER}" -g "${APP_USER}" -m 700 "${DATA_DIR}" "${BACKUP_DIR}"
install -d -o "${APP_USER}" -g "${APP_USER}" -m 755 "${APP_DIR}"

log "准备 .env"
if [[ ! -f "${ENV_FILE}" ]]; then
    install -o "${APP_USER}" -g "${APP_USER}" -m 600 "${APP_DIR}/deploy/env.production.example" "${ENV_FILE}"
    echo "已创建 ${ENV_FILE}（登录账号用下方 CLI 创建，不写入 .env）。"
else
    echo "保留已有的 ${ENV_FILE}（不覆盖）。"
fi

# 老版本服务器升级时，为已有 .env 补上新功能需要的默认项（不覆盖已有值）。
append_env_if_missing "CHATBOT_FILES_DIR" "${DATA_DIR}/files"
append_env_if_missing "CHATBOT_UPLOAD_MAX_BYTES" "10485760"
append_env_if_missing "CHATBOT_UPLOAD_MAX_CHARS" "12000"
append_env_if_missing "CHATBOT_MAX_ATTACHMENTS" "3"

# 本地 Ollama 为可选通道：升级旧 .env 时补齐默认值，不改变已有 CHATBOT_DEFAULT_PROVIDER。
append_env_if_missing "CHATBOT_OLLAMA_BASE_URL" "http://127.0.0.1:11434/v1"
append_env_if_missing "CHATBOT_OLLAMA_MODEL" "deepseek-r1:8b"
append_env_if_missing "CHATBOT_OLLAMA_TIMEOUT" "180"
append_env_if_missing "CHATBOT_OLLAMA_TOOL_MODE" "auto"

# 单账号登录门禁：升级旧 .env 时补齐默认值；不覆盖已有配置。
# 旧版本的 CHATBOT_ADMIN_TOKEN 已不再使用，可保留（无害）或按部署文档清理。
append_env_if_missing "CHATBOT_AUTH_COOKIE_SECURE" "true"
append_env_if_missing "CHATBOT_AUTH_IDLE_MINUTES" "720"
append_env_if_missing "CHATBOT_AUTH_MAX_AGE_DAYS" "7"
append_env_if_missing "CHATBOT_LOGIN_MAX_ATTEMPTS" "5"
append_env_if_missing "CHATBOT_LOGIN_WINDOW_SECONDS" "900"

# 让 chatbot 用户拥有代码、模板和虚拟环境；数据目录与备份目录已单独创建。
chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}"
chmod 600 "${ENV_FILE}"
chmod 755 "${APP_DIR}/deploy/"*.sh

log "安装 Python 依赖"
if [[ ! -x "${VENV}/bin/python" ]]; then
    runuser -u "${APP_USER}" -- env HOME=/tmp python3.12 -m venv "${VENV}"
fi
runuser -u "${APP_USER}" -- env HOME=/tmp PIP_NO_CACHE_DIR=1 "${VENV}/bin/pip" install --upgrade pip
runuser -u "${APP_USER}" -- env HOME=/tmp PIP_NO_CACHE_DIR=1 \
    "${VENV}/bin/pip" install -e "${APP_DIR}/backend"

log "安装 systemd 服务与备份定时器"
install -m 644 "${APP_DIR}/deploy/chatbot.service" /etc/systemd/system/chatbot.service
install -m 644 "${APP_DIR}/deploy/chatbot-backup.service" /etc/systemd/system/chatbot-backup.service
install -m 644 "${APP_DIR}/deploy/chatbot-backup.timer" /etc/systemd/system/chatbot-backup.timer
systemctl daemon-reload
systemctl enable chatbot
systemctl restart chatbot
sleep 2
if ! systemctl is-active --quiet chatbot; then
    echo "chatbot 启动失败，最近日志：" >&2
    journalctl -u chatbot -n 80 --no-pager >&2 || true
    die "请修复以上问题后重新运行 install.sh。"
fi
systemctl enable --now chatbot-backup.timer

log "检查登录账号"
ACCOUNT_STATUS="$(cd "${APP_DIR}/backend" && runuser -u "${APP_USER}" -- "${VENV}/bin/python" -m chatbot.cli.account status 2>/dev/null || true)"
if [[ "${ACCOUNT_STATUS}" == *"已初始化"* ]]; then
    echo "${ACCOUNT_STATUS}"
else
    echo "尚未创建唯一的登录账号。请立即运行（会提示隐藏输入密码，至少 12 位；无需重启服务）："
    echo "  cd ${APP_DIR}/backend && sudo -u ${APP_USER} .venv/bin/python -m chatbot.cli.account init"
fi

log "安装完成"
if ! grep -q "managed-by: chatbot-deploy" /etc/caddy/Caddyfile 2>/dev/null; then
    echo "Caddy 尚未配置，下一步运行：sudo bash ${APP_DIR}/deploy/configure-caddy.sh"
else
    echo "检测到已配置的 Caddyfile；升级不会自动修改它。"
    echo "如果旧配置仍包含 Basic Auth：请先确认应用登录账号已初始化且能登录，再运行："
    echo "  sudo bash ${APP_DIR}/deploy/configure-caddy.sh"
fi
echo "登录账号：首次部署用 account init；忘记密码用 account reset-password（会撤销全部登录会话）。"
echo "单账号门禁不提供公开注册，也没有 HTTP 注册接口。"
echo "服务状态：systemctl status chatbot --no-pager"
echo "服务日志：journalctl -u chatbot -f"
echo "健康检查：curl http://127.0.0.1:8000/health"
