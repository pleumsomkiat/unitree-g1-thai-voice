"""Choose prepared answers and answer simple date questions from the clock."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from typing import Literal
import unicodedata
from zoneinfo import ZoneInfo

from ..knowledge import mentions_other_robot, normalize_text

RESPONSES_PATH = Path(__file__).resolve().parents[2] / "knowledge" / "responses_th.json"
MANAGED_RULE_PREFIX = "managed_"
NOT_UNDERSTOOD = "ไม่เข้าใจคำถามครับ"
CANNOT_ANSWER = "ขออภัยครับ ผมยังไม่ทราบคำตอบสำหรับคำถามนี้ครับ"
CLARIFY_TOPIC = "ผมยังไม่แน่ใจว่าต้องการข้อมูลเรื่องไหนครับ ช่วยระบุคำถามอีกนิดได้ไหมครับ"
COMPANY_PROFILE_INTENT = re.compile(
    r"(?:ผม|ฉัน|หนู|เรา)?(?:อยากรู้จัก|อยากรู้เกี่ยวกับ|อยาก(?:ทราบ|ได้)ข้อมูล(?:ทั่วไป|คร่าวๆ)?(?:ของ)?"
    r"|(?:ช่วย)?(?:แนะนำ|เล่าเกี่ยวกับ))(?:บริษัท)?autodidactic(?:จำกัด)?"
    r"(?:ให้ฟัง|เพิ่มเติม|มากขึ้น|แบบสั้นๆ|คร่าวๆ)?"
)
COMPANY_NAME_QUESTION = re.compile(r"(?:บริษัท)?autodidactic(?:จำกัด|coltd)?")
STAFF_ROLES_INTENT = re.compile(
    r"(?:แล้ว)?(?:พนักงาน(?:(?:ของ)?บริษัท)?(?:มี)?ตำแห?น่ง(?:ไหน|อะไร|ใด)บ้าง"
    r"|(?:มี)?ตำแห?น่ง(?:ของ)?พนักงาน(?:มี)?(?:ไหน|อะไร|ใด)บ้าง)"
)
STAFF_ROLES_QUESTION = "พนักงานของบริษัทออโตไดแด็กติก"
CLARIFY_STAFF_COMPANY = "หมายถึงตำแหน่งพนักงานของบริษัท ออโต ไดแด็กติก หรือบริษัทอื่นครับ"
G1_NAMES = ("g1", "g 1", "จีวัน", "จี วัน", "จีหนึ่ง")
G1_QUESTION_KEY = re.compile(r"(?<![a-z0-9])(?:(?:unitree)?g1(?!\d)|จีวัน|จีหนึ่ง)")
G1_OTHER_VARIANT = re.compile(
    r"(?<![a-z0-9])(?:g\s*1|จี\s*(?:วัน|หนึ่ง))\s*"
    r"(?:\+|โปร(?!แกรม|เซส)|พลัส|[-–]?\s*(?:pro|plus|comp)(?![a-z0-9]))"
)
MODEL_AND_NUMBER_TOKENS = re.compile(r"[a-z]+|\d+")
SOURCE_REQUEST = re.compile(
    r"(?:ขอ|พร้อม)?(?:แหล่งอ้างอิง|แหล่งข้อมูล|ที่มาของข้อมูล|ที่มาข้อมูล|ขอที่มา|"
    r"เอาข้อมูลมาจากไหน|ข้อมูลมาจากไหน|อ้างอิงจากไหน|ลิงก์อ้างอิง|ลิงค์อ้างอิง)(?:ด้วย|หน่อย)?"
    r"|(?<![a-z0-9])(?:sources?|references?)(?![a-z0-9])"
)
RELATIVE_DAYS = (
    ("วันนี้", 0, ("วันนี้",)),
    ("พรุ่งนี้", 1, ("พรุ่งนี้", "วันพรุ่งนี้")),
    ("เมื่อวาน", -1, ("เมื่อวาน", "เมื่อวานนี้")),
)
DATE_QUESTIONS = dict.fromkeys(("วันอะไร", "วันที่เท่าไหร่", "วันที่เท่าไร"), ("วันนี้", 0))
DATE_QUESTIONS.update({
    form.format(alias): (label, offset)
    for label, offset, aliases in RELATIVE_DAYS
    for alias in aliases
    for form in (
        "{}วันอะไร", "{}วันอะไรนะ", "{}วันอะไรเหรอ", "{}วันอะไรล่ะ", "{}วันไหน",
        "{}คือวันอะไร", "{}เป็นวันอะไร", "{}ตรงกับวันอะไร", "วันอะไร{}",
        "{}วันที่เท่าไหร่", "{}วันที่เท่าไร", "{}วันที่เท่าใด", "{}วันที่อะไร",
        "{}คือวันที่เท่าไหร่", "{}ตรงกับวันที่เท่าไหร่", "วันที่เท่าไหร่{}", "ขอวันที่{}",
    )
})
THAI_WEEKDAYS = ("จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์")
THAI_MONTHS = (
    "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม",
)
TRAINING_KIT_MISHEARINGS = {
    "จุดฝึก", "จุดฝึกอะไร", "จุดฝึกอะไรบ้าง", "มีจุดฝึกอะไร", "มีจุดฝึกอะไรบ้าง",
    "จุดฝึกมีอะไรบ้าง", "จุดฝึกมีแบบไหนบ้าง",
}


@dataclass(frozen=True)
class KeywordDecision:
    """Keep routing intent separate from the Thai text returned to the user."""

    kind: Literal["prepared", "protected", "unmatched"]
    answer: str
    rule_ids: tuple[str, ...] = ()


def compact(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFC", text)
                   if unicodedata.category(char)[0] in {"L", "M", "N"})


def question_key(text: str) -> str:
    key = compact(normalize_text(text))
    # Polite endings and ASR word spacing do not change the question's intent.
    endings = ("นะครับ", "นะคับ", "ครับ", "ครัป", "ครป", "นะคะ", "ค่ะ", "คะ", "คับ", "ค้าบ", "หน่อย")
    while key:
        ending = next((ending for ending in endings if key.endswith(ending)), None)
        if ending is None:
            break
        key = key[:-len(ending)]
    return key


def contains_term(question: str, term: str) -> bool:
    term = normalize_text(term)
    if term.isascii():
        # G1 must not match G12; English words must not match word fragments.
        pattern = re.escape(term).replace(r"\ ", r"\s+")
        return re.search(r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])", question) is not None
    return compact(term) in compact(question)


def load_responses() -> dict:
    try:
        data = json.loads(RESPONSES_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
            raise ValueError("rules must be a list")
        for field in ("topics", "unavailable_keywords"):
            values = data.get(field)
            if not isinstance(values, list) or any(not isinstance(value, str) or not compact(value) for value in values):
                raise ValueError(f"{field} must contain non-empty strings")
        seen = set()
        for rule in data["rules"]:
            if not isinstance(rule, dict) or not isinstance(rule.get("id"), str) or not rule["id"].strip() or rule["id"] in seen:
                raise ValueError("each rule needs a unique id")
            seen.add(rule["id"])
            if not isinstance(rule.get("answer"), str) or not rule["answer"].strip():
                raise ValueError("each rule needs an answer")
            if not isinstance(rule.get("priority", 0), int):
                raise ValueError("priority must be an integer")
            for field in ("subjects", "keywords", "questions"):
                values = rule.get(field, [])
                if not isinstance(values, list) or any(not isinstance(value, str) or not compact(value) for value in values):
                    raise ValueError(f"{field} must contain non-empty strings")
            if not rule.get("questions") and not rule.get("keywords"):
                raise ValueError("each rule needs questions or keywords")
        return data
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError("อ่านรายการคีย์เวิร์ดและคำตอบไม่ได้ กรุณาตรวจ responses_th.json") from exc


def is_generic_company_product_question(message: str, subjects: list[str]) -> bool:
    """Accept complete unnamed-company questions, not a named firm's catalog.

    A brand match alone cannot establish which company sells it. Exact catalog
    questions are checked separately; these templates cover brand substitutions
    such as 'บริษัทมีสินค้า DOBOT รุ่นอะไรบ้าง' without treating arbitrary text
    after 'บริษัท' as this company's name.
    """
    key = question_key(message)
    prefix = (
        r"(?:บริษัท(?:นี้|ของคุณ|ของเรา)?(?:มี|ขาย|จำหน่าย)"
        r"(?:สินค้า|ผลิตภัณฑ์|ชุดฝึก|แขนกล)?(?:ของ|ยี่ห้อ)?"
        r"|(?:สินค้า|ผลิตภัณฑ์|ชุดฝึก)(?:ของ)?บริษัท(?:นี้)?(?:มี|เป็น)?)"
    )
    suffix = r"(?:(?:รุ่น)?(?:อะไรบ้าง|อะไร|ไหนบ้าง|ไหน|บ้าง|ไหม|หรือไม่|หรือเปล่า)|กี่รุ่น)"
    return any(re.fullmatch(prefix + re.escape(question_key(subject)) + suffix, key)
               is not None for subject in subjects)


def correct_company_training_followup(message: str, previous_message: str | None) -> str:
    if previous_message and question_key(message) in TRAINING_KIT_MISHEARINGS:
        previous = classify_keyword_reply(previous_message)
        if previous.kind == "prepared" and previous.rule_ids in {
            ("company_training",), ("company_products",), ("company_profile",),
        }:
            return re.sub(r"จุด\s*ฝึก", "ชุดฝึก", message, count=1)
    return message


def closest_scoped_questions(key: str, rules: list[dict], prefix: str) -> list[dict]:
    """Allow a small spelling error inside an explicitly named subject."""
    is_robot_question = prefix == "robot_"
    if is_robot_question:
        # A G1-specific query can match a prepared short question about G1.
        key = G1_QUESTION_KEY.sub("", key)
    question_length = len(key.removesuffix("จำกัด").replace("autodidactic", ""))
    if question_length < 8 or len(key) > 90:
        return []

    closest = {}
    best_distance = 1 if question_length < 20 else 2
    tokens = MODEL_AND_NUMBER_TOKENS.findall(key)
    for rule in rules:
        if not rule["id"].startswith(prefix):
            continue
        for text in rule.get("questions", []):
            candidate = question_key(text)
            if is_robot_question:
                candidate = G1_QUESTION_KEY.sub("", candidate)
            if abs(len(candidate) - len(key)) > best_distance:
                continue
            if MODEL_AND_NUMBER_TOKENS.findall(candidate) != tokens:
                continue
            edits = SequenceMatcher(None, key, candidate, autojunk=False).get_opcodes()
            distance = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in edits if op != "equal")
            if distance < best_distance:
                best_distance = distance
                closest.clear()
            if distance == best_distance:
                closest[rule["id"]] = rule
    return list(closest.values())


def classify_keyword_reply(message: str, *, previous_message: str | None = None) -> KeywordDecision:
    catalog = load_responses()
    managed_key = question_key(message)
    for rule in catalog["rules"]:
        if rule["id"].startswith(MANAGED_RULE_PREFIX) and any(
            managed_key == question_key(question) for question in rule["questions"]
        ):
            return KeywordDecision("prepared", rule["answer"], (rule["id"],))

    question = normalize_text(message)
    requests_sources = SOURCE_REQUEST.search(question) is not None
    question = SOURCE_REQUEST.sub(" ", question).strip()
    question = correct_company_training_followup(question, previous_message)
    key = question_key(question)
    if not key:
        if requests_sources:
            return KeywordDecision("protected", "ต้องการแหล่งอ้างอิงเรื่องใดครับ กรุณาระบุหัวข้อที่ต้องการครับ")
        return KeywordDecision("protected", NOT_UNDERSTOOD)

    date_question = DATE_QUESTIONS.get(key.removeprefix("แล้ว"))
    if date_question is not None:
        label, offset = date_question
        today = datetime.now(ZoneInfo("Asia/Bangkok")).date()
        date = today + timedelta(days=offset)
        weekday = THAI_WEEKDAYS[date.weekday()]
        month = THAI_MONTHS[date.month - 1]
        answer = f"{label}วัน{weekday}ที่ {date.day} {month} {date.year + 543} ครับ"
        if requests_sources:
            answer += " ใช้เวลาระบบตามเขตเวลาไทยครับ"
        return KeywordDecision("prepared", answer)

    known_topic = any(contains_term(question, term) for term in catalog["topics"])
    if mentions_other_robot(question):
        return KeywordDecision("protected", CANNOT_ANSWER)
    other_g1_variant = G1_OTHER_VARIANT.search(question) is not None
    requires_exact_question = other_g1_variant or (known_topic and any(
        contains_term(question, term) for term in catalog["unavailable_keywords"]
    ))

    company_reference = contains_term(question, "บริษัท") or contains_term(question, "company")
    named_company = contains_term(question, "autodidactic")
    if STAFF_ROLES_INTENT.fullmatch(key):
        previous = classify_keyword_reply(previous_message) if previous_message else None
        if not previous or previous.kind != "prepared" or not any(
            rule_id.startswith("company_") for rule_id in previous.rule_ids
        ):
            return KeywordDecision("protected", CLARIFY_STAFF_COMPANY)
        key = question_key(STAFF_ROLES_QUESTION)
    elif (previous_message and COMPANY_NAME_QUESTION.fullmatch(key)
          and STAFF_ROLES_INTENT.fullmatch(question_key(previous_message))):
        key = question_key(STAFF_ROLES_QUESTION)
    elif COMPANY_PROFILE_INTENT.fullmatch(key):
        key = question_key("ขอข้อมูลบริษัทออโตไดแด็กติก")

    matches = []
    recognized_keyword = False
    for rule in catalog["rules"]:
        if rule["id"].startswith(MANAGED_RULE_PREFIX):
            continue
        keyword_match = any(contains_term(question, term) for term in rule.get("keywords", []))
        recognized_keyword |= keyword_match
        subjects = rule.get("subjects", [])
        subject_match = not subjects or any(contains_term(question, term) for term in subjects)
        exact_question = any(
            key == question_key(text) and (
                not other_g1_variant or G1_OTHER_VARIANT.search(normalize_text(text)) is not None
            )
            for text in rule.get("questions", [])
        )
        # A curated answer may cover a restricted fact or a specific variant.
        # A keyword match alone cannot verify either of those details.
        if requires_exact_question and not exact_question:
            continue
        if (rule["id"].startswith("company_") and company_reference and not named_company
                and not exact_question and not is_generic_company_product_question(question, subjects)):
            # Never use Auto Didactic's product listing to answer about another
            # named or ambiguous company, even if that brand is in our catalog.
            continue
        if exact_question or (keyword_match and subject_match):
            matches.append(rule)

    if matches:
        priority = max(rule.get("priority", 0) for rule in matches)
        selected = [rule for rule in matches if rule.get("priority", 0) == priority]
    elif requires_exact_question:
        return KeywordDecision("protected", CANNOT_ANSWER)
    else:
        named_g1 = any(contains_term(question, name) for name in G1_NAMES)
        selected = []
        if named_company and not named_g1:
            selected = closest_scoped_questions(key, catalog["rules"], "company_")
        elif named_g1 and not company_reference and not named_company:
            selected = closest_scoped_questions(key, catalog["rules"], "robot_")

    if not selected:
        if requests_sources:
            return KeywordDecision("protected", "ยังไม่มีแหล่งอ้างอิงที่บันทึกไว้สำหรับคำถามนี้ครับ")
        answer = CANNOT_ANSWER if known_topic or recognized_keyword else NOT_UNDERSTOOD
        return KeywordDecision("protected" if known_topic else "unmatched", answer)
    answers = {rule["answer"].strip() for rule in selected}
    # Do not choose an arbitrary intent when several different answers match.
    if len(answers) != 1:
        return KeywordDecision("protected", NOT_UNDERSTOOD if matches else CLARIFY_TOPIC,
                               tuple(rule["id"] for rule in selected))
    if requests_sources:
        sources = []
        for rule in selected:
            for source in [rule.get("source"), *rule.get("sources", [])]:
                if isinstance(source, str) and source.startswith(("https://", "http://")) and source not in sources:
                    sources.append(source)
        if not sources:
            return KeywordDecision("protected", "ยังไม่มีแหล่งอ้างอิงที่บันทึกไว้สำหรับคำถามนี้ครับ")
        return KeywordDecision("prepared", "แหล่งอ้างอิงสำหรับข้อมูลที่ถามครับ\n" + "\n".join(sources),
                               tuple(rule["id"] for rule in selected))
    return KeywordDecision("prepared", answers.pop(), tuple(rule["id"] for rule in selected))


def answer_from_keywords(message: str) -> str:
    return classify_keyword_reply(message).answer
