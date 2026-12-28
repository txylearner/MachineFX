"""运行时供应商密钥存储：前端填写的 Key 只保存在服务端。

文件内容是明文 JSON，因此默认放在被 .gitignore 忽略的 provider_keys.json，
并以 0600 权限写入；任何 API 响应都不会返回它。若文件损坏或不可写，
明确抛出存储错误而不是静默吞掉。
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from ..core.config import LOCAL_PROVIDER_IDS, PROVIDER_IDS
from ..core.exceptions import StorageError


class FileProviderKeyStore:
    """把 provider_id -> api_key 持久化到 JSON 文件；读写都加锁。"""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._keys: dict[str, str] = {}
        self._load()

    @property
    def path(self) -> Path:
        return self._path

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StorageError(f"无法读取供应商密钥文件：{self._path}") from exc
        if not isinstance(raw, dict):
            raise StorageError(f"供应商密钥文件格式不合法：{self._path}")
        self._keys = {
            provider_id: value.strip()
            for provider_id, value in raw.items()
            if provider_id in PROVIDER_IDS
            and provider_id not in LOCAL_PROVIDER_IDS
            and isinstance(value, str)
            and value.strip()
        }

    def keys(self) -> dict[str, str]:
        """返回快照，调用方不能借此修改内部状态。"""
        with self._lock:
            return dict(self._keys)

    def set(self, provider_id: str, api_key: str) -> None:
        if provider_id not in PROVIDER_IDS:
            raise ValueError(f"未知供应商：{provider_id}")
        if provider_id in LOCAL_PROVIDER_IDS:
            raise ValueError(f"本地供应商无需 API Key：{provider_id}")
        clean = api_key.strip()
        if not clean:
            raise ValueError("API Key 不能为空")
        with self._lock:
            previous = self._keys.get(provider_id)
            self._keys[provider_id] = clean
            try:
                self._save_locked()
            except OSError as exc:
                if previous is None:
                    self._keys.pop(provider_id, None)
                else:
                    self._keys[provider_id] = previous
                raise StorageError("保存供应商密钥失败") from exc

    def delete(self, provider_id: str) -> None:
        with self._lock:
            if provider_id not in self._keys:
                return
            previous = self._keys.pop(provider_id)
            try:
                self._save_locked()
            except OSError as exc:
                self._keys[provider_id] = previous
                raise StorageError("清除供应商密钥失败") from exc

    def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self._path.with_name(self._path.name + ".tmp")
        payload = json.dumps(self._keys, ensure_ascii=False, indent=2, sort_keys=True)
        fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, self._path)
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass
