"""Guard sourced company facts and product routing against plausible wrong replies."""

from datetime import date

import pytest

from backend.app.services.keyword_reply import (
    CANNOT_ANSWER,
    CLARIFY_STAFF_COMPANY,
    classify_keyword_reply,
    load_responses,
)


@pytest.mark.parametrize("question", [
    "ออโต ไดแด็กติก", "ออโตไดแด็กติก", "ออโต้ ไดแด็กติกครับ", "บริษัทออโต้ ไดเด็กติก",
    "บริษัทอมตาไดเร็กติก", "บริษัทออโต ดายเดิก ติ๊ก",
    "บริษัท ออโต ไดแด็กติก จำกัด", "Auto Didactic", "AUTO-DIDACTIC",
    "Auto Didactic Co., Ltd.", "บริษัท Auto Didactic Co., Ltd. ค่ะ",
])
def test_company_name_alone_asks_which_topic_to_answer(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert decision.rule_ids == ("company_name_prompt",)
    assert "ด้านไหน" in decision.answer
    for suggested_question in [
        "บริษัทก่อตั้งเมื่อไหร่", "บริษัทขายอะไรบ้าง",
        "บริษัทมีบริการอะไร", "ติดต่อบริษัทอย่างไร",
    ]:
        assert suggested_question in decision.answer
        followup = classify_keyword_reply(suggested_question)
        assert followup.kind == "prepared"
        assert followup.rule_ids != ("company_name_prompt",)


@pytest.mark.parametrize("question, previous", [
    ("พนักงานของบริษัท ออโตไดแด็กติก", None),
    ("พนักงานของบริษัท ออโตไดแด็กติกมีตำแน่งไหนบ้าง", None),
    ("พนักงานมีตำแน่งไหนบ้าง", "ขอข้อมูลบริษัทออโตไดแด็กติก"),
    ("ออโต้ไดแด๊กติกครับ", "พนักงานมีตำแน่งไหนบ้าง"),
])
def test_staff_questions_use_examples_from_company_job_ads(question, previous):
    decision = classify_keyword_reply(question, previous_message=previous)
    assert decision.kind == "prepared"
    assert decision.rule_ids == ("company_staff_roles",)
    for fact in ("ฝ่ายบุคคล", "ธุรการบัญชี", "วิศวกรด้านฝึกอบรม", "รายชื่อพนักงานปัจจุบัน"):
        assert fact in decision.answer


@pytest.mark.parametrize("previous", [None, "G1 สูงเท่าไหร่", "ผมอยากรู้จักบริษัท ABC"])
def test_unclear_staff_question_asks_which_company(previous):
    decision = classify_keyword_reply("พนักงานมีตำแน่งไหนบ้าง", previous_message=previous)
    assert decision.kind == "protected"
    assert decision.answer == CLARIFY_STAFF_COMPANY


def test_staff_examples_offer_the_job_ads_as_sources():
    decision = classify_keyword_reply("พนักงานของบริษัท ออโตไดแด็กติก ขอแหล่งอ้างอิง")
    assert decision.kind == "prepared"
    assert "https://www.autodidactic.co.th/index.php?route=content/category&path=4" in decision.answer
    assert "https://jobbkk.com/jobs/detail/30499/720983" in decision.answer
    assert "https://www.jobbkk.com/jobs/detail/30499/718246" in decision.answer


@pytest.mark.parametrize("question", [
    "ผู้บริหารของบริษัทออโตไดแด็กติกคือใคร",
    "ผู้บริหารคือใคร",
    "ใครเป็นผู้บริหารครับ",
    "กรรมการผู้จัดการคือใคร",
    "ผู้ บริหาร ของ บริษัท คือ ใคร ครับ",
    "Auto Didactic managing director คือใคร",
    "ผู้บริหารออโต ไดแด็กติกคืออะไร",
])
def test_management_answer_identifies_role_and_dated_evidence(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert decision.rule_ids == ("company_management",)
    assert "ฉัตรชัย สมิตกาญจน์" in decision.answer
    assert "กรรมการผู้จัดการ" in decision.answer
    assert decision.answer.startswith("ผู้บริหารบริษัท ออโต ไดแด็กติก จำกัด คือ")
    assert "ตามข่าว" not in decision.answer
    assert "มทร." not in decision.answer
    assert "เจ้าของ" not in decision.answer


def test_management_provenance_keeps_publication_date_separate_from_verification():
    rule = next(rule for rule in load_responses()["rules"] if rule["id"] == "company_management")
    assert rule["source"] == "https://eng.cmu.ac.th/?p=57163"
    assert date.fromisoformat(rule["source_published_at"]) == date(2026, 9, 4)
    assert date.fromisoformat(rule["verified_at"]) >= date.fromisoformat(rule["source_published_at"])


@pytest.mark.parametrize("question", [
    "ผู้บริหารบริษัทออโตไดแด็กติกแต่งตั้งมากี่ปี",
    "ผู้บริหารบริษัทออโตไดแด็กติกเป็นรุ่นที่เท่าไร",
    "ผู้บริหารบริษัทออโตไดแด็กติกแต่งตั้งมากี่ปี รุ่นที่เท่าไร",
    "คุณฉัตรชัย สมิตกาญจน์ ได้รับแต่งตั้งเมื่อไหร่",
    "ฉัตรชัย สมิตกาญจน์ เป็นผู้บริหารรุ่นที่สองหรือเปล่า",
    "ผู้บริหารบริษัทดำรงตำแหน่งมากี่ปีครับ",
])
def test_management_background_answers_only_the_known_parts(question):
    decision = classify_keyword_reply(question)
    assert decision.rule_ids == ("company_management_background",)
    assert decision.answer.startswith("ผู้บริหารบริษัท ออโต ไดแด็กติก จำกัด คือคุณฉัตรชัย สมิตกาญจน์")
    assert "ปีที่ได้รับแต่งตั้งและลำดับรุ่นของผู้บริหารยังไม่มีข้อมูลยืนยัน" in decision.answer
    assert "2543" not in decision.answer
    assert "2569" not in decision.answer
    assert "ตามข่าว" not in decision.answer


@pytest.mark.parametrize("question", [
    "บริษัทออโตไดแด็กติกขายสินค้าอะไรบ้าง",
    "บริษัท ออโต ไดแด็กติก มีผลิตภัณฑ์อะไรบ้างครับ",
    "มีผลิตภัณฑ์อะไรบ้าง",
    "สินค้าของบริษัทมีอะไรบ้าง",
    "บริษัทออโต ไดแด็กติกมีอะไรบ้าง",
    "บริษัทออโตไดแด็กติกมีอะไรบ้างครับ",
    "ออโต้ ไดแด็กติก มีอะไรบ้าง",
    "Auto Didactic มีอะไรบ้าง",
    "บริษัทมีอะไรบ้าง",
    "บริษัท มี อะไรขาย บ้าง",
    "บริษัทมีอะไรขาย",
    "บริษัท ออโต ไดแด็กติก มีอะไรขายบ้างครับ",
    "บริษัทมีชุดฝึกอะไรบ้าง",
    "ชุดฝึกอะไร",
    "ชุดฝึก มีอะไรบ้าง",
    "แล้วชุดฝึกมีอะไรบ้างครับ",
    "ชุดฝึกมีแบบไหนบ้าง",
    "มีชุดฝึกแบบไหนบ้าง",
    "แล้วมีชุดฝึกอะไรบ้างครับ",
])
def test_product_overview_includes_training_fields_and_named_examples(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert decision.rule_ids == ("company_products",)
    for fact in ["นิวแมติกส์", "ไฮดรอลิกส์", "DOBOT", "Hanback", "Automation Studio"]:
        assert fact in decision.answer


def test_named_brand_catalog_beats_general_company_product_list():
    decision = classify_keyword_reply("บริษัทมีสินค้า DOBOT รุ่นอะไรบ้าง")
    assert decision.kind == "prepared"
    assert decision.rule_ids == ("company_dobot_catalog",)
    assert "MG400" in decision.answer
    assert "CR COBOT" in decision.answer


@pytest.mark.parametrize("question, rule_id, expected_fact", [
    ("บริษัทออโตไดแด็กติกมีสินค้า DOBOT Magician Lite คืออะไร", "company_dobot_magician_lite", "ประถม"),
    ("DOBOT Magician คืออะไร", "company_dobot_magician", "พิมพ์สามมิติ"),
    ("DOBOT MG400 รับน้ำหนักได้เท่าไหร่", "company_dobot_mg400", "750 กรัม"),
    ("AIoT Autocar คืออะไร", "company_aiot_autocar", "Python 3"),
    ("AIoT SerBOT รวม LiDAR หรือไม่", "company_aiot_serbot", "อุปกรณ์เสริม"),
    ("FAS 7 Station มีกี่สถานี", "company_fas_stations", "7 สถานี"),
    ("บริษัทมีชุดฝึกระบบอัตโนมัติอะไรบ้าง", "company_mpu_mps", "MPU-B Plus"),
    ("บริษัทมีซอฟต์แวร์อะไรบ้าง", "company_automation_studio", "Automation Studio"),
])
def test_specific_product_question_returns_matching_model_facts(question, rule_id, expected_fact):
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert decision.rule_ids == (rule_id,)
    assert expected_fact in decision.answer


def test_magician_lite_does_not_inherit_magician_tool_capabilities():
    answer = classify_keyword_reply("DOBOT Magician Lite ใช้งานอย่างไร").answer
    assert "ประถม" in answer
    assert "พิมพ์สามมิติ" not in answer
    assert "แกะสลักเลเซอร์" not in answer


@pytest.mark.parametrize("question", [
    "บริษัท Google ผู้บริหารคือใคร",
    "บริษัท Google ขาย DOBOT ไหม",
    "บริษัท Google ขายสินค้า Hanback อะไรบ้าง",
    "บริษัทมีผู้ถือหุ้นชื่ออะไร",
    "ใครเป็นเจ้าของบริษัทออโตไดแด็กติก",
    "ใครเป็นเจ้าของบริษัท",
    "CEO ของบริษัทออโตไดแด็กติกคือใคร",
    "บริษัทมีอีเมลส่วนตัวผู้บริหารอะไร",
    "บริษัทออโตไดแด็กติกติดต่อทาง e mail ส่วนตัวของผู้บริหารได้ไหม",
    "บริษัท Google มีอีเมลอะไร",
    "DOBOT MG400 ราคาปัจจุบันเท่าไหร่",
    "บริษัทมีสต็อก DOBOT Magician ไหม",
    "Hanback รับประกันกี่ปี",
])
def test_unsupported_company_claims_do_not_receive_related_but_wrong_facts(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "protected"
    assert decision.answer == CANNOT_ANSWER


@pytest.mark.parametrize("product", [
    "DOBOT", "Hanback", "Automation Studio", "FAS", "MPU", "MPS",
    "Mechatronic Kit", "AIoT Autocar", "SerBOT", "Magician Lite", "MG400", "PyC Basic",
    "CR COBOT", "SA3-400", "SA6-600", "IoT Smart Server Plus", "AI Nvidia RoboEX nano",
])
def test_standalone_product_names_protect_unknown_specs_from_general_ai(product):
    decision = classify_keyword_reply(f"{product} กินไฟกี่วัตต์")
    assert decision.kind == "protected"


def test_fas_overview_uses_confirmed_station_details_only():
    decision = classify_keyword_reply("FAS 7 Station มีสถานีอะไรบ้าง")
    assert decision.rule_ids == ("company_fas_stations",)
    assert "ทั้งหมด 7 สถานี" in decision.answer
    assert "กล้อง Vision" in decision.answer
    assert "AS/RS" in decision.answer
    assert "คัดแยก" not in decision.answer
    assert "สายพานลำเลียง" not in decision.answer


@pytest.mark.parametrize("question", [
    "FAS สถานี 6 ทำอะไร", "FAS 7 Station สถานีที่ 7 คืออะไร", "เอฟเอเอสสถานีที่หกทำอะไร",
])
def test_unconfirmed_fas_station_details_do_not_fall_back_to_the_overview(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "protected"
    assert decision.answer == CANNOT_ANSWER
    assert decision.answer == CANNOT_ANSWER


@pytest.mark.parametrize("question", ["AI คืออะไร", "IoT คืออะไร", "พลังงานทดแทนคืออะไร"])
def test_product_catalog_does_not_protect_generic_science_terms(question):
    assert classify_keyword_reply(question).kind == "unmatched"


@pytest.mark.parametrize("question, rule_id, fact", [
    ("พันธกิจของบริษัทออโตไดแด็กติกคืออะไรครับ", "company_mission", "อุตสาหกรรม 4.0"),
    ("Auto Didactic เน้นลูกค้ากลุ่มไหน", "company_education_audience", "รัฐและเอกชน"),
    ("บริษัทผลิตสินค้าเองไหม", "company_manufacturer", "ผู้ผลิตและตัวแทนจำหน่าย"),
    ("บริษัทมีเทคโนโลยี EV หรือไม่", "company_ev", "EV"),
    ("บริษัทเกี่ยวข้องกับโลจิสติกส์ไหม", "company_logistics", "โลจิสติกส์"),
    ("บริษัทมีบริการหลังการขายไหม", "company_aftersales", "ขอบเขตบริการ"),
    ("บริษัทมีชุดฝึกนิวแมติกส์ไหม", "company_pneumatic", "นิวแมติกส์"),
    ("บริษัทมีชุดฝึกไฮดรอลิกส์ไหม", "company_hydraulic", "ไฮดรอลิก"),
    ("บริษัทมีชุดฝึกไฟฟ้าไหม", "company_electrical", "ไฟฟ้า"),
    ("บริษัทมีชุดฝึกอิเล็กทรอนิกส์ไหม", "company_electronics", "อิเล็กทรอนิกส์"),
    ("บริษัทมีชุดฝึกเครื่องกลไหม", "company_mechanical", "เครื่องกล"),
    ("บริษัทมีชุดฝึกเมคคาทรอนิกส์หรือไม่", "company_mechatronics", "Mechatronic Kit"),
    ("บริษัทมีชุดฝึกพลังงานทดแทนไหม", "company_renewable", "พลังงานทดแทน"),
    ("บริษัทมีบริการติดตั้งไหม", "company_installation", "ติดตั้ง"),
    ("บริษัทมีสาธิตการใช้งานไหม", "company_demonstration", "สาธิต"),
    ("บริษัทเคยอบรม AI และ IoT ไหม", "company_training_topics", "2565"),
    ("บริษัทเคยส่งมอบ Cobot ที่ไหน", "company_cobot_delivery", "หมู่บ้านจอมบึง"),
    ("บริษัทเคยส่งมอบห้องปฏิบัติการที่สุรนารีไหม", "company_lab_delivery", "2564"),
    ("เว็บไซต์ของบริษัทคืออะไร", "company_website", "www.autodidactic.co.th"),
    ("ขอเบอร์แฟกซ์บริษัทค่ะ", "company_fax", "02-332-9372"),
    ("บริษัทใช้รหัสไปรษณีย์อะไร", "company_postcode", "10260"),
    ("บริษัทอยู่เขตอะไร", "company_location_area", "พระโขนง"),
    ("MPU มีรุ่นอะไรบ้าง", "company_mpu_models", "MPU-C Plus และ MPU-D"),
    ("บริษัทมี MPS สถานีไหนบ้าง", "company_mps_stations", "Sorting"),
    ("สมัครอบรมกับบริษัทอย่างไร", "company_training_schedule", "02-311-2717"),
    ("ขอเบอร์โทร บริษัท ออโต ไดแด็กติก", "company_phone", "02-311-2717"),
    ("ติดต่อบริษัทอย่างไรก็ได้", "company_contact", "02-311-2717"),
    ("ติดต่อบริษัทยังไงก็ได้ครับ", "company_contact", "www.autodidactic.co.th"),
    ("แล้วติดต่อบริษัทยังไง", "company_contact", "02-311-2717"),
    ("ขอช่องทางติดต่อบริษัทหน่อย", "company_contact", "www.autodidactic.co.th"),
    ("ขอช่องทางติดต่อบริษัทหน่อย", "company_contact", "ad@autodidactic.co.th"),
    ("ขออีเมล์บริษัท ออโต้ไดแด๊กติกครับ", "company_email", "ad@autodidactic.co.th"),
    ("บริษัท มี e mail อะไร", "company_email", "ad@autodidactic.co.th"),
    ("ติดต่อบริษัทผ่านเว็บได้ไหม", "company_contact_form", "แบบฟอร์ม"),
    ("สมัครงานกับบริษัทยังไง", "company_career", "ต่อ 128"),
    ("ขอรายละเอียด MPU-D", "company_mpu_d", "4 แกน"),
    ("MPU-B กับ MPU-B Plus ต่างกันยังไง", "company_mpu_b_comparison", "อินเวอร์เตอร์"),
    ("MPS Sorting ใช้ทำอะไร", "company_mps_sorting", "3 ราง"),
    ("FAS สถานี 4 ทำอะไร", "company_fas_station_4", "กล้อง Vision"),
    ("DOBOT Magician มีชุดสายพานไหม", "company_dobot_conveyor", "ปรับความเร็ว"),
    ("AIoT SerBot PrimeX คืออะไร", "company_serbot_primex", "160 องศา"),
    ("PyC Basic คืออะไร", "company_pyc_basic", "Python"),
    ("บริษัทเคยอบรม PLC ไหม", "company_plc_workshop", "23 มีนาคม 2569"),
    ("บริษัทส่งมอบอะไรให้วิทยาลัยเทคนิคราชบุรี", "company_ratchaburi_delivery", "17 ถึง 18 มิถุนายน 2564"),
])
def test_expanded_company_questions_select_specific_sourced_answers(question, rule_id, fact):
    decision = classify_keyword_reply(question)
    assert decision.kind == "prepared"
    assert decision.rule_ids == (rule_id,)
    assert fact in decision.answer


@pytest.mark.parametrize("question", [
    "บริษัท Google มีชุดฝึกไฟฟ้าไหม", "บริษัท ABC มีบริการติดตั้งไหม",
    "ขอเบอร์แฟกซ์บริษัท Google", "บริษัทอื่นมีเทคโนโลยี EV หรือไม่",
    "บริษัทออโตไดแด็กติกมีพนักงานกี่คน", "บริษัทออโตไดแด็กติกเปิดอบรมราคาเท่าไหร่",
    "บริษัท Google มีอะไรบ้าง", "บริษัทอื่นมีอะไรบ้าง",
    "ติดต่อบริษัท Google ยังไงก็ได้",
    "บริษัท ออโต มีอะไรบ้าง", "บริษัท ABC มีชุดฝึกอะไรบ้าง",
])
def test_expanded_catalog_keeps_unknown_company_claims_protected(question):
    decision = classify_keyword_reply(question)
    assert decision.kind == "protected"
    assert decision.answer == CANNOT_ANSWER
