"use client";

import { useState, type FormEvent } from "react";
import styles from "./microphone.module.css";

type Duplicate = { answer: string; revision: string };

export default function KnowledgeSettings() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [duplicate, setDuplicate] = useState<Duplicate | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(revision?: string) {
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/api/knowledge/responses", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, answer, revision }),
      });
      const data = await response.json();
      if (response.status === 409 && typeof data.detail?.answer === "string") {
        setDuplicate(data.detail);
        return;
      }
      setDuplicate(null);
      if (!response.ok) {
        setMessage(typeof data.detail === "string" ? data.detail : "กรุณาตรวจข้อมูลที่กรอก");
        return;
      }
      setQuestion("");
      setAnswer("");
      setMessage("บันทึกแล้ว G1 ใช้คำตอบนี้ได้ทันที");
    } catch {
      setMessage("เชื่อมต่อระบบฐานความรู้ไม่สำเร็จ");
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submit();
  }

  return (
    <section className={styles.card} aria-labelledby="knowledge-title">
      <h2 id="knowledge-title">ฐานความรู้</h2>
      <form className={styles.knowledgeForm} onSubmit={save}>
        <label htmlFor="knowledge-question">คำถาม</label>
        <input id="knowledge-question" required maxLength={2000} value={question} disabled={busy}
          onChange={event => { setQuestion(event.target.value); setDuplicate(null); }} />
        <label htmlFor="knowledge-answer">คำตอบ</label>
        <textarea id="knowledge-answer" required maxLength={1800} rows={4} value={answer} disabled={busy}
          onChange={event => { setAnswer(event.target.value); setDuplicate(null); }} />
        <button type="submit" disabled={busy || !question.trim() || !answer.trim()}>บันทึก</button>
      </form>
      {duplicate && (
        <div className={styles.knowledgeForm} role="status">
          <strong>คำถามนี้มีอยู่แล้ว</strong>
          <p className={styles.transcript}>{duplicate.answer}</p>
          <button type="button" disabled={busy}
            onClick={() => void submit(duplicate.revision)}>ยืนยันแทนที่</button>
        </div>
      )}
      {message && <p className={styles.status} role="status">{message}</p>}
    </section>
  );
}
