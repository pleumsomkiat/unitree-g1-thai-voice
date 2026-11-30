import fcntl
from hashlib import sha256
import json
import os
from tempfile import NamedTemporaryFile
from uuid import uuid4

from fastapi import HTTPException

from . import keyword_reply


def save_answer(question: str, answer: str, revision: str | None) -> None:
    key = keyword_reply.question_key(question)
    if not key:
        raise HTTPException(422, "กรุณาระบุคำถามที่มีข้อความ")

    path = keyword_reply.RESPONSES_PATH
    try:
        with path.with_name(".responses_th.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            catalog = keyword_reply.load_responses()
            matches = [
                rule for rule in catalog["rules"]
                if any(keyword_reply.question_key(text) == key for text in rule.get("questions", []))
            ]
            managed = next((
                rule for rule in matches if rule["id"].startswith(keyword_reply.MANAGED_RULE_PREFIX)
            ), None)
            if matches:
                current_revision = sha256(json.dumps(matches, sort_keys=True).encode()).hexdigest()
                if revision != current_revision:
                    answers = [managed["answer"]] if managed else list(dict.fromkeys(
                        rule["answer"] for rule in matches
                    ))
                    raise HTTPException(409, {
                        "answer": "\n\n".join(answers),
                        "revision": current_revision,
                    })
            elif revision is not None:
                raise HTTPException(409, "รายการเปลี่ยนแปลงแล้ว กรุณากดบันทึกอีกครั้ง")

            if managed:
                managed["answer"] = answer
            else:
                catalog["rules"].append({
                    "id": f"{keyword_reply.MANAGED_RULE_PREFIX}{uuid4().hex}",
                    "questions": [question],
                    "answer": answer,
                })
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
                pending = path.with_name(os.path.basename(output.name))
                try:
                    json.dump(catalog, output, ensure_ascii=False, indent=2)
                    output.write("\n")
                    output.flush()
                    os.fsync(output.fileno())
                    os.replace(pending, path)
                finally:
                    pending.unlink(missing_ok=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(503, "บันทึกฐานความรู้ไม่สำเร็จ") from exc
