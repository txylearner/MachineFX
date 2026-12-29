"""单账号门禁的管理命令：创建账号、重置密码、查看状态（不入库、不暴露 HTTP）。

用法（在 `backend` 目录下执行，确保读取到该目录的 `.env`）：
    python -m chatbot.cli.account init [--username admin]
    python -m chatbot.cli.account reset-password
    python -m chatbot.cli.account status

生产环境示例（在 /srv/chatbot/app/backend 下以 chatbot 用户运行）：
    sudo -u chatbot .venv/bin/python -m chatbot.cli.account init

密码只通过隐藏输入读取，不接收命令行参数，避免进入 shell 历史和进程列表。
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence

from ..core.config import get_settings
from ..core.exceptions import PasswordPolicyError
from ..repositories.auth_repository import SQLiteAuthRepository
from ..services.auth_service import (
    MIN_PASSWORD_LENGTH,
    AccountSetupError,
    AuthService,
)

DEFAULT_USERNAME = "admin"


def _prompt_new_password() -> str:
    """两次隐藏输入；非交互终端直接拒绝，避免把密码写进脚本或日志。"""
    if not sys.stdin.isatty():
        raise AccountSetupError("请在交互式终端中运行该命令（需要隐藏输入密码）")
    first = getpass.getpass(f"设置登录密码（至少 {MIN_PASSWORD_LENGTH} 位）: ")
    second = getpass.getpass("再输入一次密码: ")
    if first != second:
        raise AccountSetupError("两次输入的密码不一致")
    return first


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m chatbot.cli.account",
        description="MachineFX 单账号门禁管理（不提供公开注册）",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    init_parser = sub.add_parser("init", help="创建唯一登录账号（已有账号时报错）")
    init_parser.add_argument(
        "--username",
        default=None,
        help=f"登录名（1–32 位字母/数字/. _ -；不传时交互输入，默认 {DEFAULT_USERNAME}）",
    )
    sub.add_parser("reset-password", help="重置已有账号密码，并撤销全部登录会话")
    sub.add_parser("status", help="查看账号是否已初始化（不显示密码）")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    service = AuthService(SQLiteAuthRepository(settings.db_path), settings)
    try:
        if args.command == "status":
            username = service.get_username()
            if username:
                print(f"已初始化登录账号：{username}")
            else:
                print("尚未初始化登录账号")
            return 0
        if args.command == "init":
            username = args.username
            if username is None:
                entered = input(f"登录名 [{DEFAULT_USERNAME}]: ").strip()
                username = entered or DEFAULT_USERNAME
            password = _prompt_new_password()
            created = service.initialize_account(username, password)
            print(f"已创建唯一登录账号：{created}")
            print("无需重启服务；请通过 HTTPS 访问站点并用该账号登录。")
            return 0
        if args.command == "reset-password":
            password = _prompt_new_password()
            username = service.reset_password(password)
            print(f"已重置账号 {username} 的密码，并撤销全部登录会话。")
            return 0
    except (AccountSetupError, PasswordPolicyError) as exc:
        message = exc.message if isinstance(exc, PasswordPolicyError) else str(exc)
        print(f"错误：{message}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\n已取消。", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":  # pragma: no cover - 由 python -m 调用
    raise SystemExit(main())
