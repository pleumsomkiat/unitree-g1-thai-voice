import json

import pytest

from backend.app.services import keyword_reply
from backend.app.services.keyword_reply import CANNOT_ANSWER, NOT_UNDERSTOOD, answer_from_keywords


@pytest.mark.parametrize("question, expected_fact", [
    ("ทำอะไรได้บ้าง", "คีย์เวิร์ดที่เตรียมไว้"),
    ("ทำ อะไร ได้ บ้าง ครับ", "คีย์เวิร์ดที่เตรียมไว้"),
    ("คุณช่วยอะไรได้บ้าง", "คีย์เวิร์ดที่เตรียมไว้"),
    ("คุณชื่ออะไรครับ", "ผมชื่อ Unitree G1 ครับ"),
    ("สวัสดีครับ", "สวัสดีครับ"),
    ("Hello", "สวัสดีครับ"),
    ("Hi", "สวัสดีครับ"),
    ("สวัสดี G1", "ผมคือ Unitree G1"),
    ("G1 สวัสดีครับ", "ผมคือ Unitree G1"),
    ("สวัสดีครับ จีวัน", "ผมคือ Unitree G1"),
    ("สวัสดีครป", "สวัสดีครับ"),
    ("สวัสดีครัป", "สวัสดีครับ"),
    ("สวัสดีคับ", "สวัสดีครับ"),
    ("สวัสดีค้าบ", "สวัสดีครับ"),
    ("G1 สูงเท่าไหร่", "132"),
    ("สูง เท่า ไหร่ ครับ", "สูง 132 เซนติเมตร"),
    ("ตัวสูงเท่าไร", "132"),
    ("จีวัน สูงเท่าไร", "132"),
    ("G 1 height", "132"),
    ("Unitree G1 weight", "35"),
    ("หนักเท่าไหร่", "35"),
    ("G1 EDU ขนาดเท่าไหร่", "132 × 45 × 20"),
    ("G1 มีกี่ข้อต่อ", "23 ถึง 43"),
    ("แบตอยู่ได้กี่ชั่วโมง", "2 ชั่วโมง"),
    ("G1 แบตเตอรี่ใช้ได้นานเท่าไหร่", "2 ชั่วโมง"),
    ("G1 ใช้กล้องอะไร", "3D LiDAR"),
    ("G1 รองรับบลูทูธไหม", "Bluetooth 5.2"),
    ("G1 EDU เขียนโปรแกรมได้ไหม", "รองรับการพัฒนา"),
    ("G1 มีกี่รุ่น", "G1 Pro"),
    ("ขอสเปก G1 Pro", "ข้อมูลสเปกเฉพาะของรุ่นนี้ยังมีไม่พอ"),
    ("G1 มีไมค์กี่ตัว", "อาร์เรย์ 4 ตัว"),
    ("G1 แขนรับน้ำหนักได้เท่าไหร่", "ประมาณ 3 กิโลกรัม"),
    ("ที่ชาร์จ G1 กี่โวลต์", "54 โวลต์ 5 แอมป์"),
    ("G1 ขาละกี่แกน", "ขาข้างละ 6 องศาอิสระ"),
    ("Auto Didactic ก่อตั้งเมื่อไหร่", "2543"),
    ("บริษัทก่อตั้งปีไหนครับ", "2000"),
    ("บริษัทอยู่ที่ไหน", "สุขุมวิท 62/1"),
    ("Auto Didactic phone", "02-311-2717"),
    ("บริษัทขายอะไรบ้าง", "นิวแมติกส์"),
    ("บริษัทอโตไดแด็กติกทำอะไรบ้าง", "บีแทคกรุ๊ป"),
    ("บริษัทออโตไดแด็กติกมีอะไรบ้าง", "DOBOT"),
    ("G1 ลำโพงกี่วัตต์", "5 วัตต์"),
    ("คุณเดินได้ไหม", "ไม่ควบคุมการเดิน"),
])
def test_prepared_answers(question, expected_fact):
    assert expected_fact in answer_from_keywords(question)


@pytest.mark.parametrize("question", [
    "วันนี้กินอะไรดี", "หนึ่งบวกหนึ่งได้เท่าไหร่", "อากาศวันนี้เป็นยังไง", "zxqv",
])
def test_unrecognized_questions_are_not_guessed(question):
    assert answer_from_keywords(question) == NOT_UNDERSTOOD


