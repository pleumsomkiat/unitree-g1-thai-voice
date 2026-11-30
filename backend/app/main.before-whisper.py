from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .models import ChatRequest, ChatResponse, HealthResponse
from .knowledge import build_knowledge_context
from .services.ai import generate_reply
from .services.robot_audio import deliver_to_robot
from .services.tts import synthesize_thai
from .settings import get_settings

settings = get_settings()
app = FastAPI(title="Unitree G1 Thai Chatbot API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.mount("/audio", StaticFiles(directory=str(settings.audio_dir)), name="audio")


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        ai_provider=settings.ai_provider,
        tts_provider=settings.tts_provider,
        robot_audio_enabled=settings.robot_audio_enabled,
    )


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        # ค้นหาข้อมูลจาก Knowledge Base
        knowledge_context = build_knowledge_context(request.message)

        # ส่งคำถามและข้อมูลให้ AI
        answer = await generate_reply(
            message=request.message,
            settings=settings,
            knowledge_context=knowledge_context,
        )

    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # หากผู้ใช้ไม่ต้องการเสียง
    if not request.speak:
        return ChatResponse(
            answer=answer,
            audio_status="ผู้ใช้ปิดการสร้างเสียง",
            robot_status="ไม่ส่งไปหุ่นยนต์เมื่อไม่ได้สร้างเสียง",
        )

    # สร้างเสียงภาษาไทย
    tts = await synthesize_thai(answer, settings)

    audio_url = (
        f"/audio/{Path(tts.mp3_path).name}"
        if tts.mp3_path
        else None
    )

    # ส่งเสียงไปยังลำโพงหุ่นยนต์ (เมื่อเปิดใช้งานเท่านั้น)
    robot_status = await deliver_to_robot(
        text=answer,
        mp3_path=tts.mp3_path,
        settings=settings,
    )

    return ChatResponse(
        answer=answer,
        audio_url=audio_url,
        audio_status=tts.status,
        robot_status=robot_status,
    )