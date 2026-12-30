"""D-05 文档自动标签 + OCR 队列（对标 paperless-ngx）。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations.auto_tags import (
    TAG_RULES,
    auto_tag,
    build_ocr_queue,
    needs_ocr,
)


def test_auto_tag_rules() -> None:
    assert len(TAG_RULES) == 12
    # 文件名 + 正文联合命中；多个标签按规则表顺序输出
    r = auto_tag("增值税电子普通发票 价税合计 100.00 甲方：XX公司 乙方：YY公司", "2026-12-发票.pdf")
    assert r["tags"][:2] == ["发票", "合同"]
    assert r["primary"] == "发票"
    assert r["hits"]["发票"] and r["hits"]["合同"]
    assert auto_tag("工资条 实发工资 8000 代扣代缴")["tags"] == ["工资"]
    assert auto_tag("中国工商银行 交易明细 对账单")["tags"] == ["银行流水"]
    assert auto_tag("Payslip for December", "payslip_2026.pdf")["tags"] == ["工资"]
    assert auto_tag("ICBC bank statement")["tags"] == ["银行流水"]
    assert auto_tag("机票 行程单 登机牌")["tags"] == ["行程票据"]
    assert auto_tag("租赁合同 房租 每月 3000")["tags"] == ["合同", "租赁"]
    assert auto_tag("中国个人所得税 完税凭证")["tags"] == ["税务"]
    assert auto_tag("证券 持仓 分红明细")["tags"] == ["投资"]
    assert auto_tag("保险单 保费 投保人")["tags"] == ["保险"]
    assert auto_tag("身份证正反面")["tags"] == ["身份证明"]
    assert auto_tag("差旅 费用报销单")["tags"] == ["报销"]
    assert auto_tag("会议纪要 待办事项", "notes.txt") == {"tags": [], "hits": {}, "primary": None}
    assert auto_tag(None, "")["tags"] == []
    with pytest.raises(ValueError, match="必须是字符串"):
        auto_tag(123, "a")  # type: ignore[arg-type]


def test_needs_ocr_and_queue_order() -> None:
    assert needs_ocr({"filename": "a.png", "mime": "image/png", "has_data": True}) == (True, "图片附件需 OCR 识别文字", 80)
    assert needs_ocr({"filename": "scan.pdf", "mime": "application/pdf", "has_data": True, "content": ""}) == (True, "PDF 无文本层（扫描件），需 OCR", 100)
    need, reason, prio = needs_ocr({"filename": "thin.pdf", "kind": "pdf", "has_data": True, "content": "短文本"})
    assert need is True and prio == 60 and "过稀" in reason
    ok, reason, prio = needs_ocr({"filename": "good.pdf", "mime": "application/pdf", "has_data": True, "content": "这是一段足够长的 PDF 文本层内容，超过二十个字了，不需要 OCR"})
    assert ok is False and prio == 0 and "足够" in reason
    no_data = needs_ocr({"filename": "x.png", "mime": "image/png", "has_data": False})
    assert no_data[0] is False and "无二进制" in no_data[1]
    assert needs_ocr({"filename": "a.txt", "kind": "text", "has_data": True, "content": ""})[0] is False
    with pytest.raises(ValueError, match="必须是对象"):
        needs_ocr("x")  # type: ignore[arg-type]

    docs = [
        {"id": 5, "filename": "big.png", "mime": "image/png", "size": 900, "has_data": True},
        {"id": 4, "filename": "small.png", "mime": "image/png", "size": 100, "has_data": True},
        {"id": 3, "filename": "note.txt", "kind": "text", "size": 50, "has_data": True, "content": "hello"},
        {"id": 2, "filename": "scan.pdf", "mime": "application/pdf", "size": 5000, "has_data": True, "content": ""},
        {"id": 1, "filename": "thin.pdf", "kind": "pdf", "size": 300, "has_data": True, "content": "太短"},
        {"id": 6, "filename": "empty.png", "mime": "image/png", "size": 10, "has_data": False},
        {"id": 7, "filename": "doc.pdf", "mime": "application/pdf", "size": 2000, "has_data": True, "content": "完整文本层" * 10},
    ]
    q = build_ocr_queue(docs)
    # 优先级：无文本层 PDF(100) → 图片(80, 按体积升序) → 稀薄 PDF(60)
    assert [x["id"] for x in q["items"]] == [2, 4, 5, 1]
    assert [x["priority"] for x in q["items"]] == [100, 80, 80, 60]
    assert q["total"] == 4 and q["count"] == 4 and q["skipped"] == 3
    assert q["by_reason"]["PDF 无文本层（扫描件），需 OCR"] == 1
    # limit 截断保留高优先级
    q2 = build_ocr_queue(docs, limit=2)
    assert [x["id"] for x in q2["items"]] == [2, 4] and q2["total"] == 4 and q2["count"] == 2
    # min_text_chars 可调：强阈值让 "完整文本层"×10（60 字）也算过稀
    q3 = build_ocr_queue(docs, min_text_chars=100)
    assert 7 in [x["id"] for x in q3["items"]]
    with pytest.raises(ValueError, match="必须是数组"):
        build_ocr_queue({"a": 1})
    with pytest.raises(ValueError, match="不能为负"):
        build_ocr_queue([], min_text_chars=-1)


async def test_auto_tags_and_ocr_queue_endpoints(client) -> None:
    uid = await db.user_create("tag-user", "pw-123456", "tag", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.get("/api/attachments/auto-tags")).status_code == 401

    await db.add_attachment("2026增值税发票.txt", "text", 100, "增值税普通发票 价税合计 1130 元 甲方 乙方", "text/plain")
    await db.add_attachment("payslip_12.txt", "text", 60, "工资条 实发工资 9000", "text/plain")
    await db.add_attachment("meeting.txt", "text", 40, "周会纪要 无标签", "text/plain")
    await db.add_binary_attachment("scan.pdf", "pdf", 5000, "application/pdf", "JVBERi0xLjQ=", content="")
    await db.add_binary_attachment("photo.png", "image", 200, "image/png", "iVBORw0KGgo=", content="")
    # add_attachment 以本地用户写入；切到测试用户，保证带 JWT 的请求能读到
    await db.execute("UPDATE attachments SET user_id=?", (uid,))

    r = await client.get("/api/attachments/auto-tags", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["count"] == 5 and len(d["rules"]) == 12
    by_name = {x["filename"]: x for x in d["items"]}
    assert by_name["2026增值税发票.txt"]["tags"][:2] == ["发票", "合同"]
    assert by_name["payslip_12.txt"]["tags"] == ["工资"]
    assert by_name["meeting.txt"]["tags"] == []
    assert d["tag_counts"]["发票"] == 1 and d["tag_counts"]["工资"] == 1

    r2 = await client.get("/api/attachments/ocr-queue", headers=h)
    assert r2.status_code == 200, r2.text
    q = r2.json()
    assert "ocr_available" in q and q["total"] == 2
    assert [x["filename"] for x in q["items"]] == ["scan.pdf", "photo.png"]
    assert q["items"][0]["priority"] == 100 and q["items"][1]["priority"] == 80
    assert q["skipped"] == 3
    r3 = await client.get("/api/attachments/ocr-queue?limit=1", headers=h)
    assert r3.json()["count"] == 1 and r3.json()["total"] == 2
