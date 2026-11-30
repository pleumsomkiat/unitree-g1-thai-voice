// Run from DevTools in the original viewer tab. The button builds the playback
// frames synchronously, including an exact copy of each recorded keyframe.
export function recover() {
  const recordingInfo = [...document.querySelectorAll('input')]
    .find(input => input.value.includes('keyframe(s) saved'))?.value;
  const count = Number(recordingInfo?.match(/^(\d+) keyframe\(s\) saved$/)?.[1]);
  if (!Number.isInteger(count) || count < 2) {
    throw new Error('Stop Recording first and keep at least two saved keyframes.');
  }
  const readControl = name => [...document.querySelectorAll('.controller')]
    .find(row => row.querySelector('.name')?.textContent.trim() === name)?.querySelector('input')?.value;
  const fps = Number(readControl('FPS'));
  const transitionSeconds = Number(readControl('Transition (s)'));
  if (!Number.isInteger(fps) || fps < 15 || fps > 60 ||
      !Number.isFinite(transitionSeconds) || transitionSeconds < 0.3 || transitionSeconds > 8) {
    throw new Error('Cannot read Transition and FPS.');
  }
  const playback = [...document.querySelectorAll('button')]
    .find(button => button.textContent.trim().endsWith('Playback'));
  if (!playback) throw new Error('Playback button not found.');

  const frames = [];
  const original = globalThis.Float32Array;
  // Observe just the Float32Arrays created during this synchronous click.
  // Restore the constructor before the browser paints the next frame.
  globalThis.Float32Array = new Proxy(original, {
    construct(target, args, newTarget) {
      const frame = Reflect.construct(target, args, newTarget);
      if (frame.length === 36) frames.push(frame);
      return frame;
    },
  });
  try {
    playback.click();
  } finally {
    globalThis.Float32Array = original;
  }

  const stride = Math.max(1, Math.round(fps * transitionSeconds));
  if (frames.length !== (count - 1) * stride + fps) {
    throw new Error('Could not capture the frames. Wait for playback to finish, then retry.');
  }
  const keyframes = Array.from({ length: count }, (_, i) => Array.from(frames[i * stride]));
  return JSON.stringify({ format: 'g1-pose-keyframes-v1', scene: 'unitree_g1/scene.xml', transitionSeconds, fps, keyframes });
}

export function download() {
  const pose = recover();
  const url = URL.createObjectURL(new Blob([pose], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'g1-wai-keyframes.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return `Downloaded ${JSON.parse(pose).keyframes.length} keyframes`;
}
