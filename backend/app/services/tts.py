from __future__ import annotations

import asyncio
from dataclasses import dataclass
from functools import lru_cache
import io
from pathlib import Path
import re
import subprocess
from threading import Lock
from uuid import uuid4
import wave

from ..settings import Settings


PROJECT_ROOT = Path(__file__).resolve().parents[3]
PATTARA_SCRIPT = PROJECT_ROOT / "scripts" / "synthesize_pattara.ps1"
MAKHAM_MALE_ASSETS = PROJECT_ROOT / ".runtime" / "models" / "makham-male" / "fastthaig2p_model"
MAKHAM_LOCK = Lock()
# Keep the consonant cluster in ทรี together in MakHam's phoneme conversion.
MAKHAM_PHONETIC_OVERRIDES = {"ยูนิทรี": "/juː˧.niʔ˦˥.tʰriː˧/"}
THAI_PRONUNCIATIONS = {
    "unitree": "ยูนิทรี",
    "g1": "จีวัน",
    "edu": "อีดียู",
    "lidar": "ไลดาร์",
    "dobot": "โดบอท",
    "hanback": "ฮันแบ็ก",
    "automation studio": "ออโตเมชัน สตูดิโอ",
    "magician lite": "มะจิเชียน ไลต์",
    "magician": "มะจิเชียน",
    "fas 7 station": "เอฟ เอ เอส เจ็ด สเตชัน",
    "fas": "เอฟ เอ เอส",
    "mpu": "เอ็ม พี ยู",
    "mps": "เอ็ม พี เอส",
    "mg400": "เอ็ม จี สี่ร้อย",
    "mg 400": "เอ็ม จี สี่ร้อย",
    "ai/iot": "เอ ไอ และ ไอ โอ ที",
    "aiot": "เอ ไอ โอ ที",
    "iot": "ไอ โอ ที",
    "ai": "เอ ไอ",
    "autocar": "ออโตคาร์",
    "serbot": "เซอร์บอท",
    "pyc basic": "พี วาย ซี เบสิก",
    "sdk2": "เอส ดี เค ทู",
    "sdk": "เอส ดี เค",
    "dds": "ดี ดี เอส",
    "wifi": "ไวไฟ",
    "wi-fi": "ไวไฟ",
    "bluetooth": "บลูทูธ",
    "usb": "ยู เอส บี",
}
PRONUNCIATION_TERMS = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(
        re.escape(term).replace(r"\ ", r"\s+")
        for term in sorted(THAI_PRONUNCIATIONS, key=len, reverse=True)
    ) + r")(?![a-z0-9])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TtsResult:
    mp3_path: str | None
    status: str


def _synthesize_pattara(text: str, output: Path) -> None:
    script = subprocess.run(
        ["wslpath", "-w", str(PATTARA_SCRIPT)], check=True, capture_output=True, timeout=5,
    ).stdout.decode("utf-8").strip()
    wav = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
        input=text.encode("utf-8"), check=True, capture_output=True, timeout=30,
    ).stdout
    if not wav.startswith(b"RIFF"):
        raise RuntimeError("Pattara ไม่ได้ส่งเสียงรูปแบบ WAV")
    _save_mp3(wav, output)


def _prepare_makham_text(text: str) -> str:
    spoken = PRONUNCIATION_TERMS.sub(
        lambda match: THAI_PRONUNCIATIONS[" ".join(match[0].lower().split())], text,
    )
    if "ๆ" in spoken:
        from pythainlp.util import expand_maiyamok

        # Expand by Thai word boundaries before the TTS wrapper repeats whole unspaced phrases.
        spoken = "".join(expand_maiyamok(re.sub(r"[^\S\r\n]+(?=ๆ)", "", spoken)))
    return spoken


