export type MicrophoneSession = { start(): Promise<void>; stop(): void; abort(): void };

export type MicrophoneInput = { deviceId: string; label: string };
const INPUT_PREFERENCE = "g1-microphone-device";
const STARTUP_LIMIT_MS = 15_000;
const CALIBRATION_MS = 320;
const MAX_WAIT_MS = 12_000;
const QUESTION_LIMIT_MS = 25_000;
const DIAGNOSTIC_LIMIT_MS = 60_000;
const END_SILENCE_MS = 1600;
const LEVEL_POLL_MS = 40;
const VOICE_WINDOW_SIZE = 8;
const VOICE_TAIL_RATIO = 0.38;

export function getPreferredMicrophone(): string {
  try { return window.localStorage.getItem(INPUT_PREFERENCE) ?? ""; }
  catch { return ""; }
}

export function setPreferredMicrophone(deviceId: string) {
  try { window.localStorage.setItem(INPUT_PREFERENCE, deviceId); }
  catch { /* The selected input still works when storage is unavailable. */ }
}

export function createSilenceDetector(startedAt: number) {
  const backgroundLevels: number[] = [];
  const recentLevels: number[] = [];
  let speechThreshold: number | undefined;
  let recentVoicePeak = 0;
  let lastVoiceAt = startedAt;
  let heardVoice = false;
  return (level: number, now: number): "calibrating" | "waiting" | "speaking" | "silence" | "empty" | "limit" => {
    const elapsed = now - startedAt;
    if (!heardVoice && elapsed >= MAX_WAIT_MS) return "empty";
    if (elapsed <= CALIBRATION_MS) {
      backgroundLevels.push(level);
      return "calibrating";
    }
    if (speechThreshold === undefined) {
      const sorted = backgroundLevels.sort((a, b) => a - b);
      const background = sorted[Math.floor(sorted.length / 2)] ?? 0;
      speechThreshold = Math.max(0.008, background * 2.5, background + 0.004);
    }
    // Once speech starts, quieter fluctuations above the room floor can still
    // be background noise. Use the recent speech peak to detect the tail.
    const voiceThreshold = Math.max(speechThreshold, recentVoicePeak * VOICE_TAIL_RATIO);
    // Thai syllables can dip below the threshold between voiced sounds.
    recentLevels.push(level);
    if (recentLevels.length > VOICE_WINDOW_SIZE) recentLevels.shift();
    if (level >= voiceThreshold) {
      const loudLevels = recentLevels.filter((sample) => sample >= voiceThreshold);
      if (loudLevels.length >= 3) {
        // A new steady sound can exceed the initial noise floor. Ignore a
        // single outlier in a longer run, such as a tap over a running fan.
        const sorted = loudLevels.sort((a, b) => a - b);
        const trim = sorted.length >= 5 ? 1 : 0;
        const peak = sorted[sorted.length - 1 - trim];
        if (peak - sorted[trim] >= Math.max(0.003, peak * 0.15)) {
          heardVoice = true;
          lastVoiceAt = now;
          recentVoicePeak = Math.max(peak, recentVoicePeak * 0.95);
        }
      }
    }
    if (!heardVoice) return "waiting";
    if (now - lastVoiceAt >= END_SILENCE_MS) return "silence";
    return elapsed >= QUESTION_LIMIT_MS ? "limit" : "speaking";
  };
}

