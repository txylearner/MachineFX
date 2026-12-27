"""上传附件、下载产物与 Agent 文件工具接口的离线链路测试。"""

from __future__ import annotations

import io
import json

from docx import Document
from pptx import Presentation

from tests.harness import completion, message, tool_call


def _upload(client, filename: str, data: bytes, content_type: str = "application/octet-stream"):
    return client.post("/files", files={"file": (filename, data, content_type)})


def test_upload_txt_download_and_invalid_files(api) -> None:
    uploaded = _upload(api, "说明.txt", "奶蛙项目说明".encode("utf-8"), "text/plain")

    assert uploaded.status_code == 200
    meta = uploaded.json()
    assert meta["kind"] == "upload"
    assert meta["name"] == "说明.txt"
    assert meta["size"] == len("奶蛙项目说明".encode("utf-8"))
    assert meta["download_url"] == f"/api/files/{meta['id']}/download"

    downloaded = api.get(meta["download_url"])
    assert downloaded.status_code == 200
    assert downloaded.content == "奶蛙项目说明".encode("utf-8")

    assert _upload(api, "bad.exe", b"MZ", "application/octet-stream").status_code == 400
    assert api.get("/files/not-exist/download").status_code == 404


def test_chat_uses_uploaded_text_and_keeps_it_in_later_context(api, fake_client) -> None:
    meta = _upload(api, "需求.md", "# 需求\n奶蛙需要十页 PPT".encode("utf-8")).json()

    first = api.post(
        "/chat",
        json={"session_id": "u1", "message": "总结一下附件", "attachment_ids": [meta["id"]]},
    )
    assert first.status_code == 200
    context = fake_client.completions.last_call["messages"][-1]["content"]
    assert "奶蛙需要十页 PPT" in context
    assert "[附件：需求.md]" in context

    second = api.post(
        "/chat", json={"session_id": "u1", "message": "继续，刚才的需求是什么？"}
    )
    assert second.status_code == 200
    history = fake_client.completions.last_call["messages"]
    assert any("奶蛙需要十页 PPT" in item["content"] for item in history)

    messages = api.get("/sessions/u1/messages").json()["messages"]
    assert messages[0]["content"] == "总结一下附件"
    assert [item["name"] for item in messages[0]["files"]] == ["需求.md"]
    assert messages[1]["files"] == []


def test_upload_docx_and_agent_generates_pptx(agent_api, fake_agent_client, fake_search) -> None:
    document = Document()
    document.add_paragraph("奶蛙是一个网络形象，需要做成十页 PPT。")
    buffer = io.BytesIO()
    document.save(buffer)
    uploaded = _upload(
        agent_api,
        "奶蛙资料.docx",
        buffer.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert uploaded.status_code == 200
    attachment_id = uploaded.json()["id"]

    slides = [{"title": f"第 {index} 页", "bullets": ["一个要点"]} for index in range(1, 11)]
    args = json.dumps({"title": "网络形象奶蛙", "slides": slides}, ensure_ascii=False)
    fake_agent_client.completions.responses.extend(
        [
            completion(
                message(
                    tool_calls=[
                        tool_call(call_id="ppt1", name="create_pptx", arguments=args)
                    ]
                )
            ),
            completion(message(content="已生成《网络形象奶蛙》PPT。")),
        ]
    )

    response = agent_api.post(
        "/agent",
        json={
            "session_id": "u1",
            "message": "根据附件做一份 10 页 PPT",
            "attachment_ids": [attachment_id],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "已生成《网络形象奶蛙》PPT。"
    assert isinstance(body["elapsed_ms"], int) and body["elapsed_ms"] >= 0
    assert len(body["files"]) == 1
    artifact = body["files"][0]
    assert artifact["kind"] == "artifact"
    assert artifact["name"] == "网络形象奶蛙.pptx"

    first_call_messages = fake_agent_client.completions.calls[0]["messages"]
    first_user = next(item for item in first_call_messages if item["role"] == "user")
    assert "奶蛙是一个网络形象" in first_user["content"]
    tool_message = [
        item
        for item in fake_agent_client.completions.calls[1]["messages"]
        if item["role"] == "tool"
    ][0]
    tool_payload = json.loads(tool_message["content"])
    assert tool_payload["id"] == artifact["id"]

    downloaded = agent_api.get(artifact["download_url"])
    assert downloaded.status_code == 200
    presentation = Presentation(io.BytesIO(downloaded.content))
    assert len(presentation.slides) == 10

    messages = agent_api.get("/sessions/u1/messages").json()["messages"]
    assert [item["name"] for item in messages[0]["files"]] == ["奶蛙资料.docx"]
    assert [item["name"] for item in messages[1]["files"]] == ["网络形象奶蛙.pptx"]


def test_agent_can_generate_docx_pdf_xlsx_in_one_round(agent_api, fake_agent_client) -> None:
    fake_agent_client.completions.responses.extend(
        [
            completion(
                message(
                    tool_calls=[
                        tool_call(
                            call_id="d1",
                            name="create_docx",
                            arguments=json.dumps(
                                {
                                    "title": "周报",
                                    "sections": [
                                        {"heading": "进展", "bullets": ["完成 PPT 工具"]}
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        ),
                        tool_call(
                            call_id="p1",
                            name="create_pdf",
                            arguments=json.dumps(
                                {"title": "导出稿", "sections": [{"paragraphs": ["PDF 正文"]}]},
                                ensure_ascii=False,
                            ),
                        ),
                        tool_call(
                            call_id="x1",
                            name="create_xlsx",
                            arguments=json.dumps(
                                {
                                    "title": "数据表",
                                    "sheets": [
                                        {
                                            "name": "数据",
                                            "headers": ["项目", "数值"],
                                            "rows": [["测试", 1]],
                                        }
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        ),
                    ]
                )
            ),
            completion(message(content="三个文件都生成好了。")),
        ]
    )

    response = agent_api.post("/agent", json={"session_id": "u2", "message": "生成周报、PDF 和数据表"})

    assert response.status_code == 200
    files = response.json()["files"]
    assert [item["name"] for item in files] == ["周报.docx", "导出稿.pdf", "数据表.xlsx"]
    for item in files:
        assert agent_api.get(item["download_url"]).status_code == 200