@lru_cache(maxsize=1)
def _get_makham(voice: str, speed: float):
    from pythaitts import TTS

    if voice == "newvoice_male":
        return TTS(
            pretrained="makham",
            model_path=MAKHAM_MALE_ASSETS / "kokoro_thai.onnx",
            config_path=MAKHAM_MALE_ASSETS / "config.json",
            voicepack_path=MAKHAM_MALE_ASSETS / "newvoice_male.npy",
            speaker_idx=voice,
            speed=speed,
            intra_op_threads=2,
            custom_dict=MAKHAM_PHONETIC_OVERRIDES,
        )
    return TTS(
        pretrained="makham_paradee",
        speed=speed,
        intra_op_threads=2,
        custom_dict=MAKHAM_PHONETIC_OVERRIDES,
    )


def preload_makham(settings: Settings) -> None:
    _get_makham(settings.makham_voice, settings.makham_speed)


def _makham_pcm(text: str, voice: str, speed: float) -> bytes:
    import numpy as np

    try:
        audio = _get_makham(voice, speed).tts(text, speaker_idx=voice, return_type="waveform")
    except ValueError as exc:
        if "phonemes; max" not in str(exc):
            raise
        from pythainlp.tokenize import word_tokenize

        words = word_tokenize(text, engine="newmm", keep_whitespace=True)
        midpoint = len(words) // 2
        if not midpoint:
            raise
        return _makham_pcm("".join(words[:midpoint]), voice, speed) + _makham_pcm(
            "".join(words[midpoint:]), voice, speed
        )
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def _synthesize_makham(text: str, output: Path, voice: str, speed: float) -> None:
    spoken = _prepare_makham_text(text)
    with MAKHAM_LOCK:
        pcm = _makham_pcm(spoken, voice, speed)
    if not pcm:
        raise RuntimeError("MakHamTTS ไม่ได้ส่งข้อมูลเสียง")

    wav = io.BytesIO()
    with wave.open(wav, "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    _save_mp3(wav.getvalue(), output)


def _save_mp3(wav: bytes, output: Path) -> None:
    mp3 = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
         "-codec:a", "libmp3lame", "-q:a", "5", "-f", "mp3", "pipe:1"],
        input=wav, check=True, capture_output=True, timeout=15,
    ).stdout
    if not mp3:
        raise RuntimeError("แปลงเสียงเป็น MP3 ไม่สำเร็จ")

    pending = output.with_suffix(".part")
    try:
        pending.write_bytes(mp3)
        pending.replace(output)
    finally:
        pending.unlink(missing_ok=True)


async def synthesize_thai(text: str, settings: Settings) -> TtsResult:
    provider = settings.tts_provider.lower().strip()
    if provider == "off":
        return TtsResult(None, "ปิด TTS")
    if provider == "unitree":
        return TtsResult(None, "ใช้ Unitree native TTS (ไม่มีไฟล์เสียงสำหรับ browser)")
    if provider not in {"edge", "makham", "pattara"}:
        return TtsResult(None, "TTS_PROVIDER ต้องเป็น edge, makham, pattara, unitree หรือ off")

    try:
        output = settings.audio_dir / f"{uuid4().hex}.mp3"
        # Keep requests bounded; this endpoint is a chat voice response, not long-form TTS.
        text = text[:1800]
        if provider == "makham":
            await asyncio.to_thread(
                _synthesize_makham, text, output, settings.makham_voice, settings.makham_speed
            )
            return TtsResult(str(output), "สร้างเสียงภาษาไทยแบบออฟไลน์ด้วย MakHamTTS แล้ว")
        if provider == "pattara":
            await asyncio.to_thread(_synthesize_pattara, text, output)
            return TtsResult(str(output), "สร้างเสียงภาษาไทยด้วย Microsoft Pattara แล้ว")

        import edge_tts

        await edge_tts.Communicate(text, settings.edge_tts_voice).save(str(output))
        return TtsResult(str(output), "สร้างเสียงภาษาไทยด้วย Edge TTS แล้ว")
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
        return TtsResult(None, f"สร้างเสียงไม่สำเร็จ: {detail[-320:] or exc}")
    except Exception as exc:  # TTS failure must not hide a valid chat answer.
        return TtsResult(None, f"สร้างเสียงไม่สำเร็จ: {exc}")
