import asyncio
from datetime import datetime
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.services import keyword_reply
from backend.app.services.ai import (
    GENERAL_NEEDS_DETAIL,
    GENERAL_NOT_ENOUGH_INFO,
    GENERAL_REVIEW_SCHEMA,
    GENERAL_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    generate_reply,
)
from backend.app.settings import Settings


def hybrid_settings(**overrides):
    return Settings(_env_file=None, ai_provider="hybrid", ollama_model="qwen2.5:3b", **overrides)


@pytest.fixture
def ollama(monkeypatch, request):
    calls = []
    review_content = getattr(request, "param", '{"decision":"accept"}')

    class LocalClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, *, json):
            calls.append((url, json))
            content = review_content if "format" in json else "คำตอบจาก AI ทั่วไปครับ"
            if isinstance(content, Exception):
                raise content
            return httpx.Response(200, json={"message": {
                "thinking": "Internal reasoning is separate from the visible answer.",
                "content": content,
            }},
                                  request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "AsyncClient", LocalClient)
    return calls


@pytest.mark.parametrize("question", [
    "หนึ่งบวกหนึ่งได้เท่าไหร่", "วันนี้กินอะไรดี", "ช่วยอธิบายการเขียนโปรแกรม Python",
    "พรุ่งนี้ฝนตกไหม",
    "ทำไมตึกถึงสูง",  # A catalog keyword alone does not make this a G1 fact.
])
def test_general_questions_use_local_model_without_company_context(ollama, question):
    answer = asyncio.run(generate_reply(question, hybrid_settings(), "INCIDENTAL COMPANY DOCUMENT"))
    assert answer == "คำตอบจาก AI ทั่วไปครับ"
    assert len(ollama) == 2
    url, payload = ollama[0]
    assert url == "http://127.0.0.1:11434/api/chat"
    assert payload["model"] == "qwen2.5:3b"
    assert payload["options"] == {"temperature": 0, "num_predict": 256}
    assert payload["messages"][1] == {"role": "user", "content": question}
    assert "INCIDENTAL COMPANY DOCUMENT" not in payload["messages"][0]["content"]
    assert payload["messages"][0]["content"] == GENERAL_SYSTEM_PROMPT
    assert "one or two short sentences" in payload["messages"][0]["content"]
    assert "no live search" in payload["messages"][0]["content"]
    for term in ("Unitree G1", "หุ่นยนต์", "ออโต", "Didactic", "ลำโพง"):
        assert term not in payload["messages"][0]["content"]

    review_url, review = ollama[1]
    assert review_url == url
    assert review["format"] == GENERAL_REVIEW_SCHEMA
    assert json.loads(review["messages"][1]["content"]) == {
        "question": question, "proposed_answer": answer,
    }


@pytest.mark.parametrize("ollama, expected", [
    ('{"decision":"clarify"}', GENERAL_NEEDS_DETAIL),
    ('{"decision":"unknown"}', GENERAL_NOT_ENOUGH_INFO),
    ('{"decision":"invent"}', GENERAL_NOT_ENOUGH_INFO),
    ('unstructured result', GENERAL_NOT_ENOUGH_INFO),
    (httpx.ReadTimeout("review unavailable"), GENERAL_NOT_ENOUGH_INFO),
], indirect=["ollama"])
def test_unapproved_general_reply_is_not_shown(ollama, expected):
    answer = asyncio.run(generate_reply("มีดาวซานฟลูรอกซ์ไหม", hybrid_settings()))
    assert answer == expected
    assert len(ollama) == 2


@pytest.mark.parametrize("question, instant, expected", [
    ("วันนี้ วัน อะไร", "2026-11-23T16:59:00+00:00", "วันนี้วันจันทร์ที่ 23 พฤศจิกายน 2569 ครับ"),
    ("วันนี้ วัน อะไร ครับ", "2026-11-23T17:00:00+00:00", "วันนี้วันอังคารที่ 24 พฤศจิกายน 2569 ครับ"),
    ("วันนี้วันที่เท่าไหร่", "2026-11-23T17:00:00+00:00", "วันนี้วันอังคารที่ 24 พฤศจิกายน 2569 ครับ"),
    ("พรุ่งนี้ วันอะไร", "2026-11-23T17:00:00+00:00", "พรุ่งนี้วันพุธที่ 25 พฤศจิกายน 2569 ครับ"),
    ("แล้ววันพรุ่งนี้วันที่เท่าไรครับ", "2026-12-31T16:59:00+00:00", "พรุ่งนี้วันศุกร์ที่ 1 มกราคม 2570 ครับ"),
    ("เมื่อวานวันอะไร", "2027-01-01T03:00:00+00:00", "เมื่อวานวันพฤหัสบดีที่ 31 ธันวาคม 2569 ครับ"),
])
def test_relative_dates_use_the_date_in_thailand_without_calling_a_model(ollama, monkeypatch, question, instant, expected):
    class FixedClock:
        @staticmethod
        def now(tz):
            return datetime.fromisoformat(instant).astimezone(tz)

    monkeypatch.setattr(keyword_reply, "datetime", FixedClock)
    assert asyncio.run(generate_reply(question, hybrid_settings())) == expected
    assert ollama == []