@pytest.mark.parametrize("question", [
    "บริษัท ออโต", "บริษัทมีอีเมลส่วนตัวผู้บริหารอะไร", "G1 ราคาสุทธิรวมภาษีไทยเท่าไหร่",
    "บริษัท Google ก่อตั้งเมื่อไหร่", "G12 สูงเท่าไหร่", "G1 มีรายได้เท่าไหร่",
    "G1 Pro สูงเท่าไหร่", "G1 Proมีกี่ข้อต่อ", "จีวันโปรหนักเท่าไหร่",
    "G1+ ราคาเท่าไหร่", "G1-Comp มีลำโพงกี่วัตต์",
    "G1 ราคาเท่าไหร่", "G1 EDU ราคาเท่าไหร่", "G1 Pro price", "G1 battery price",
    "G1 ค่าส่งเท่าไหร่", "สั่งซื้อ G1 ยังไง", "G1 EDU รับประกันกี่เดือน",
    "หุ่นยนต์ H1 สูงเท่าไหร่", "Unitree H1 สูงเท่าไหร่", "Unitree Go2 หนักเท่าไหร่", "Unitree คืออะไร",
])
def test_missing_facts_and_other_entities_do_not_receive_unrelated_answers(question):
    assert answer_from_keywords(question) == CANNOT_ANSWER


def test_multiple_equal_intents_are_not_arbitrarily_resolved():
    assert answer_from_keywords("G1 สูงเท่าไหร่ และหนักเท่าไหร่") == NOT_UNDERSTOOD


def test_equally_close_spelling_matches_ask_the_user_to_clarify(monkeypatch, tmp_path):
    path = tmp_path / "responses.json"
    path.write_text(json.dumps({
        "topics": ["autodidactic"],
        "unavailable_keywords": [],
        "rules": [
            {"id": "company_one", "questions": ["ขอข้อมูล ก บริษัทออโตไดแด็กติก"],
             "priority": 20, "answer": "ข้อมูล ก ครับ"},
            {"id": "company_two", "questions": ["ขอข้อมูล ข บริษัทออโตไดแด็กติก"],
             "priority": 10, "answer": "ข้อมูล ข ครับ"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(keyword_reply, "RESPONSES_PATH", path)
    decision = keyword_reply.classify_keyword_reply("ขอข้อมูล ค บริษัทออโตไดแด็กติก")
    assert decision.kind == "protected"
    assert decision.answer == keyword_reply.CLARIFY_TOPIC


@pytest.mark.parametrize("question", [
    "G1 ทำอะไรได้บ้าง", "g1 ทำ อะไร ได้ บ้าง ครับ", "จีวันทำอะไรได้บ้าง", "G 1 ช่วยอะไรได้บ้าง",
])
def test_robot_capabilities_are_not_the_web_assistant_capabilities(question):
    answer = answer_from_keywords(question)
    assert "ข้อต่อ" in answer
    assert "รุ่น EDU" in answer
    assert "ผมรับคำถามผ่านไมโครโฟน" not in answer


@pytest.mark.parametrize("question", ["กี่วันทำอะไรได้บ้าง", "H1 ทำอะไรได้บ้าง", "กีวันทำอะไรได้บ้าง"])
def test_unknown_or_ambiguous_subject_does_not_fall_back_to_assistant_description(question):
    assert answer_from_keywords(question) in {NOT_UNDERSTOOD, CANNOT_ANSWER}


def test_invalid_keyword_configuration_fails_closed(monkeypatch, tmp_path):
    path = tmp_path / "responses.json"
    path.write_text(json.dumps({"topics": [], "unavailable_keywords": [], "rules": [
        {"id": "bad", "keywords": ["…"], "answer": "should never match"},
    ]}), encoding="utf-8")
    monkeypatch.setattr(keyword_reply, "RESPONSES_PATH", path)
    with pytest.raises(RuntimeError, match="responses_th.json"):
        answer_from_keywords("อะไรก็ได้")


def test_response_file_can_be_updated_without_restarting(monkeypatch, tmp_path):
    path = tmp_path / "responses.json"
    data = {"topics": [], "unavailable_keywords": [], "rules": [
        {"id": "custom", "keywords": ["ทดสอบ"], "answer": "คำตอบแรกครับ"},
    ]}
    monkeypatch.setattr(keyword_reply, "RESPONSES_PATH", path)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert answer_from_keywords("ทดสอบ") == "คำตอบแรกครับ"
    data["rules"][0]["answer"] = "คำตอบใหม่ครับ"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert answer_from_keywords("ทดสอบ") == "คำตอบใหม่ครับ"
