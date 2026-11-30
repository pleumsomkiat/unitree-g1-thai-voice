
"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./voice.module.css";

type Message = {
  role: "user" | "assistant";
  text: string;
};

type ChatResponse = {
  answer: string;
  audio_url: string | null;
  audio_status: string;
  robot_status: string;
};

type RecognitionEvent = {
  results: ArrayLike<ArrayLike<{ transcript: string }>>;
};

type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
};

type RecognitionWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const SILENCE_MS = 3000;

export default function Home() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("กดไมโครโฟนเพื่อเริ่มพูด");
  const [hasAudio, setHasAudio] = useState(false);

  const recognitionRef = useRef<Recognition | null>(null);
  const transcriptRef = useRef("");
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const busyRef = useRef(false);
  const endRef = useRef<HTMLDivElement>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  useEffect(() => {
    return () => {
      if (silenceTimerRef.current) {
        clearTimeout(silenceTimerRef.current);
      }
      recognitionRef.current?.stop();
      audioRef.current?.pause();
    };
  }, []);

  function clearSilenceTimer() {
    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
  }

  async function sendMessage(message: string) {
    if (!message.trim() || busyRef.current) return;

    busyRef.current = true;
    setBusy(true);
    setStatus("G1 กำลังคิดคำตอบ...");
    setMessages((old) => [...old, { role: "user", text: message }]);

    try {
      const response = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, speak: true }),
      });

      const data = (await response.json()) as
        | ChatResponse
        | { detail?: string };

      if (!response.ok || !("answer" in data)) {
        throw new Error(
          "detail" in data
            ? data.detail ?? "Backend ทำงานผิดพลาด"
            : "ข้อมูลตอบกลับไม่ถูกต้อง"
        );
      }

      setMessages((old) => [
        ...old,
        { role: "assistant", text: data.answer },
      ]);

      if (data.audio_url) {
        const audio = new Audio(
          new URL(data.audio_url, API_BASE).toString()
        );

        audioRef.current?.pause();
        audioRef.current = audio;
        setHasAudio(true);
        setStatus("G1 กำลังพูด...");

        audio.onended = () => {
          setStatus("พร้อมรับคำถามใหม่");
        };

        try {
          await audio.play();
        } catch {
          setStatus("เบราว์เซอร์บล็อกเสียง กดเล่นเสียงซ้ำ");
        }
      } else {
        setStatus(data.audio_status);
      }
    } catch (error) {
      setStatus(
        error instanceof Error ? error.message : "เกิดข้อผิดพลาด"
      );
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function toggleMicrophone() {
    if (recognitionRef.current) {
      const recognition = recognitionRef.current;
      clearSilenceTimer();
      recognition.stop();
      setListening(false);

      const message = transcriptRef.current.trim();
      transcriptRef.current = "";

      // ถ้ากดหยุดเอง ให้ส่งข้อความที่พูดไว้
      if (message) {
        void sendMessage(message);
      } else {
        setStatus("หยุดรับเสียงแล้ว");
      }
      return;
    }

    if (busyRef.current) return;

    const speechWindow = window as RecognitionWindow;
    const SpeechRecognition =
      speechWindow.SpeechRecognition ??
      speechWindow.webkitSpeechRecognition;

    if (!SpeechRecognition) {
      setStatus("เบราว์เซอร์ไม่รองรับไมโครโฟน กรุณาใช้ Chrome");
      return;
    }

    audioRef.current?.pause();
    transcriptRef.current = "";
    clearSilenceTimer();

    const recognition = new SpeechRecognition();
    recognitionRef.current = recognition;

    recognition.lang = "th-TH";
    recognition.continuous = true;
    recognition.interimResults = true;

    let submitted = false;

    function submitTranscript() {
      if (submitted) return;

      const message = transcriptRef.current.trim();
      if (!message) return;

      submitted = true;
      clearSilenceTimer();
      recognition.stop();
      setListening(false);
      void sendMessage(message);
    }

    recognition.onresult = (event) => {
      if (submitted) return;

      let fullTranscript = "";

      for (let i = 0; i < event.results.length; i++) {
        fullTranscript +=
          (event.results[i][0]?.transcript ?? "") + " ";
      }

      transcriptRef.current = fullTranscript.trim();
      setStatus(`กำลังฟัง: ${transcriptRef.current}`);

      clearSilenceTimer();

      if (transcriptRef.current) {
        silenceTimerRef.current = setTimeout(
          submitTranscript,
          SILENCE_MS
        );
      }
    };

    recognition.onerror = (event) => {
      clearSilenceTimer();
      setListening(false);
      setStatus(`ไมโครโฟนมีปัญหา: ${event.error}`);
    };

    recognition.onend = () => {
      clearSilenceTimer();
      setListening(false);

      if (recognitionRef.current === recognition) {
        recognitionRef.current = null;
      }

      if (!submitted) {
        const message = transcriptRef.current.trim();

        if (message) {
          submitted = true;
          void sendMessage(message);
        } else {
          setStatus("กดไมโครโฟนเพื่อพูดอีกครั้ง");
        }
      }
    };

    try {
      recognition.start();
      setListening(true);
      setStatus("กำลังฟังเสียงภาษาไทย...");
    } catch {
      recognitionRef.current = null;
      setListening(false);
      setStatus("ไม่สามารถเปิดไมโครโฟนได้");
    }
  }

  return (
    <main className={styles.page}>
      <div className={styles.container}>
        <section className={styles.chatPanel}>
          <h2>Chat</h2>

          <div className={styles.messages}>
            {messages.length === 0 && (
              <p className={styles.empty}>
                บทสนทนาจะปรากฏที่นี่
              </p>
            )}

            {messages.map((message, index) => (
              <div
                key={index}
                className={
                  message.role === "user"
                    ? styles.userMessage
                    : styles.aiMessage
                }
              >
                <strong>
                  {message.role === "user" ? "คุณ" : "G1"}
                </strong>
                <p>{message.text}</p>
              </div>
            ))}

            {busy && <p>G1 กำลังตอบ...</p>}
            <div ref={endRef} />
          </div>
        </section>

        <section className={styles.voicePanel}>
          <h1>UNITREE G1 · THAI VOICE</h1>

          <button
            type="button"
            className={`${styles.micButton} ${
              listening ? styles.active : ""
            }`}
            onClick={toggleMicrophone}
            disabled={busy}
            aria-label={
              listening ? "หยุดรับเสียง" : "เริ่มพูดภาษาไทย"
            }
          >
            <svg
              viewBox="0 0 24 24"
              width="84"
              height="84"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <rect x="9" y="2" width="6" height="13" rx="3" />
              <path d="M5 10v2a7 7 0 0 0 14 0v-2" />
              <path d="M12 19v3M8 22h8" />
            </svg>
          </button>

          <p className={styles.status}>{status}</p>

          <button
            className={styles.replay}
            type="button"
            disabled={!hasAudio}
            onClick={() => {
              if (audioRef.current) {
                audioRef.current.currentTime = 0;
                setStatus("G1 กำลังพูด...");
                void audioRef.current.play().catch(() => {
                  setStatus("ไม่สามารถเล่นเสียงได้");
                });
              }
            }}
          >
            เล่นเสียงตอบซ้ำ
          </button>
        </section>
      </div>
    </main>
  );
}
