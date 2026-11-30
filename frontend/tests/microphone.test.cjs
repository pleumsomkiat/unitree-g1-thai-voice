const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");
const ts = require("typescript");

const source = fs.readFileSync(path.join(__dirname, "../lib/microphone.ts"), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: {
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS,
} }).outputText;

function setup({ unavailable = false } = {}) {
  const requests = [], inputs = [], errors = [], completed = [];
  const intervals = new Set(), timers = new Set();
  let now = 0, stopped = false, recorder, inputLevel = 0;
  const track = { stop() { stopped = true; }, label: "USB microphone",
    getSettings() { return { deviceId: "usb-mic" }; } };
  const stream = { getTracks: () => [track], getAudioTracks: () => [track] };
  class Recorder {
    static isTypeSupported(type) { return type.startsWith("audio/webm"); }
    constructor(input, options) { this.state = "inactive"; this.mimeType = options.mimeType; recorder = this; }
    start() { this.state = "recording"; this.onstart?.(); }
    stop() {
      this.state = "inactive";
      this.ondataavailable?.({ data: new Blob(["end"]) });
      this.onstop?.();
    }
  }
  class Context {
    resume() { return Promise.resolve(); }
    close() { return Promise.resolve(); }
    createAnalyser() { return { fftSize: 2048, getFloatTimeDomainData(samples) { samples.fill(inputLevel); } }; }
    createMediaStreamSource() { return { connect() {} }; }
  }
  const exports = {};
  vm.runInNewContext(compiled, {
    exports, Blob, DOMException, AudioContext: Context, MediaRecorder: Recorder,
    navigator: { mediaDevices: { async getUserMedia(options) {
      requests.push(options);
      if (unavailable) throw new DOMException("Disconnected", "OverconstrainedError");
      return stream;
    } } },
    performance: { now: () => now },
    setInterval(fn) { intervals.add(fn); return fn; }, clearInterval(fn) { intervals.delete(fn); },
    setTimeout(fn) { timers.add(fn); return fn; }, clearTimeout(fn) { timers.delete(fn); },
  });
  const callbacks = {
    onStart() {}, onStopping() {}, onInput(input) { inputs.push(input); },
    onError(message) { errors.push(message); }, onComplete(blob) { completed.push(blob); },
  };
  return { api: exports, requests, inputs, errors, completed, callbacks,
    recorder: () => recorder, stopped: () => stopped,
    tick(time, level = 0) { now = time; inputLevel = level; for (const fn of [...intervals]) fn(); },
    flushTail() { for (const fn of [...timers]) { timers.delete(fn); fn(); } },
  };
}

test("selected microphone is used and the final audio chunk is kept", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks, { deviceId: "usb-mic" });
  await session.start();
  assert.equal(env.requests[0].audio.deviceId.exact, "usb-mic");
  assert.equal(env.inputs[0].label, "USB microphone");
  for (const time of [80, 160, 240, 320]) env.tick(time, 0.015);
  env.tick(360, 0.05);
  env.tick(400, 0.07);
  env.tick(440, 0.06);
  env.recorder().ondataavailable({ data: new Blob(["start-"]) });
  session.stop();
  env.flushTail();
  assert.equal(await env.completed[0].text(), "start-end");
  assert.equal(env.stopped(), true);
});

test("steady room noise and a single bump do not submit a question", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  for (let time = 80; time <= 4000; time += 80) {
    env.tick(time, time === 560 ? 0.2 : 0.018);
  }
  assert.equal(env.recorder().state, "recording");
  assert.equal(env.completed.length, 0);
  env.tick(12000, 0.018);
  assert.equal(env.stopped(), true);
  assert.equal(env.completed.length, 0);
});

test("a louder background starting after calibration is discarded without speech", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  for (let time = 40; time <= 320; time += 40) env.tick(time, 0.003);
  for (let time = 360; time <= 12000; time += 40) {
    const fanLevel = time % 80 === 0 ? 0.014 : 0.015;
    env.tick(time, time === 840 ? 0.2 : fanLevel);
  }
  env.flushTail();
  assert.equal(env.stopped(), true);
  assert.equal(env.completed.length, 0);
  assert.match(env.errors[0], /ยังไม่ได้ยินคำถาม/);
});

