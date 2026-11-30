
from collections.abc import Iterable
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
from threading import Lock

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from faster_whisper.transcribe import Segment
from faster_whisper.vad import VadOptions, get_speech_timestamps
from huggingface_hub.errors import LocalEntryNotFoundError

from ..knowledge import THAI_AUTO_SPELLINGS, THAI_COMPANY_NAME, THAI_COMPANY_VARIANTS
from ..settings import BACKEND_DIR, Settings, get_settings

_model_lock = Lock()

ENGLISH_CONFIDENCE = 0.90
GREETING_LOGPROB_MARGIN = 0.10
THAI_GREETING_LOGPROB = -0.25
NO_SPEECH_PROBABILITY = 0.6
NO_SPEECH_LOGPROB_FLOOR = -0.65
GREETING_PUNCTUATION = " .,!?:…"
THAI_GREETINGS = {"สวัสดี", "สวัสดีครับ", "สวัสดีค่ะ", "หวัดดี", "หวัดดีครับ", "หวัดดีค่ะ"}
POSSIBLE_COMPANY_NAME = re.compile(
    rf"{THAI_AUTO_SPELLINGS}\s*(?:ได|ใด|แด|[ดต]า)[ก-ฮะ-๎ \t]{{1,12}}?ติ๊?ก"
)
SAMPLE_RATE = 16000
SPEECH_CONTEXT_SAMPLES = SAMPLE_RATE


def format_greeting(text: str) -> str:
    greeting = text.strip(GREETING_PUNCTUATION).casefold()
    if greeting in {"hello", "เฮลโหล", "เฮลโล", "ฮัลโหล", "ฮัลโล", "ฮาโหล", "ฮาโล"}:
        return "Hello"
    if greeting in {"hi", "ไฮ", "ฮาย", "ฮัย"}:
        return "Hi"
    return text


def format_robot_names(text: str) -> str:
    # Normalize explicit spellings of the model name only. "กี่วัน" is a real
    # duration question and must never be replaced with G1 by a text rule.
    return re.sub(
        r"(?<![a-z0-9])(?:g\s*1|จี\s*(?:วัน|หนึ่ง|1))(?![a-z0-9])",
        "G1", text, flags=re.IGNORECASE,
    )


def select_language(model: WhisperModel, audio, settings: Settings) -> str | None:
    if settings.stt_language == "auto":
        return None
    if settings.stt_language != "thai_first":
        return settings.stt_language

    detected, probability, _ = model.detect_language(audio=audio)
    # Short Thai phrases can be mistaken for Indonesian/Vietnamese or romanized
    # English. Keep Thai unless the audio is confidently detected as English.
    if detected == "en" and probability >= ENGLISH_CONFIDENCE:
        return "en"
    return "th"


@lru_cache(maxsize=1)
def get_model():
    settings = get_settings()
    options = {
        "device": settings.stt_device,
        "compute_type": settings.stt_compute_type,
        "cpu_threads": settings.stt_cpu_threads,
    }
    model_name = settings.stt_model
    # Resolve local model folders from the project, regardless of server cwd.
    model_path = BACKEND_DIR.parent / Path(model_name)
    if model_path.is_dir():
        model_name = str(model_path)
    try:
        # A cached model must work even when the external speech service is offline.
        return WhisperModel(model_name, local_files_only=True, **options)
    except LocalEntryNotFoundError:
        return WhisperModel(model_name, **options)


def warm_up_model(model: WhisperModel) -> None:
    if model.model.device != "cuda":
        return
    # Initialize CUDA/cuDNN kernels at startup instead of on the first question.
    # This synthetic silence is not a user recording; its result is discarded.
    segments, _ = model.transcribe(
        np.zeros(16000, dtype=np.float32),
        language="th", task="transcribe", beam_size=5, max_new_tokens=1,
        temperature=0.0, without_timestamps=True, condition_on_previous_text=False,
        vad_filter=False,
    )
    for _ in segments:
        pass