export function createMicrophoneSession(callbacks: {
  onStart(): void;
  onStopping(): void;
  onComplete(blob: Blob, extension: string): void;
  onError(message: string): void;
  onInput?(input: MicrophoneInput): void;
  onLevel?(level: number): void;
  onReadyToSpeak?(): void;
}, options: { deviceId?: string; autoStop?: boolean } = {}): MicrophoneSession {
  const autoStop = options.autoStop !== false;
  let stream: MediaStream | null = null;
  let context: AudioContext | null = null;
  let recorder: MediaRecorder | null = null;
  let poll: ReturnType<typeof setInterval> | undefined;
  let tail: ReturnType<typeof setTimeout> | undefined;
  let startupTimer: ReturnType<typeof setTimeout> | undefined;
  let cancelStartup: (() => void) | undefined;
  let finished = false;
  let stopping = false;
  let speechReady = false;
  let detectedSpeech = false;

  function clearStartup() {
    clearTimeout(startupTimer);
    startupTimer = undefined;
    cancelStartup?.();
    cancelStartup = undefined;
  }

  function cleanup() {
    clearStartup();
    clearInterval(poll);
    clearTimeout(tail);
    if (recorder) {
      recorder.onstop = null;
      recorder.onerror = null;
      if (recorder.state !== "inactive") recorder.stop();
    }
    stream?.getTracks().forEach((track) => track.stop());
    if (context) void context.close().catch(() => {});
  }

  function fail(message: string) {
    if (finished) return;
    finished = true;
    cleanup();
    callbacks.onError(message);
  }

  function stop() {
    if (finished || stopping || !recorder) return;
    if (autoStop && !detectedSpeech) {
      fail("ยังไม่ได้ยินคำถาม กดไมค์แล้วพูดอีกครั้ง");
      return;
    }
    stopping = true;
    clearInterval(poll);
    callbacks.onStopping();
    tail = setTimeout(() => {
      if (recorder?.state === "recording") recorder.stop();
    }, 250);
  }

  const session = {
    async open() {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        fail("ไม่สามารถเปิดไมค์ได้ กรุณาใช้ Chrome ผ่าน localhost หรือ HTTPS");
        return;
      }
      try {
        // Resume in the click handler so browser audio activation is available.
        context = new AudioContext();
        await context.resume();
        if (finished) return;
        const openedStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            deviceId: options.deviceId ? { exact: options.deviceId } : undefined,
            channelCount: 1,
            // Keep the input waveform for transcription. Browser call effects
            // can gate syllables or boost clicks on a laptop microphone. The
            // conversation page pauses answer audio before it opens the mic.
            echoCancellation: false, noiseSuppression: false, autoGainControl: false,
          },
        });
        if (finished) {
          openedStream.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = openedStream;
        const input = stream.getAudioTracks()[0];
        callbacks.onInput?.({ deviceId: input.getSettings().deviceId ?? "", label: input.label });
        if (finished) return;

        const analyser = context.createAnalyser();
        analyser.fftSize = 2048;
        context.createMediaStreamSource(stream).connect(analyser);
        const samples = new Float32Array(analyser.fftSize);
        const mimeType = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]
          .find((type) => MediaRecorder.isTypeSupported(type));
        recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 128000 });
        const mime = recorder.mimeType;
        const extension = mime.includes("mp4") ? "mp4" : mime.includes("ogg") ? "ogg" : "webm";
        const chunks: Blob[] = [];
        recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
        recorder.onerror = () => fail("รับเสียงจากไมค์ไม่สำเร็จ กรุณาลองใหม่");
        recorder.onstop = () => {
          if (finished) return;
          // onstop follows the final dataavailable event; keep all audio chunks.
          const blob = new Blob(chunks, { type: mime });
          finished = true;
          cleanup();
          if (blob.size && (!autoStop || detectedSpeech)) callbacks.onComplete(blob, extension);
          else callbacks.onError("ยังไม่ได้รับเสียง กรุณากดไมค์แล้วพูดใหม่");
        };
        recorder.onstart = () => {
          if (finished) return;
          clearStartup();
          callbacks.onStart();
          if (finished) return;
          const startedAt = performance.now();
          const detect = createSilenceDetector(startedAt);
          poll = setInterval(() => {
            analyser.getFloatTimeDomainData(samples);
            let energy = 0;
            for (const sample of samples) energy += sample * sample;
            const level = Math.sqrt(energy / samples.length);
            callbacks.onLevel?.(level);
            const now = performance.now();
            if (!autoStop) {
              if (now - startedAt >= DIAGNOSTIC_LIMIT_MS) stop();
              return;
            }
            const state = detect(level, now);
            if (state === "calibrating") return;
            if (state === "empty") {
              fail("ยังไม่ได้ยินคำถาม กดไมค์แล้วพูดอีกครั้ง");
              return;
            }
            if (state === "limit") {
              fail("ยังจับจังหวะจบคำถามไม่ได้ กดไมค์แล้วลองถามสั้น ๆ อีกครั้ง");
              return;
            }
            if (!speechReady) {
              speechReady = true;
              callbacks.onReadyToSpeak?.();
            }
            if (state === "speaking") detectedSpeech = true;
            if (state === "silence") stop();
          }, LEVEL_POLL_MS);
        };
        recorder.start(250);
      } catch (error) {
        const denied = error instanceof DOMException && error.name === "NotAllowedError";
        const missing = error instanceof DOMException && ["NotFoundError", "OverconstrainedError"].includes(error.name);
        fail(denied ? "กรุณาอนุญาตไมโครโฟนในเบราว์เซอร์แล้วกดใหม่"
          : missing ? "ไม่พบไมค์ที่เลือก กรุณาเลือกอุปกรณ์ใหม่ในหน้าทดสอบไมค์"
          : "เปิดไมค์ไม่สำเร็จ กรุณาตรวจไมโครโฟนแล้วลองใหม่");
      }
    },
  };

  return {
    async start() {
      if (finished || startupTimer !== undefined || recorder) return;
      const cancelled = new Promise<void>((resolve) => { cancelStartup = resolve; });
      startupTimer = setTimeout(() => {
        fail("เปิดไมค์นานเกินไป กรุณาตรวจสิทธิ์ไมโครโฟนในเบราว์เซอร์แล้วกดใหม่");
      }, STARTUP_LIMIT_MS);
      await Promise.race([session.open(), cancelled]);
    },
    stop,
    abort() {
      if (finished) return;
      finished = true;
      cleanup();
    },
  };
}