def test_legacy_model_mode_retains_its_knowledge_prompt(ollama):
    settings = Settings(_env_file=None, ai_provider="ollama")
    asyncio.run(generate_reply("คำถามทดสอบ", settings, "VERIFIED KNOWLEDGE"))
    prompt = ollama[0][1]["messages"][0]["content"]
    assert prompt.startswith(SYSTEM_PROMPT)
    assert "VERIFIED KNOWLEDGE" in prompt
    assert "options" not in ollama[0][1]
    assert len(ollama) == 1


@pytest.mark.parametrize("think", [None, False, True])
def test_ollama_thinking_option_is_only_sent_when_configured(ollama, think):
    settings = hybrid_settings(ollama_think=think)
    answer = asyncio.run(generate_reply("หนึ่งบวกหนึ่งได้เท่าไหร่", settings))
    payload = ollama[0][1]
    if think is None:
        assert "think" not in payload
    else:
        assert payload["think"] is think
    assert answer == "คำตอบจาก AI ทั่วไปครับ"
    assert "Internal reasoning" not in answer


@pytest.mark.parametrize("question, expected", [
    ("G1 สูงเท่าไหร่", "132"),
    ("G1 มีไมค์กี่ตัว", "อาร์เรย์ 4 ตัว"),
    ("G1 แขนรับน้ำหนักได้เท่าไหร่", "ประมาณ 2 กิโลกรัม"),
    ("สูงเท่าไหร่", "132 เซนติเมตร"),
    ("แล้วนั่งละสูงเท่าไหร่", "ความสูงตอนนั่งของผมยังไม่มีตัวเลขยืนยัน"),
    ("แล้วนั่งล่ะ สูงเท่าไรครับ", "ความสูงตอนนั่งของผมยังไม่มีตัวเลขยืนยัน"),
    ("G1 EDU ตอนนั่งสูงกี่เซนติเมตรครับ", "ความสูงตอนนั่งของผมยังไม่มีตัวเลขยืนยัน"),
    ("บริษัทอยู่ที่ไหน", "สุขุมวิท 62/1"),
    ("สวัสดีครับ", "สวัสดีครับ"),
    ("แนะนำตัวหน่อย", "ผมชื่อ Unitree G1 เป็นหุ่นยนต์ฮิวแมนนอยด์"),
    ("นำเสนอตัวเองหน่อย", "ผมชื่อ Unitree G1 เป็นหุ่นยนต์ฮิวแมนนอยด์"),
    ("ช่วย นำเสนอ ตัวเอง ให้ฟังหน่อย ครับ", "ผมชื่อ Unitree G1 เป็นหุ่นยนต์ฮิวแมนนอยด์"),
    ("จีวัน นำเสนอตัวเองหน่อยครับ", "ผมชื่อ Unitree G1 เป็นหุ่นยนต์ฮิวแมนนอยด์"),
    ("ช่วยเล่าเกี่ยวกับตัวเองหน่อย", "ผมชื่อ Unitree G1 เป็นหุ่นยนต์ฮิวแมนนอยด์"),
    ("ออโต ไดแด็กติก", "ด้านไหน"),
    ("บริษัทออโต ไดแด็กติก, G1", "หรือข้อมูลหุ่นยนต์ Unitree G1"),
    ("บริษัท ออโต้ ไดแด๊กติก จีวัน", "หรือข้อมูลหุ่นยนต์ Unitree G1"),
    ("บริษัทออโต ไดแด็กติกมีอะไรบ้าง", "DOBOT"),
    ("ผู้บริหารออโต ไดแด็กติกคืออะไร", "ฉัตรชัย สมิตกาญจน์"),
    ("ผู้บริหารออโต ไดแด็กติ", "ฉัตรชัย สมิตกาญจน์"),
    ("ผู้บริหารบริษัทออโต้ ไดแด็กติครับ", "ฉัตรชัย สมิตกาญจน์"),
    ("ผู้บริหารบริษัทออโตไดแด็กติกแต่งตั้งมากี่ปี", "ยังไม่มีข้อมูลยืนยัน"),
])
def test_prepared_questions_bypass_general_model(ollama, question, expected):
    assert expected in asyncio.run(generate_reply(question, hybrid_settings()))
    assert ollama == []