test("brief gaps between voiced sounds do not discard a question", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  for (let time = 40; time <= 320; time += 40) env.tick(time, 0.003);
  env.tick(360, 0.045);
  env.tick(400, 0.003);
  env.tick(440, 0.075);
  env.tick(480, 0.003);
  env.tick(520, 0.055);
  for (let time = 560; time <= 2200; time += 40) env.tick(time, 0.003);
  env.flushTail();
  assert.equal(env.stopped(), true);
  assert.equal(env.completed.length, 1);
  assert.deepEqual(env.errors, []);
});

test("short pauses keep the mic open and steady noise after speaking ends the question automatically", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  for (let time = 40; time <= 320; time += 40) env.tick(time, 0.003);
  env.tick(360, 0.045);
  env.tick(400, 0.075);
  env.tick(440, 0.055);
  for (let time = 480; time <= 1200; time += 40) env.tick(time, 0.003);
  env.flushTail();
  assert.equal(env.recorder().state, "recording");
  assert.equal(env.completed.length, 0);

  env.tick(1240, 0.032);
  env.tick(1280, 0.058);
  env.tick(1320, 0.044);
  for (let time = 1360; time <= 2160; time += 40) env.tick(time, 0.014);
  env.flushTail();
  assert.equal(env.recorder().state, "recording");
  for (let time = 2200; time <= 3280; time += 40) {
    env.tick(time, time % 80 === 0 ? 0.014 : 0.015);
  }
  env.flushTail();
  assert.equal(env.stopped(), true);
  assert.equal(env.completed.length, 1);
  assert.deepEqual(env.errors, []);
});

test("fluctuating background below the speaking level does not keep the mic open", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  for (let time = 40; time <= 320; time += 40) env.tick(time, 0.004);
  env.tick(360, 0.045);
  env.tick(400, 0.075);
  env.tick(440, 0.055);
  const background = [0.016, 0.023, 0.019, 0.027];
  for (let time = 480; time <= 2240; time += 40) {
    env.tick(time, background[(time / 40) % background.length]);
  }
  env.flushTail();
  assert.equal(env.stopped(), true);
  assert.equal(env.completed.length, 1);
  assert.deepEqual(env.errors, []);
});

test("reaching the question time limit discards unended recordings", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  for (let time = 40; time <= 320; time += 40) env.tick(time, 0.003);
  for (let time = 360; time <= 25000; time += 40) {
    env.tick(time, time % 80 === 0 ? 0.045 : 0.08);
  }
  env.flushTail();
  assert.equal(env.stopped(), true);
  assert.equal(env.completed.length, 0);
  assert.match(env.errors[0], /ยังจับจังหวะจบคำถามไม่ได้/);
});

test("pressing stop before speaking discards the recording", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  session.stop();
  env.flushTail();
  assert.equal(env.completed.length, 0);
  assert.equal(env.stopped(), true);
  assert.match(env.errors[0], /ยังไม่ได้ยินคำถาม/);
});

test("diagnostic recording waits for manual stop even without detected sound", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks, { autoStop: false });
  await session.start();
  env.tick(13000);
  assert.equal(env.recorder().state, "recording");
  assert.deepEqual(env.errors, []);
  session.stop();
  env.flushTail();
  assert.equal(env.completed.length, 1);
});

test("normal recording still closes an unused microphone", async () => {
  const env = setup();
  const session = env.api.createMicrophoneSession(env.callbacks);
  await session.start();
  env.tick(13000);
  assert.equal(env.errors.length, 1);
  assert.equal(env.completed.length, 0);
  assert.equal(env.stopped(), true);
});

test("a disconnected selected device is reported instead of choosing another input", async () => {
  const env = setup({ unavailable: true });
  const session = env.api.createMicrophoneSession(env.callbacks, { deviceId: "usb-mic" });
  await session.start();
  assert.equal(env.requests.length, 1);
  assert.match(env.errors[0], /ไม่พบไมค์ที่เลือก/);
});
