from __future__ import annotations

import asyncio
import math
import subprocess
from pathlib import Path
import wave

from ..settings import Settings

ROBOT_AUDIO_SENT = "ส่ง audio stream ไป G1 แล้ว"
_robot_playback_lock = asyncio.Lock()
_active_robot_playbacks: set[asyncio.Task[str]] = set()

async def deliver_to_robot(
    *, text: str, mp3_path: str | None, settings: Settings
) -> str:
    """Run the SDK2 bridge only after the explicit configuration safety gate."""
    if not settings.robot_audio_enabled:
        return "ปิดการส่งเสียงไปหุ่นยนต์ (ค่าปลอดภัยเริ่มต้น)"
    if not settings.robot_interface or not settings.robot_bridge_bin:
        return "ไม่ส่งไปหุ่นยนต์: ต้องตั้ง ROBOT_INTERFACE และ ROBOT_BRIDGE_BIN"

    bridge = Path(settings.robot_bridge_bin)
    if not bridge.is_file():
        return f"ไม่ส่งไปหุ่นยนต์: ไม่พบ bridge ที่ {bridge}"

    command = [str(bridge), "--interface", settings.robot_interface]
    if settings.robot_peer_ip:
        command.extend(["--peer", settings.robot_peer_ip])

    playback_timeout = 90
    if settings.tts_provider.lower() == "unitree":
        command.extend([
            "--native-text",
            text,
            "--speaker-id",
            str(settings.robot_speaker_id),
        ])
    elif mp3_path:
        wav_path = Path(mp3_path).with_suffix(".wav")
        try:
            await _run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    mp3_path,
                    "-af",
                    f"rubberband=tempo={settings.robot_audio_tempo}:pitch={settings.robot_audio_pitch}"
                    ":formant=preserved,loudnorm=I=-14:LRA=7:TP=-1.5",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(wav_path),
                ],
                timeout=45,
            )
            with wave.open(str(wav_path), "rb") as output:
                duration = output.getnframes() / output.getframerate()
            playback_timeout += math.ceil(duration)
        except (RuntimeError, OSError, wave.Error) as exc:
            return f"แปลงเสียงสำหรับ G1 ไม่สำเร็จ: {exc}"
        command.extend(["--wav", str(wav_path)])
    else:
        return "ไม่มีเสียงที่จะส่งไปหุ่นยนต์"

    playback = asyncio.create_task(_play_robot_audio(command, playback_timeout))
    _active_robot_playbacks.add(playback)
    playback.add_done_callback(_active_robot_playbacks.discard)
    # A closed browser tab must not let another reply interrupt a running stream.
    return await asyncio.shield(playback)


async def _play_robot_audio(command: list[str], timeout: int) -> str:
    async with _robot_playback_lock:
        try:
            await _run(command, timeout=timeout)
            return ROBOT_AUDIO_SENT
        except RuntimeError as exc:
            return f"ส่งเสียงไป G1 ไม่สำเร็จ: {exc}"


async def _run(command: list[str], timeout: int) -> None:
    def invoke() -> None:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()[-500:]
            raise RuntimeError(detail or f"exit code {completed.returncode}")

    try:
        await asyncio.to_thread(invoke)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc)) from exc
