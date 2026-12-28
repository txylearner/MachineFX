"""MachineFX 本机单请求性能采样。

用途：在隔离数据库上启动本地服务后，用真实模型与搜索接口采样首字延迟、
流式总耗时、Agent 搜索耗时和 Agent 生成 PPT 耗时；不读取 .env、不打印 Key。

这不是压力测试：不验证并发、长时间稳定性或 2Mbps 公网带宽，只提供可复现的
单请求观测值，结果受本机网络、上游模型与搜索服务影响。

用法（先启动服务；建议用隔离数据库）：
    python scripts/benchmark_performance.py --warmup
    python scripts/benchmark_performance.py --warmup --json perf.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

STREAM_PROMPT = "请用三句话解释 SQLite 的 WAL 模式，以及它为什么能提升并发读性能。不要使用列表。"
SEARCH_PROMPT = (
    "必须调用 search_web 工具且只调用一次，查询词为“2026 年 AI 编程助手发展趋势”，count=3；"
    "不要调用其他工具。根据结果用不超过 80 字概括，并在末尾说明依据。"
)
PPT_PROMPT = (
    "不要调用 search_web。只调用一次 create_pptx 工具，生成 3 页《性能测试演示》PPT："
    "第 1 页为封面（标题“性能测试演示”，无要点），第 2 页标题“核心指标”（3 条要点），"
    "第 3 页标题“总结”（2 条要点）。生成后只回复文件名，不要调用其他工具。"
)
WARMUP_PROMPT = "只回复：ok"


def positive_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("必须是非负整数")
    return number


def summarize(values: list[float]) -> dict[str, float | int]:
    """返回毫秒统计；空列表用 n=0 表示没有有效样本。"""
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "median_ms": round(statistics.median(values), 1),
        "min_ms": round(min(values), 1),
        "max_ms": round(max(values), 1),
        "mean_ms": round(statistics.fmean(values), 1),
    }


def fmt_duration(ms: float) -> str:
    if ms < 1000:
        return f"{ms:.0f} ms"
    return f"{ms / 1000:.2f} s"


def fmt_stat(stats: dict[str, float | int], *, with_median: bool = True) -> str:
    if not stats.get("n"):
        return "—"
    low, high = fmt_duration(float(stats["min_ms"])), fmt_duration(float(stats["max_ms"]))
    if not with_median:
        return f"{low}–{high}"
    return f"{fmt_duration(float(stats['median_ms']))}（{low}–{high}）"


def providers_report(client: httpx.Client) -> list[dict[str, Any]]:
    response = client.get("/api/providers")
    response.raise_for_status()
    payload = response.json()
    return [
        {
            "id": item.get("id"),
            "model": item.get("model"),
            "available": bool(item.get("available")),
            "key_source": item.get("key_source"),
        }
        for item in payload.get("providers", [])
    ]


def bench_health(client: httpx.Client, runs: int) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for _ in range(runs):
        started = time.perf_counter()
        response = client.get("/api/health")
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.raise_for_status()
        samples.append({"total_ms": round(elapsed_ms, 2), "status": response.status_code})
    return samples


def bench_stream(client: httpx.Client, runs: int) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for _ in range(runs):
        session_id = f"bench-stream-{uuid.uuid4().hex[:10]}"
        started = time.perf_counter()
        first_ms: float | None = None
        bytes_received = 0
        chunks = 0
        with client.stream(
            "POST",
            "/api/chat/stream",
            json={"session_id": session_id, "message": STREAM_PROMPT},
        ) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if not chunk:
                    continue
                chunks += 1
                bytes_received += len(chunk)
                if first_ms is None:
                    first_ms = (time.perf_counter() - started) * 1000
        total_ms = (time.perf_counter() - started) * 1000
        samples.append(
            {
                "first_token_ms": None if first_ms is None else round(first_ms, 2),
                "total_ms": round(total_ms, 2),
                "chunks": chunks,
                "bytes": bytes_received,
            }
        )
    return samples


def run_agent(client: httpx.Client, prompt: str, prefix: str) -> dict[str, Any]:
    session_id = f"{prefix}-{uuid.uuid4().hex[:10]}"
    started = time.perf_counter()
    response = client.post(
        "/api/agent",
        json={"session_id": session_id, "message": prompt},
    )
    total_ms = (time.perf_counter() - started) * 1000
    response.raise_for_status()
    payload = response.json()
    return {
        "session_id": session_id,
        "total_ms": round(total_ms, 2),
        "server_elapsed_ms": payload.get("elapsed_ms"),
        "steps": len(payload.get("steps") or []),
        "sources": len(payload.get("sources") or []),
        "files": [
            {"name": item.get("name"), "size": item.get("size"), "url": item.get("download_url")}
            for item in (payload.get("files") or [])
        ],
    }


def bench_agent_search(client: httpx.Client, runs: int) -> list[dict[str, Any]]:
    return [run_agent(client, SEARCH_PROMPT, "bench-search") for _ in range(runs)]


def bench_agent_files(client: httpx.Client, runs: int) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for _ in range(runs):
        record = run_agent(client, PPT_PROMPT, "bench-ppt")
        if record["files"]:
            url = record["files"][0]["url"]
            started = time.perf_counter()
            response = client.get(url)
            record["download_ms"] = round((time.perf_counter() - started) * 1000, 2)
            record["download_status"] = response.status_code
            record["download_bytes"] = len(response.content)
            response.raise_for_status()
        else:
            record["download_ms"] = None
            record["download_status"] = None
            record["download_bytes"] = 0
        samples.append(record)
    return samples


def build_report(
    args: argparse.Namespace,
    providers: list[dict[str, Any]],
    health: list[dict[str, Any]],
    streams: list[dict[str, Any]],
    searches: list[dict[str, Any]],
    files: list[dict[str, Any]],
) -> dict[str, Any]:
    stream_valid = [item for item in streams if item["first_token_ms"] is not None]
    search_valid = [item for item in searches if item["steps"] >= 1 and item["sources"] >= 1]
    file_valid = [item for item in files if item["files"]]
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "base_url": args.base_url,
        "method": {
            "warmup": args.warmup,
            "health_runs": args.health_runs,
            "stream_runs": args.stream_runs,
            "agent_search_runs": args.search_runs,
            "agent_file_runs": args.file_runs,
            "note": "本机回环单请求采样；真实模型/搜索；非并发压测",
        },
        "provider_availability": providers,
        "health": {"samples": health, "summary": summarize([x["total_ms"] for x in health])},
        "stream": {
            "samples": streams,
            "first_token": summarize([x["first_token_ms"] for x in stream_valid]),
            "total": summarize([x["total_ms"] for x in stream_valid]),
        },
        "agent_search": {
            "samples": searches,
            "valid": len(search_valid),
            "total": summarize([x["total_ms"] for x in search_valid]),
            "server_elapsed": summarize(
                [float(x["server_elapsed_ms"]) for x in search_valid if x["server_elapsed_ms"]]
            ),
        },
        "agent_ppt": {
            "samples": files,
            "valid": len(file_valid),
            "total": summarize([x["total_ms"] for x in file_valid]),
            "server_elapsed": summarize(
                [float(x["server_elapsed_ms"]) for x in file_valid if x["server_elapsed_ms"]]
            ),
            "download": summarize(
                [x["download_ms"] for x in file_valid if x["download_ms"] is not None]
            ),
        },
    }


def print_report(report: dict[str, Any], args: argparse.Namespace) -> None:
    providers = report["provider_availability"]
    provider_text = "，".join(
        f"{item['id']}={'可用' if item['available'] else '未配置'}" for item in providers
    )
    print("## MachineFX 本机单请求性能采样")
    print()
    print(f"- 时间：{report['generated_at']}")
    print(f"- 服务地址：{report['base_url']}（本机回环）")
    print(f"- 供应商：{provider_text or '未读取到'}")
    print(f"- 预热调用：{'是（不计入样本）' if args.warmup else '否'}")
    print("- 说明：真实模型/搜索；仅单请求；未做并发、长时间稳定性与 2Mbps 公网测试。")
    print()
    health = report["health"]["summary"]
    stream_total = report["stream"]["total"]
    stream_first = report["stream"]["first_token"]
    search = report["agent_search"]
    ppt = report["agent_ppt"]
    print("| 场景 | 有效样本 | 首字延迟 中位数（范围） | 总耗时 中位数（范围） | 备注 |")
    print("| --- | --- | --- | --- | --- |")
    print(f"| GET /api/health | {health.get('n', 0)} | — | {fmt_stat(health)} | 本地回环 |")
    print(
        f"| POST /api/chat/stream | {stream_total.get('n', 0)}/{args.stream_runs} | "
        f"{fmt_stat(stream_first)} | {fmt_stat(stream_total)} | 首字=客户端读到第一块非空字节 |"
    )
    search_total = search["total"]
    search_note = (
        f"steps/sources 有效 {search['valid']}/{args.search_runs}；"
        f"服务端 elapsed 中位数 {fmt_stat(search['server_elapsed'])}"
    )
    print(
        f"| POST /api/agent（搜索） | {search_total.get('n', 0)}/{args.search_runs} "
        f"| — | {fmt_stat(search_total)} | {search_note} |"
    )
    ppt_total = ppt["total"]
    ppt_note = (
        f"files 有效 {ppt['valid']}/{args.file_runs}；"
        f"服务端 elapsed 中位数 {fmt_stat(ppt['server_elapsed'])}；"
        f"下载中位数 {fmt_stat(ppt['download'], with_median=True)}"
    )
    print(
        f"| POST /api/agent（生成 PPT） | {ppt_total.get('n', 0)}/{args.file_runs} "
        f"| — | {fmt_stat(ppt_total)} | {ppt_note} |"
    )
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="MachineFX 本机单请求性能采样")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="本机服务地址")
    parser.add_argument("--health-runs", type=positive_int, default=20)
    parser.add_argument("--stream-runs", type=positive_int, default=5)
    parser.add_argument("--search-runs", type=positive_int, default=3)
    parser.add_argument("--file-runs", type=positive_int, default=2)
    parser.add_argument("--timeout", type=float, default=180.0, help="单请求超时秒数")
    parser.add_argument("--warmup", action="store_true", help="先发一次不计入的流式预热")
    parser.add_argument("--json", type=Path, default=None, help="把原始样本与汇总写到 JSON 文件")
    args = parser.parse_args()
    if args.stream_runs < 1:
        parser.error("--stream-runs 必须至少为 1")
    if args.health_runs < 1:
        parser.error("--health-runs 必须至少为 1")
    base_url = args.base_url.rstrip("/")
    try:
        with httpx.Client(base_url=base_url, timeout=httpx.Timeout(args.timeout)) as client:
            health = bench_health(client, args.health_runs)
            providers = providers_report(client)
            if args.warmup:
                warmup_session = f"bench-warmup-{uuid.uuid4().hex[:8]}"
                with client.stream(
                    "POST",
                    "/api/chat/stream",
                    json={"session_id": warmup_session, "message": WARMUP_PROMPT},
                ) as response:
                    response.raise_for_status()
                    for _ in response.iter_bytes():
                        pass
            streams = bench_stream(client, args.stream_runs)
            searches = bench_agent_search(client, args.search_runs)
            files = bench_agent_files(client, args.file_runs)
    except httpx.HTTPError as exc:
        print(f"请求失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        print("请确认服务已启动、网络与模型 Key 可用；详细错误可查看服务端日志。", file=sys.stderr)
        return 1

    report = build_report(args, providers, health, streams, searches, files)
    print_report(report, args)
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"原始样本已写入：{args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
