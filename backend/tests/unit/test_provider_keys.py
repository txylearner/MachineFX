"""服务端文件密钥存储的纯逻辑测试（离线）。"""

from __future__ import annotations

import json
import os
import stat

import pytest

from chatbot.core.config import Settings
from chatbot.core.exceptions import StorageError
from chatbot.llm.key_store import FileProviderKeyStore


def test_set_persists_reloads_and_delete_persists(tmp_path) -> None:
    path = tmp_path / "provider_keys.json"
    store = FileProviderKeyStore(path)
    assert store.keys() == {}

    store.set("kimi", "  sk-kimi  ")
    store.set("glm", "sk-glm")

    assert store.keys() == {"kimi": "sk-kimi", "glm": "sk-glm"}
    assert FileProviderKeyStore(path).keys() == {"kimi": "sk-kimi", "glm": "sk-glm"}

    reloaded = FileProviderKeyStore(path)
    reloaded.delete("kimi")
    assert FileProviderKeyStore(path).keys() == {"glm": "sk-glm"}
    assert json.loads(path.read_text(encoding="utf-8")) == {"glm": "sk-glm"}


def test_unknown_provider_empty_key_and_snapshot_are_safe(tmp_path) -> None:
    path = tmp_path / "provider_keys.json"
    store = FileProviderKeyStore(path)

    with pytest.raises(ValueError):
        store.set("openai", "sk-x")
    with pytest.raises(ValueError):
        store.set("kimi", "   ")
    assert not path.exists()

    store.set("deepseek", "sk-deepseek")
    snapshot = store.keys()
    snapshot["deepseek"] = "changed"
    snapshot["kimi"] = "sk-injected"
    assert store.keys() == {"deepseek": "sk-deepseek"}


def test_unknown_entries_in_file_are_ignored(tmp_path) -> None:
    path = tmp_path / "provider_keys.json"
    path.write_text(
        json.dumps(
            {"kimi": "sk-kimi", "unknown": "x", "glm": 3, "ollama": "sk-local"}
        ),
        encoding="utf-8",
    )

    assert FileProviderKeyStore(path).keys() == {"kimi": "sk-kimi"}


def test_local_provider_key_is_rejected_and_ignored(tmp_path) -> None:
    path = tmp_path / "provider_keys.json"
    store = FileProviderKeyStore(path)

    with pytest.raises(ValueError, match="本地供应商无需 API Key"):
        store.set("ollama", "sk-should-not-store")
    assert not path.exists()
    assert store.keys() == {}


def test_corrupted_file_fails_loudly(tmp_path) -> None:
    path = tmp_path / "provider_keys.json"
    path.write_text("{not-json", encoding="utf-8")

    with pytest.raises(StorageError):
        FileProviderKeyStore(path)


def test_file_permissions_are_owner_only_on_posix(tmp_path) -> None:
    path = tmp_path / "provider_keys.json"
    FileProviderKeyStore(path).set("qwen", "sk-qwen")
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_agent_search_uses_runtime_deepseek_override() -> None:
    from chatbot.services.agent_service import AgentService

    settings = Settings(api_key=None, _env_file=None)
    service = AgentService(
        object(),  # type: ignore[arg-type]
        settings,
        provider_keys={"deepseek": "sk-runtime-deepseek"},
    )

    search = service._default_search()

    assert search._api_key == "sk-runtime-deepseek"
