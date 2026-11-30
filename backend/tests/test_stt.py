from io import BytesIO
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from backend.app.services import stt
from backend.app.settings import Settings


def wav_bytes(audio):
    with BytesIO() as buffer:
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        return buffer.getvalue()


def segment(text, avg_logprob=-0.1, no_speech_prob=0.1):
    return SimpleNamespace(text=text, avg_logprob=avg_logprob, no_speech_prob=no_speech_prob)


@pytest.mark.parametrize("signal", ["silence", "tone", "noise"])
def test_non_speech_is_not_decoded_into_a_question(monkeypatch, signal):
    audio = np.zeros(32000, dtype=np.float32)
    if signal == "tone":
        audio = 0.1 * np.sin(2 * np.pi * 440 * np.arange(32000) / 16000)
    elif signal == "noise":
        audio = np.random.default_rng(42).normal(0, 0.01, 32000)
    monkeypatch.setattr(stt, "get_model", lambda: pytest.fail("Non-speech reached Whisper"))
    assert stt.transcribe_audio(wav_bytes(audio), ".wav") == ""


@pytest.mark.parametrize("text, no_speech_prob, avg_logprob, expected", [
    ("บริษัทออโต", 0.82, -0.85, ""),
    ("บริษัทออโต", 0.12, -0.85, "บริษัทออโต"),
    ("บริษัทออโต้ ไดเด็กติก", 0.82, -0.85, ""),
    ("บริษัทออโต้ ไดเด็กติกขายอะไรครับ", 0.12, -0.25, "บริษัท ออโต ไดแด็กติกขายอะไรครับ"),
    ("บริษัทอมตาไดเร็กติก", 0.12, -0.25, "บริษัท ออโต ไดแด็กติก"),
    ("บริษัทออโต ดายเดิก ติ๊ก", 0.12, -0.25, "บริษัท ออโต ไดแด็กติก"),
    ("บริษัท ออ โต ตาย เด็ก ติ๊ก มีสินค้าอะไรบ้าง", 0.12, -0.25,
     "บริษัท ออโต ไดแด็กติก มีสินค้าอะไรบ้าง"),
    ("ออโต้ ได แด็ก ติก", 0.12, -0.25, "ออโต ไดแด็กติก"),
    ("ระบบออโต้สำหรับเด็กคืออะไร", 0.12, -0.25, "ระบบออโต้สำหรับเด็กคืออะไร"),
    ("ไฮ", 0.82, -0.18, "Hi"),
])
def test_transcription_filters_noise_and_formats_recognized_names(
    monkeypatch, text, no_speech_prob, avg_logprob, expected,
):
    settings = Settings(_env_file=None, stt_language="th")
    monkeypatch.setattr(stt, "get_settings", lambda: settings)
    monkeypatch.setattr(stt, "decode_audio", lambda *args, **kwargs: np.zeros(16000))
    monkeypatch.setattr(stt, "get_speech_timestamps", lambda *args: [{"start": 0, "end": 4000}])

    class Model:
        def transcribe(self, audio, **options):
            return iter([segment(text, avg_logprob, no_speech_prob)]), None

    monkeypatch.setattr(stt, "get_model", lambda: Model())
    assert stt.transcribe_audio(b"recording") == expected


