# Unitree G1 Thai Voice Chatbot

เว็บแชตภาษาไทยที่ใช้ Next.js และ FastAPI ถอดเสียงด้วย faster-whisper ใช้คำตอบที่เตรียมไว้หรือ Ollama แล้วอ่านคำตอบด้วย MakHamTTS หรือ Edge TTS

- [ติดตั้งและเริ่มใช้งาน](README.th.md) ใช้ Ubuntu 22.04, Python 3.10 และ Node.js 20.9 ขึ้นไป ตั้งค่าจาก `backend/.env.example` และ `frontend/.env.example`
- [ซ้อมท่าสวัสดีในตัวจำลอง](simulator/README.md) มีท่าที่เซฟเป็น JSONใน `backend/data`

บน Windows เปิดเว็บและ backend จากโฟลเดอร์โปรเจกต์ด้วย PowerShell

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/server.ps1 -Action Start -Wait
```

เปิด <http://localhost:3000> แล้วลองพูด “สูงเท่าไหร่” หรือ “บริษัทออโตไดแด็กติกมีอะไรบ้าง” เว็บจะรอให้เสียงดังเกินเสียงพื้นหลังต่อเนื่องก่อนส่งไปตรวจเสียงพูด

การส่งเสียงไปลำโพง G1 ใช้ตัวส่งเสียง SDK2 ผ่าน DDS ตั้ง `ROBOT_AUDIO_ENABLED=false` ไว้ระหว่างทดสอบเว็บ ตัวจำลองและท่าไหว้ในเว็บใช้สำหรับดูตัวอย่างบนคอม

ความคืบหน้าเพิ่มเติมอยู่ใน [PROJECT_STATUS.md](PROJECT_STATUS.md) และ [Issue #1](https://github.com/pleumsomkiat/Portfolio/issues/1)

## แหล่งดาวน์โหลด SDK และโมเดล

- โหลด Inspire Hand SDK และ Unitree SDK2 Python ที่ระบุเวอร์ชันไว้ด้วย `git submodule update --init --recursive`
- โมเดลถอดเสียงออฟไลน์ที่ใช้กับ G1 คือ [Thai Whisper Distil Large v3 สำหรับ CTranslate2](https://huggingface.co/devkubnet/whisper-th-distill-ct2) ดาวน์โหลดไฟล์ `config.json`, `model.bin`, `preprocessor_config.json`, `tokenizer.json` และ `vocabulary.json` จาก commit `ac77eac5786e0eaa0fbd54d4471986e7fa2bb340` ลงใน `.runtime/models/whisper-th-distill-ct2` แล้วตั้ง `STT_MODEL=.runtime/models/whisper-th-distill-ct2` ใน `backend/.env`
- วิธีโหลดโมเดลเสียงผู้ชาย MakHamTTS อยู่ใน [คู่มือติดตั้งภาษาไทย](README.th.md)