@pytest.mark.parametrize("question, expected", [
    ("คุณคือใคร", ("ผมชื่อ Unitree G1",)),
    ("ขอสเปก G1", ("132", "23 ถึง 43", "3D LiDAR")),
    ("ข้อมูล g1", ("132", "23 ถึง 43", "3D LiDAR")),
    ("ข้อมูล เ1", ("132", "23 ถึง 43", "3D LiDAR")),
    ("ข้อมูล จี วัน ครับ", ("132", "23 ถึง 43", "3D LiDAR")),
    ("ข้อมูล G1 EDU", ("35 กิโลกรัม", "พัฒนาโปรแกรม")),
    ("ขอสเปก G1 EDU", ("35 กิโลกรัม", "พัฒนาโปรแกรม")),
    ("ขอข้อมูลบริษัทออโตได้แด็กติกจำกัด", ("2543", "DOBOT", "Hanback")),
    ("ผมอยากรู้จักบริษัท ออโต้ไดแด็กติกครับ", ("2543", "DOBOT", "Hanback")),
    ("ผมอยากรู้จักบริษัท ออโต้ไดแด๊กติกครับ", ("2543", "DOBOT", "Hanback")),
    ("ช่วยแนะนำบริษัท ออโต ไดแด็กติก จำกัด หน่อยครับ", ("2543", "ครุภัณฑ์วิศวกรรม")),
    ("หนูอยากทราบข้อมูลทั่วไปของบริษัท ออโต้ ไดแดกติก เพิ่มเติมค่ะ", ("2543", "DOBOT")),
    ("ผมอยากรุ้จักบริษัท ออโต้ไดแด๊กติกครับ", ("2543", "DOBOT")),
    ("ขอเบอรโทรบริษัท ออโต้ ไดแดกติก", ("02-311-2717",)),
    ("G1 สู่งเท่าไหร่ครับ", ("132",)),
    ("ขอสเป็ก G1 EDU", ("35 กิโลกรัม", "พัฒนาโปรแกรม")),
    ("ช่วยอธิบายการสังเคราะห์แสงแบบสั้น ๆ", ("พืช", "น้ำตาล", "ออกซิเจน")),
    ("การสังเคราะห์แสงของพืชคืออะไร", ("พืช", "น้ำตาล", "ออกซิเจน")),
    ("ทำไมท้องฟ้าถึงเป็นสีฟ้า", ("กระเจิง",)),
    ("แรงโน้มถ่วงคืออะไร", ("แรงดึงดูด",)),
])
def test_profile_and_verified_basics_use_prepared_facts(ollama, question, expected):
    answer = asyncio.run(generate_reply(question, hybrid_settings()))
    assert all(fact in answer for fact in expected)
    assert ollama == []


@pytest.mark.parametrize("question", [
    "บริษัท ออโต ไดแด็กติก มีรายได้เท่าไหร่", "G1 ราคาสุทธิรวมภาษีไทยเท่าไหร่",
    "G1 Pro มีกี่ข้อต่อ", "G1+ ราคาเท่าไหร่", "G1 ราคาเท่าไหร่", "G1 EDU ราคาเท่าไหร่",
    "Unitree Go2 หนักเท่าไหร่", "G12 สูงเท่าไหร่", "H1 ทำอะไรได้บ้าง",
    "R1 สูงเท่าไหร่", "อาร์ วันสูงเท่าไร", "G1 กับ R1 สูงเท่าไหร่", "ข้อมูล R1",
    "บริษัทออโตไดแด็กติกขาย R1 ไหม",
    "ผมอยากรู้จักบริษัท ABC ครับ",
    "หนูอยากทราบข้อมูลทั่วไปของบริษัท ABC เพิ่มเติมค่ะ",
    "G12 สู่งเท่าไหร่ครับ", "H1 นำเสนอตัวเองหน่อย",
    "ขอสเป็ก G1 EDU รุ่น 99",
    "G1 สูงเท่าไหร่ และหนักเท่าไหร่", "บริษัท Google ก่อตั้งเมื่อไหร่",
])
def test_unknown_or_ambiguous_protected_questions_never_reach_model(ollama, question):
    answer = asyncio.run(generate_reply(question, hybrid_settings()))
    assert answer in {keyword_reply.CANNOT_ANSWER, keyword_reply.NOT_UNDERSTOOD}
    assert ollama == []


@pytest.mark.parametrize("provider", ["keywords", "hybrid", "ollama", "openai"])
@pytest.mark.parametrize("question", ["สูง", "ส่วนสูง", "สูงเท่าไหร่"])
def test_short_height_question_never_reaches_a_model(ollama, provider, question):
    settings = Settings(_env_file=None, ai_provider=provider)
    answer = asyncio.run(generate_reply(question, settings))
    assert answer == "สูง 132 เซนติเมตรครับ"
    assert ollama == []


