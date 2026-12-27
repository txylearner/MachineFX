#!/usr/bin/env python3
"""在本地构建前端并打包可上传的发布包。

用法（在仓库根目录）：
    python deploy/package_release.py
    python deploy/package_release.py --skip-build

产物：release/chatbot-release-<YYYYMMDD-HHMMSS>.tar.gz
归档根目录就是发布内容（backend/、frontend/dist/、deploy/ 等），
在服务器上解压到 /srv/chatbot/app 后执行 deploy/install.sh 即可。
不包含 .env、provider_keys.json、数据库、虚拟环境、node_modules 或 .git。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

EXCLUDED_PARTS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}
EXCLUDED_NAMES = {".env", "provider_keys.json"}
EXCLUDED_SUFFIXES = {".db", ".db-journal", ".db-wal", ".db-shm", ".sqlite", ".sqlite3", ".pyc"}


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(str(part) for part in cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True).stdout


def build_frontend(repo: Path) -> None:
    if os.name == "nt":
        command = ["cmd", "/c", "npm", "run", "build"]
    else:
        command = ["npm", "run", "build"]
    run(command, cwd=repo / "frontend")


def collect_files(repo: Path) -> set[Path]:
    files: set[Path] = set()
    for raw in git(repo, "ls-files", "-z").split(b"\0"):
        if not raw:
            continue
        relative = Path(os.fsdecode(raw))
        if any(part in EXCLUDED_PARTS for part in relative.parts):
            continue
        if relative.name in EXCLUDED_NAMES or relative.suffix in EXCLUDED_SUFFIXES:
            continue
        source = repo / relative
        if source.is_file():
            files.add(relative)
    dist = repo / "frontend" / "dist"
    for path in dist.rglob("*"):
        if path.is_file():
            files.add(path.relative_to(repo))
    return files


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="构建前端并打包服务器发布包")
    parser.add_argument("--skip-build", action="store_true", help="复用现有 frontend/dist")
    parser.add_argument("--allow-dirty", action="store_true", help="允许打包未提交的工作区改动")
    parser.add_argument("--output", type=Path, default=None, help="输出目录，默认 release/")
    args = parser.parse_args()

    repo = Path(__file__).resolve().parents[1]
    if shutil.which("git") is None:
        print("找不到 git，无法收集仓库文件。", file=sys.stderr)
        return 1

    status = git(repo, "status", "--porcelain").decode("utf-8", errors="replace")
    if status.strip() and not args.allow_dirty:
        print("工作区不干净，请先提交后再打包（或加 --allow-dirty）：")
        print(status)
        return 1

    if not args.skip_build:
        build_frontend(repo)

    dist = repo / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        print("缺少 frontend/dist/index.html；请先成功执行 npm run build。", file=sys.stderr)
        return 1

    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").decode("utf-8").strip()
    commit = git(repo, "rev-parse", "--short", "HEAD").decode("utf-8").strip()
    files = collect_files(repo)

    output_dir = (args.output or (repo / "release")).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = output_dir / f"chatbot-release-{stamp}.tar.gz"
    metadata = (
        f"commit={commit}\n"
        f"branch={branch}\n"
        f"built_at={datetime.now().isoformat(timespec='seconds')}\n"
        f"dirty={bool(status.strip())}\n"
    ).encode("utf-8")

    with tarfile.open(archive, "w:gz") as tar:
        for relative in sorted(files, key=lambda item: item.as_posix()):
            tar.add(repo / relative, arcname=relative.as_posix(), recursive=False)
        info = tarfile.TarInfo("RELEASE.txt")
        info.size = len(metadata)
        info.mode = 0o644
        info.mtime = int(time.time())
        tar.addfile(info, io.BytesIO(metadata))

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    print()
    print(f"发布包：{archive}")
    print(f"大小：{archive.stat().st_size / 1024:.1f} KiB，文件数：{len(files) + 1}")
    print(f"Commit：{commit}（{branch}）")
    print(f"SHA256：{digest}")
    print("下一步：把该文件上传到服务器，解压到 /srv/chatbot/app 后运行 deploy/install.sh。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
