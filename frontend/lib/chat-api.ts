// Use the web server's proxy so phones never call their own localhost:8000.
export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

const operations = {
  "/api/transcribe": {
    timeoutMs: 60_000,
    failure: "ถอดเสียงไม่สำเร็จ กรุณาลองใหม่",
    timeout: "รอถอดเสียงนานเกินไป กรุณาลองใหม่",
  },
  "/api/chat": {
    timeoutMs: 85_000,
    failure: "G1 ตอบกลับไม่สำเร็จ กรุณาลองใหม่",
    timeout: "รอคำตอบจาก G1 นานเกินไป กรุณาลองใหม่",
  },
};

export async function requestChatApi(
  path: keyof typeof operations,
  options: RequestInit,
  signal: AbortSignal,
): Promise<Record<string, unknown>> {
  signal.throwIfAborted();
  const operation = operations[path];
  const request = new AbortController();
  const cancel = () => request.abort();
  const timer = setTimeout(cancel, operation.timeoutMs);
  signal.addEventListener("abort", cancel, { once: true });

  try {
    const response = await fetch(`${API_BASE}${path}`, { ...options, signal: request.signal }).catch(() => {
      throw new Error("เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ กรุณาลองใหม่");
    });
    const body: unknown = await response.json().catch(() => null);
    request.signal.throwIfAborted();
    const data = body && typeof body === "object" && !Array.isArray(body)
      ? body as Record<string, unknown>
      : null;
    if (response.ok && data) return data;
    const detail = response.status < 500 && typeof data?.detail === "string" ? data.detail.trim() : "";
    throw new Error(detail || operation.failure);
  } catch (error) {
    signal.throwIfAborted();
    if (request.signal.aborted) throw new Error(operation.timeout);
    throw error;
  } finally {
    clearTimeout(timer);
    signal.removeEventListener("abort", cancel);
  }
}