@pytest.mark.parametrize("first, hinted, expected", [
    (
        "บริษัทออโตแดเล็กติ๊ก ตั้งอยู่ที่ไหน",
        "บริษัทออโตไดแด็กติก อยู่จังหวัดอะไร",
        "บริษัท ออโต ไดแด็กติก ตั้งอยู่ที่ไหน",
    ),
    (
        "ออโต้ ใด แบ็ค ติ๊กอยู่ที่ไหน",
        "ออโต ไดแด็กติกอยู่ที่ไหน",
        "ออโต ไดแด็กติกอยู่ที่ไหน",
    ),
    (
        "บริษัท ออ โต ตาย เดเล็ก ติ๊ก อยู่ที่ไหน",
        "บริษัท ออโต ไดแด็กติก ก่อตั้งเมื่อไหร่",
        "บริษัท ออโต ไดแด็กติก อยู่ที่ไหน",
    ),
    (
        "ออโต ไดรักติกอยู่ที่ไหน",
        "อยู่ที่ไหน",
        "ออโต ไดรักติกอยู่ที่ไหน",
    ),
    ("บริษัทอมตะตั้งอยู่ที่ไหน", None, "บริษัทอมตะตั้งอยู่ที่ไหน"),
    ("บริษัทออโต", None, "บริษัทออโต"),
    ("ประตูออโต้ติดตั้งยังไง", None, "ประตูออโต้ติดตั้งยังไง"),
    ("กี่วันถึงจะส่งของ", None, "กี่วันถึงจะส่งของ"),
])
def test_company_hint_retries_only_a_plausible_full_name(monkeypatch, first, hinted, expected):
    settings = Settings(_env_file=None, stt_language="th")
    monkeypatch.setattr(stt, "get_settings", lambda: settings)
    monkeypatch.setattr(stt, "decode_audio", lambda *args, **kwargs: np.zeros(16000))
    monkeypatch.setattr(stt, "get_speech_timestamps", lambda *args: [{"start": 0, "end": 4000}])
    calls = []

    class Model:
        def transcribe(self, audio, **options):
            calls.append(options.get("hotwords"))
            return iter([segment(first if len(calls) == 1 else hinted)]), None

    monkeypatch.setattr(stt, "get_model", lambda: Model())
    assert stt.transcribe_audio(b"recording") == expected
    assert calls == ([None, "ออโต ไดแด็กติก"] if hinted is not None else [None])


@pytest.mark.parametrize("configured_prompt, expected_prompt", [
    ("", None), ("   ", None), ("  คำศัพท์ที่ผู้ดูแลระบุ  ", "คำศัพท์ที่ผู้ดูแลระบุ"),
])
def test_general_conversation_has_no_implicit_company_prompt(monkeypatch, configured_prompt, expected_prompt):
    settings = Settings(_env_file=None, stt_language="th", stt_initial_prompt=configured_prompt)
    monkeypatch.setattr(stt, "get_settings", lambda: settings)
    # The second of quiet audio after the VAD bounds stays with the utterance.
    monkeypatch.setattr(stt, "get_speech_timestamps", lambda *args: [{"start": 0, "end": 16000}])

    class Model:
        def transcribe(self, audio, **options):
            assert options["initial_prompt"] == expected_prompt
            assert len(audio) == 32000
            return iter([segment(" วันนี้อยากกินข้าวอะไรดี ")]), None

    monkeypatch.setattr(stt, "get_model", lambda: Model())
    result = stt.transcribe_audio(wav_bytes(np.ones(32000) * 0.02), ".wav")
    assert result == "วันนี้อยากกินข้าวอะไรดี"


def test_long_nonspeech_tails_are_excluded_without_removing_internal_pauses(monkeypatch):
    audio = np.linspace(-0.1, 0.1, 16000 * 9, dtype=np.float32)
    settings = Settings(_env_file=None, stt_language="th")
    monkeypatch.setattr(stt, "get_settings", lambda: settings)
    monkeypatch.setattr(stt, "decode_audio", lambda *args, **kwargs: audio)
    monkeypatch.setattr(stt, "get_speech_timestamps", lambda *args: [
        {"start": 32000, "end": 40000},
        {"start": 64000, "end": 72000},
    ])

    class Model:
        def transcribe(self, clip, **options):
            np.testing.assert_array_equal(clip, audio[16000:88000])
            return iter([segment("สวัสดีครับ", avg_logprob=-0.02)]), None

    monkeypatch.setattr(stt, "get_model", lambda: Model())
    assert stt.transcribe_audio(b"recording") == "สวัสดีครับ"


