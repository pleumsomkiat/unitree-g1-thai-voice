import json

from fastapi.testclient import TestClient

from backend.app import main
from backend.app.services import keyword_reply
from backend.app.settings import Settings


def test_save_without_login_and_confirm_duplicate_replacement(tmp_path, monkeypatch):
    path = tmp_path / "responses_th.json"
    legacy = {
        "id": "general_legacy",
        "questions": ["สายรุ้งคืออะไร", "รุ้งเกิดจากอะไร"],
        "answer": "คำตอบเดิม",
    }
    path.write_text(json.dumps({"topics": [], "unavailable_keywords": [], "rules": [legacy]}), encoding="utf-8")
    monkeypatch.setattr(keyword_reply, "RESPONSES_PATH", path)
    settings = Settings(
        _env_file=None, ai_provider="keywords", tts_provider="off",
    )
    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(main, "get_model", lambda: None)

    question = "ปุ่มเลือกธีมอยู่ตรงไหน"
    response = {"question": question, "answer": "เปิดหน้าตั้งค่าครับ"}
    endpoint = "/api/knowledge/responses"
    with TestClient(main.app) as client:
        assert client.post(endpoint, json={**response, "answer": "   "}).status_code == 422
        assert client.post(endpoint, json=response).status_code == 200
        assert client.post("/api/chat", json={"message": question, "speak": False}).json()["answer"] == response["answer"]

        duplicate = {"question": "สายรุ้ง คืออะไรครับ?", "answer": "คำตอบใหม่"}
        conflict = client.post(endpoint, json=duplicate)
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["answer"] == legacy["answer"]
        revision = conflict.json()["detail"]["revision"]
        assert client.post(endpoint, json={**duplicate, "revision": revision}).status_code == 200
        assert client.post(endpoint, json={**duplicate, "revision": revision}).status_code == 409
        assert client.post("/api/chat", json={"message": "สายรุ้งคืออะไร", "speak": False}).json()["answer"] == duplicate["answer"]
        assert client.post("/api/chat", json={"message": "รุ้งเกิดจากอะไร", "speak": False}).json()["answer"] == legacy["answer"]
    assert json.loads(path.read_text(encoding="utf-8"))["rules"][0] == legacy
