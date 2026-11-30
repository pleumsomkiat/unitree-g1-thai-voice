import asyncio
import json

from backend.app import main
from backend.app.models import ChatRequest
from backend.app.services.robot_audio import ROBOT_AUDIO_SENT
from backend.app.services.tts import TtsResult


def test_stream_yields_answer_before_synthesizing_or_playing_audio(monkeypatch):
    calls = []

    async def answer(**kwargs):
        return "คำตอบภาษาไทยครับ"

    async def synthesize(text, settings):
        calls.append("synthesize")
        return TtsResult("/local/reply.mp3", "audio ready")

    async def deliver(**kwargs):
        assert kwargs["mp3_path"] == "/local/reply.mp3"
        calls.append("deliver")
        return ROBOT_AUDIO_SENT

    monkeypatch.setattr(main, "generate_reply", answer)
    monkeypatch.setattr(main, "synthesize_thai", synthesize)
    monkeypatch.setattr(main, "deliver_to_robot", deliver)

    async def check():
        response = await main.chat(ChatRequest(message="ถาม"), stream=True)
        stream = response.body_iterator
        assert json.loads(await anext(stream)) == {"type": "answer", "answer": "คำตอบภาษาไทยครับ"}
        assert calls == []
        event = json.loads(await anext(stream))
        assert event["type"] == "audio"
        assert event["audio_url"] == "/audio/reply.mp3"
        assert event["robot_played"] is True
        assert calls == ["synthesize", "deliver"]
        assert [item async for item in stream] == []

    asyncio.run(check())
