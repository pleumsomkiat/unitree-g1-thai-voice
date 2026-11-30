import pytest

from backend.app.services.tts import MAKHAM_PHONETIC_OVERRIDES, _prepare_makham_text


@pytest.mark.parametrize(("text", "expected"), [
    (
        "ผมคือ Unitree G1 ครับ ผมตอบคำถามทั่วไปแบบสั้น ๆ และเล่ารายละเอียดเกี่ยวกับตัวผม",
        "ผมคือ ยูนิทรี จีวัน ครับ ผมตอบคำถามทั่วไปแบบสั้นสั้น และเล่ารายละเอียดเกี่ยวกับตัวผม",
    ),
    ("ลองพูดช้าๆ แล้วค่อย ๆ ถามครับ", "ลองพูดช้าช้า แล้วค่อยค่อย ถามครับ"),
    ("ผมใช้ LiDAR ตรวจระยะ 10 เมตรครับ", "ผมใช้ ไลดาร์ ตรวจระยะ 10 เมตรครับ"),
    (
        "ตัวอย่างมี FAS 7 Station, MPU, MPS, แขนกล DOBOT, ชุดฝึก AI และ IoT ของ Hanback และ Automation Studio ครับ",
        "ตัวอย่างมี เอฟ เอ เอส เจ็ด สเตชัน, เอ็ม พี ยู, เอ็ม พี เอส, แขนกล โดบอท, "
        "ชุดฝึก เอ ไอ และ ไอ โอ ที ของ ฮันแบ็ก และ ออโตเมชัน สตูดิโอ ครับ",
    ),
    ("DOBOT Magician  Lite รองรับ AI/IoT", "โดบอท มะจิเชียน ไลต์ รองรับ เอ ไอ และ ไอ โอ ที"),
    ("G1 และ G12 ใช้ SDK2 แต่ main.py และ email ยังอ่านตามตัวสะกด",
     "จีวัน และ G12 ใช้ เอส ดี เค ทู แต่ main.py และ email ยังอ่านตามตัวสะกด"),
])
def test_makham_prepares_repeated_words_and_robot_terms(text, expected):
    pytest.importorskip("pythainlp")
    assert _prepare_makham_text(text) == expected


def test_makham_keeps_unitree_as_three_syllables():
    module = pytest.importorskip("pythaitts.pretrained.fastthaig2p.g2p")
    phonemes = module.G2P(custom_dict=MAKHAM_PHONETIC_OVERRIDES).convert(
        _prepare_makham_text("ผมคือ Unitree G1 ครับ")
    )
    assert "/juː˧.niʔ˦˥.tʰriː˧/" in phonemes
