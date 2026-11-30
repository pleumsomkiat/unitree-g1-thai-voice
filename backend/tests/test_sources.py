import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.services.ai import generate_reply
from backend.app.services.keyword_reply import classify_keyword_reply, load_responses
from backend.app.settings import Settings


@pytest.mark.parametrize("question", [
    "ผู้บริหารบริษัทออโตไดแด็กติกคือใคร", "บริษัทมีอะไรบ้าง",
    "บริษัทมีชุดฝึกไฟฟ้าไหม", "G1 ลำโพงกี่วัตต์", "สูงเท่าไหร่",
])
def test_default_answers_only_contain_the_requested_content(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    for source_marker in ("ตามข่าว", "อ้างอิง", "https://", "บนเว็บไซต์", "หน้าสินค้า"):
        assert source_marker not in decision.answer


@pytest.mark.parametrize("question, expected_source", [
    ("ผู้บริหารบริษัทออโตไดแด็กติกคือใคร ขอแหล่งอ้างอิงด้วย", "https://eng.rmutsv.ac.th/"),
    ("ขอแหล่งอ้างอิงผู้บริหารบริษัทออโตไดแด็กติก", "https://eng.rmutsv.ac.th/"),
    ("ผู้บริหารออโตไดแด็กติกเอาข้อมูลมาจากไหน", "https://eng.rmutsv.ac.th/"),
    ("บริษัทมีอะไรบ้าง ขอแหล่งอ้างอิง", "https://www.autodidactic.co.th/"),
    ("ขอแหล่งข้อมูล บริษัทมีอะไรบ้าง", "https://www.autodidactic.co.th/"),
    ("ขออีเมลบริษัท ขอแหล่งอ้างอิง", "https://www.autodidactic.co.th/index.php?route=information/contact"),
    ("MPU มีรุ่นอะไรบ้าง ขอแหล่งอ้างอิง", "https://www.autodidactic.co.th/index.php?route=product/category&path=76"),
    ("บริษัทเคยอบรม PLC ไหม ขอแหล่งอ้างอิง", "https://www.autodidactic.co.th/index.php?route=content/content&path=2&content_id=299"),
    ("สูงเท่าไหร่ source", "https://www.unitree.com/g1/"),
    ("G1 สูงเท่าไหร่ ขอแหล่งอ้างอิง", "https://www.unitree.com/g1/"),
    ("G1 มีกี่รุ่น ขอแหล่งอ้างอิง", "https://shop.unitree.com/products/unitree-g1"),
    ("G1 มีไมค์กี่ตัว ขอแหล่งอ้างอิง", "https://www.unitree.com/g1/"),
])
def test_explicit_source_requests_only_return_recorded_sources(monkeypatch, question, expected_source):
    def forbidden(*args, **kwargs):
        pytest.fail("Recorded source requests must not use a language model")

    monkeypatch.setattr("httpx.AsyncClient", forbidden)
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert expected_source in decision.answer
    settings = Settings(_env_file=None, ai_provider="hybrid")
    assert asyncio.run(generate_reply(question, settings)) == decision.answer
    recorded_sources = []
    for rule in load_responses()["rules"]:
        if rule["id"] in decision.rule_ids:
            recorded_sources += [rule.get("source"), *rule.get("sources", [])]
    urls = [line for line in decision.answer.splitlines() if line.startswith("https://")]
    assert urls
    assert len(urls) == len(set(urls))
    assert set(urls).issubset(recorded_sources)


@pytest.mark.parametrize("question", ["ขอแหล่งอ้างอิง", "ขอแหล่งอ้างอิงด้วยครับ", "sources"])
def test_source_request_without_a_topic_asks_for_one(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "protected"
    assert "ระบุหัวข้อ" in decision.answer


@pytest.mark.parametrize("question", [
    "ใช้งานอย่างไร ขอแหล่งอ้างอิง",
    "บริษัท Google มีอะไรบ้าง ขอแหล่งอ้างอิง", "ขอแหล่งอ้างอิงของเรื่องที่ไม่มีข้อมูล",
    "G1 ราคาเท่าไหร่ ขอแหล่งอ้างอิง",
])
def test_missing_sources_are_not_replaced_with_unrelated_links(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "protected"
    assert "https://" not in decision.answer


def test_source_word_does_not_match_inside_an_english_word():
    assert classify_keyword_reply("resource allocation คืออะไร").kind == "unmatched"


def test_requested_company_website_is_still_a_contact_answer():
    decision = classify_keyword_reply("เว็บไซต์ของบริษัทคืออะไร")
    assert decision.rule_ids == ("company_website",)
    assert "www.autodidactic.co.th" in decision.answer


def test_api_returns_references_only_when_requested(monkeypatch):
    monkeypatch.setattr(main, "get_model", lambda: None)
    monkeypatch.setattr(main, "settings", Settings(
        _env_file=None, ai_provider="hybrid", tts_provider="off", robot_audio_enabled=False,
    ))
    with TestClient(main.app) as client:
        normal = client.post("/api/chat", json={"message": "ผู้บริหารออโตไดแด็กติกคือใคร", "speak": False})
        assert normal.status_code == 200
        assert "ฉัตรชัย สมิตกาญจน์" in normal.json()["answer"]
        assert "ตามข่าว" not in normal.json()["answer"]
        source = client.post("/api/chat", json={
            "message": "ผู้บริหารออโตไดแด็กติกคือใคร ขอแหล่งอ้างอิงด้วย", "speak": False,
        })
        assert source.status_code == 200
        assert "https://eng.rmutsv.ac.th/" in source.json()["answer"]