def _speech_segments(segments: Iterable[Segment]) -> list[Segment]:
    # Brief background sounds can pass the VAD. Discard weak transcriptions
    # when the decoder also reports a high probability of no speech.
    return [
        segment for segment in segments
        if segment.no_speech_prob < NO_SPEECH_PROBABILITY
        or segment.avg_logprob >= NO_SPEECH_LOGPROB_FLOOR
    ]


def transcribe_audio(
    audio_bytes: bytes,
    suffix: str = ".webm",
) -> str:
    # Decode directly from memory; do not save microphone input to disk.
    with _model_lock:
        settings = get_settings()
        with BytesIO(audio_bytes) as source:
            audio = decode_audio(source, sampling_rate=SAMPLE_RATE)
        if not len(audio):
            return ""
        speech = get_speech_timestamps(
            audio, VadOptions(threshold=0.5, min_speech_duration_ms=200)
        )
        if not speech:
            return ""
        # Keep pauses and context in the original waveform, while excluding
        # long stretches of noise before and after the detected speech.
        start = max(0, speech[0]["start"] - SPEECH_CONTEXT_SAMPLES)
        end = speech[-1]["end"] + SPEECH_CONTEXT_SAMPLES
        audio = audio[start:end]
        model = get_model()
        language = select_language(model, audio, settings)
        # Conversation is unrestricted. Company names must not bias every
        # utterance; a spelling hint is applied only when explicitly configured.
        prompt = settings.stt_initial_prompt.strip() or None
        hotwords = settings.stt_hotwords.strip() or None
        decode_options = {
            "task": "transcribe",
            "beam_size": 5,
            "vad_filter": False,
            "without_timestamps": True,
            "condition_on_previous_text": False,
            "repetition_penalty": 1.1,
        }
        segments, _ = model.transcribe(
            audio, language=language, initial_prompt=prompt, hotwords=hotwords, **decode_options,
        )
        segments = _speech_segments(segments)
        text = " ".join(segment.text.strip() for segment in segments).strip()

        # Thai Whisper sometimes renders an English greeting as “สวัสดี”.
        # Check the audio again only for an isolated, ambiguous greeting.
        if (
            language != "en" and len(segments) == 1
            and text.strip(GREETING_PUNCTUATION) in THAI_GREETINGS
            and segments[0].avg_logprob < THAI_GREETING_LOGPROB
        ):
            thai_score = segments[0].avg_logprob
            if prompt or hotwords:
                unprompted, _ = model.transcribe(audio, language="th", **decode_options)
                unprompted = _speech_segments(unprompted)
                if len(unprompted) == 1:
                    greeting = format_greeting(unprompted[0].text)
                    if greeting in {"Hello", "Hi"}:
                        return greeting
                    thai_score = unprompted[0].avg_logprob
            english, _ = model.transcribe(audio, language="en", **decode_options)
            english = _speech_segments(english)
            if len(english) == 1:
                greeting = format_greeting(english[0].text)
                if greeting in {"Hello", "Hi"} and (
                    english[0].avg_logprob > thai_score + GREETING_LOGPROB_MARGIN
                ):
                    return greeting
        # Retry only a plausible mishearing of the full name. Keep the
        # unprompted transcription of everything outside the name.
        possible_name = POSSIBLE_COMPANY_NAME.search(text)
        if language != "en" and possible_name and not THAI_COMPANY_VARIANTS.search(text):
            hinted, _ = model.transcribe(audio, language=language, hotwords=THAI_COMPANY_NAME, **decode_options)
            hinted_text = " ".join(segment.text.strip() for segment in _speech_segments(hinted))
            if THAI_COMPANY_VARIANTS.search(hinted_text):
                text = text[:possible_name.start()] + THAI_COMPANY_NAME + text[possible_name.end():]

        text = THAI_COMPANY_VARIANTS.sub(
            lambda match: f"บริษัท {THAI_COMPANY_NAME}" if match[1] else THAI_COMPANY_NAME, text,
        )
        return format_greeting(format_robot_names(text))