def test_routing_uses_decision_kind_instead_of_answer_text(ollama, monkeypatch, tmp_path):
    catalog = tmp_path / "responses.json"
    catalog.write_text(json.dumps({
        "topics": [], "unavailable_keywords": [], "rules": [{
            "id": "custom", "questions": ["คำถามทดสอบ"],
            "answer": keyword_reply.NOT_UNDERSTOOD,
        }],
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(keyword_reply, "RESPONSES_PATH", catalog)
    assert asyncio.run(generate_reply("คำถามทดสอบ", hybrid_settings())) == keyword_reply.NOT_UNDERSTOOD
    assert ollama == []


def test_keyword_only_mode_still_does_not_call_model(ollama):
    settings = Settings(_env_file=None, ai_provider="keywords")
    assert asyncio.run(generate_reply("หนึ่งบวกหนึ่งได้เท่าไหร่", settings)) == keyword_reply.NOT_UNDERSTOOD
    assert ollama == []


def test_hybrid_capabilities_describe_both_answer_modes(ollama):
    answer = asyncio.run(generate_reply("คุณช่วยอะไรได้บ้าง", hybrid_settings()))
    assert "ผมคือ Unitree G1" in answer
    assert "ตอบคำถามทั่วไปแบบสั้น ๆ" in answer
    assert "บริษัท ออโต ไดแด็กติก จำกัด โดยใช้ข้อมูลที่ยืนยันไว้" in answer
    assert ollama == []


@pytest.mark.parametrize("question", [
    "บริษัทอื่นขาย DOBOT ไหม", "บริษัทอื่นมีสินค้า Hanback อะไรบ้าง",
    "บริษัท ABC ขาย DOBOT ไหม", "บริษัท XYZ มีสินค้า DOBOT รุ่นอะไรบ้าง",
    "สินค้า Hanback ของบริษัท ABC มีอะไรบ้าง",
])
def test_brand_catalog_does_not_identify_another_company_as_auto_didactic(ollama, question):
    answer = asyncio.run(generate_reply(question, hybrid_settings()))
    assert answer == keyword_reply.CANNOT_ANSWER
    assert ollama == []


@pytest.mark.parametrize("question", [
    "บริษัทมีสินค้า DOBOT รุ่นอะไรบ้าง", "บริษัทมีสินค้า Hanback อะไรบ้าง",
    "บริษัทนี้จำหน่ายผลิตภัณฑ์ DOBOT รุ่นไหนบ้าง", "DOBOT มีอะไรบ้าง",
    "บริษัทออโตไดแด็กติกมีสินค้า DOBOT รุ่นอะไรบ้าง",
])
def test_own_or_clear_unnamed_company_brand_questions_still_use_catalog(ollama, question):
    decision = keyword_reply.classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert decision.rule_ids[0] in {"company_dobot_catalog", "company_hanback_catalog"}
    assert asyncio.run(generate_reply(question, hybrid_settings())) == decision.answer
    assert ollama == []


def test_ollama_failure_is_reported_not_replaced_with_a_fake_answer(monkeypatch):
    class BrokenClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, **kwargs):
            raise httpx.ConnectError("offline", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "AsyncClient", BrokenClient)
    with pytest.raises(RuntimeError, match="เชื่อมต่อ Ollama ไม่สำเร็จ"):
        asyncio.run(generate_reply("หนึ่งบวกหนึ่งได้เท่าไหร่", hybrid_settings()))


def test_api_hybrid_routes_without_broad_search(ollama, monkeypatch):
    monkeypatch.setattr(main, "settings", hybrid_settings(tts_provider="off", robot_audio_enabled=False))
    monkeypatch.setattr(main, "get_model", lambda: None)

    def forbidden(*args, **kwargs):
        pytest.fail("Hybrid routing must not use broad document search")

    monkeypatch.setattr(main, "build_knowledge_context", forbidden)
    with TestClient(main.app) as client:
        general = client.post("/api/chat", json={"message": "หนึ่งบวกหนึ่งได้เท่าไหร่", "speak": False})
        assert general.status_code == 200
        assert general.json()["answer"] == "คำตอบจาก AI ทั่วไปครับ"
        fixed = client.post("/api/chat", json={"message": "G1 สูงเท่าไหร่", "speak": False})
        assert fixed.status_code == 200
        assert "132" in fixed.json()["answer"]
        unknown = client.post("/api/chat", json={"message": "G1 ราคาสุทธิรวมภาษีไทยเท่าไหร่", "speak": False})
        assert unknown.status_code == 200
        assert unknown.json()["answer"] == keyword_reply.CANNOT_ANSWER
        assert client.get("/health").json()["ai_provider"] == "hybrid"
    assert len(ollama) == 2