@pytest.mark.parametrize("configured_hotwords, expected_hotwords", [
    ("", None), ("   ", None), ("  คำเฉพาะที่กำหนด  ", "คำเฉพาะที่กำหนด"),
])
def test_greeting_transcription_uses_only_explicit_hotwords(monkeypatch, configured_hotwords, expected_hotwords):
    settings = Settings(_env_file=None, stt_language="th", stt_hotwords=configured_hotwords)
    monkeypatch.setattr(stt, "get_settings", lambda: settings)
    monkeypatch.setattr(stt, "get_speech_timestamps", lambda *args: [{"start": 0, "end": 16000}])

    class Model:
        def transcribe(self, audio, **options):
            assert options["initial_prompt"] is None
            assert options["hotwords"] == expected_hotwords
            assert options["condition_on_previous_text"] is False
            return iter([segment(" ฮัลโหล ")]), None

    monkeypatch.setattr(stt, "get_model", lambda: Model())
    assert stt.transcribe_audio(wav_bytes(np.ones(16000) * 0.02), ".wav") == "Hello"


@pytest.mark.parametrize("text, expected", [
    ("เฮลโหล", "Hello"),
    ("ฮาโล", "Hello"),
    ("hello!", "Hello"),
    ("ไฮ", "Hi"),
    ("ฮาย", "Hi"),
    ("Hi.", "Hi"),
    ("สวัสดี", "สวัสดี"),
    ("ไฮโดรเจนคืออะไร", "ไฮโดรเจนคืออะไร"),
])
def test_greeting_formatting_preserves_other_speech(text, expected):
    assert stt.format_greeting(text) == expected


@pytest.mark.parametrize("thai_score, english_text, english_score, expected", [
    (-0.61, " Hello. ", -0.48, "Hello"),
    (-0.48, " Hi. ", -0.23, "Hi"),
    (-0.02, "Hello.", -0.36, "สวัสดีครับ"),
    (-0.61, "Sawasdee.", -0.37, "สวัสดีครับ"),
])
def test_ambiguous_greeting_needs_a_stronger_english_transcript(
    monkeypatch, thai_score, english_text, english_score, expected,
):
    settings = Settings(_env_file=None, stt_language="th", stt_hotwords="G1")
    monkeypatch.setattr(stt, "get_settings", lambda: settings)
    monkeypatch.setattr(stt, "get_speech_timestamps", lambda *args: [{"start": 0, "end": 16000}])

    class Model:
        def transcribe(self, audio, *, language, **options):
            if language == "th":
                if options.get("hotwords") == "G1":
                    return iter([segment("สวัสดีครับ", avg_logprob=max(thai_score, -0.30))]), None
                return iter([segment("สวัสดี", avg_logprob=thai_score)]), None
            assert language == "en"
            assert options.get("hotwords") is None
            return iter([segment(english_text, avg_logprob=english_score)]), None

    monkeypatch.setattr(stt, "get_model", lambda: Model())
    assert stt.transcribe_audio(wav_bytes(np.ones(16000) * 0.02), ".wav") == expected


@pytest.mark.parametrize("text, expected", [
    ("จีวันทำอะไรได้บ้าง", "G1ทำอะไรได้บ้าง"),
    ("จี วัน ทำอะไรได้บ้าง", "G1 ทำอะไรได้บ้าง"),
    ("จีหนึ่งทำอะไรได้บ้าง", "G1ทำอะไรได้บ้าง"),
    ("g 1 ทำอะไรได้บ้าง", "G1 ทำอะไรได้บ้าง"),
    ("อีกกี่วันจะได้ของ", "อีกกี่วันจะได้ของ"),
    ("กี่วันทำอะไรได้บ้าง", "กี่วันทำอะไรได้บ้าง"),
    ("ชีวันทำอะไรได้บ้าง", "ชีวันทำอะไรได้บ้าง"),
    ("G12 สูงเท่าไหร่", "G12 สูงเท่าไหร่"),
])
def test_model_name_formatting_keeps_duration_words_intact(text, expected):
    assert stt.format_robot_names(text) == expected
