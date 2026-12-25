/**
 * @motion-studio/sdk/audio — Zero-dependency pure JS/Node procedural Material Foley SFX & WAV encoder.
 * Lets TypeScript / Remotion projects synthesize event-driven SFX without Python or binary WAV assets.
 * 12 physical Foley recipes adapted from RajaskaJanuardani/motion-craft (MIT).
 */

export const SAMPLE_RATE = 44100;

export const MATERIAL_SFX_RECIPES = Object.freeze({
  paper_feed: { duration: 0.32, cutoff: 2800, noise: 0.35, modes: [[115, 0.06]], pulses: [[0, 0.8, 0.09], [0.12, 0.45, 0.12], [0.25, 0.9, 0.026]] },
  ink_stamp: { duration: 0.16, cutoff: 1200, noise: 0.32, modes: [[106, 0.5], [233, 0.18]], pulses: [[0, 1, 0.038], [0.065, 0.15, 0.024]] },
  hinge_latch: { duration: 0.14, cutoff: 4200, noise: 0.26, modes: [[180, 0.26], [750, 0.23], [1190, 0.08]], pulses: [[0, 0.32, 0.019], [0.034, 1, 0.023]] },
  flap_train: { duration: 0.29, cutoff: 3200, noise: 0.36, modes: [[204, 0.18], [620, 0.16]], pulses: [[0, 0.5, 0.018], [0.045, 0.55, 0.016], [0.091, 0.7, 0.018], [0.149, 1, 0.029]] },
  chalk_stroke: { duration: 0.38, cutoff: 2200, noise: 0.42, modes: [[760, 0.036], [1090, 0.02]], pulses: [[0, 0.5, 0.1], [0.09, 0.85, 0.13], [0.245, 0.5, 0.055]] },
  bristle_swipe: { duration: 0.32, cutoff: 1580, noise: 0.38, modes: [[156, 0.05]], pulses: [[0, 0.5, 0.12], [0.1, 0.7, 0.17]] },
  vinyl_catch: { duration: 0.22, cutoff: 1900, noise: 0.26, modes: [[72, 0.26], [164, 0.12]], pulses: [[0, 0.2, 0.05], [0.065, 1, 0.025], [0.112, 0.22, 0.015]] },
  glass_contact: { duration: 0.4, cutoff: 5000, noise: 0.16, modes: [[744, 0.34], [1169, 0.21], [2163, 0.12]], pulses: [[0, 1, 0.1], [0.074, 0.12, 0.074]] },
  rubber_flex: { duration: 0.25, cutoff: 1250, noise: 0.22, modes: [[148, 0.45], [305, 0.16]], pulses: [[0, 0.45, 0.075], [0.095, 1, 0.052]] },
  air_valve: { duration: 0.38, cutoff: 3600, noise: 0.55, modes: [[155, 0.09]], pulses: [[0, 0.18, 0.038], [0.052, 0.9, 0.11], [0.16, 0.4, 0.12]] },
  water_bloom: { duration: 0.44, cutoff: 1050, noise: 0.22, modes: [[288, 0.26], [468, 0.14], [813, 0.06]], pulses: [[0, 1, 0.075], [0.091, 0.24, 0.135]] },
  relay_switch: { duration: 0.13, cutoff: 4800, noise: 0.3, modes: [[274, 0.2], [941, 0.19], [1410, 0.07]], pulses: [[0, 1, 0.016], [0.041, 0.4, 0.028]] },
  click: { duration: 0.08, cutoff: 4600, noise: 0.28, modes: [[1420, 0.35], [2840, 0.16]], pulses: [[0, 1, 0.012]] },
  pop: { duration: 0.14, cutoff: 2400, noise: 0.12, modes: [[310, 0.55], [620, 0.22]], pulses: [[0, 1, 0.032]] },
  tick: { duration: 0.06, cutoff: 5200, noise: 0.22, modes: [[1980, 0.28]], pulses: [[0, 0.85, 0.009]] },
  chime: { duration: 0.52, cutoff: 6000, noise: 0.04, modes: [[523.25, 0.32], [659.25, 0.26], [1046.5, 0.2], [1567.98, 0.12]], pulses: [[0, 0.9, 0.18], [0.06, 0.65, 0.24]] },
  glitch_cut: { duration: 0.12, cutoff: 5400, noise: 0.58, modes: [[410, 0.22], [1680, 0.25]], pulses: [[0, 0.9, 0.018], [0.042, 1, 0.022], [0.075, 0.6, 0.015]] },
});

export const SFX_KINDS = Object.freeze(Object.keys(MATERIAL_SFX_RECIPES));

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function synthesizeSfx(kind, { seed = 7, sampleRate = SAMPLE_RATE } = {}) {
  const key = String(kind).toLowerCase().trim().replace(/-/g, "_");
  const recipe = MATERIAL_SFX_RECIPES[key];
  if (!recipe) {
    throw new Error(`Unknown SFX kind '${kind}'. Supported: ${SFX_KINDS.join(", ")}`);
  }
  const length = Math.max(64, Math.round(recipe.duration * sampleRate));
  const samples = new Float32Array(length);
  const rand = mulberry32(seed);
  const alpha = 1 - Math.exp((-2 * Math.PI * recipe.cutoff) / sampleRate);
  let noise = 0;

  for (let i = 0; i < length; i++) {
    const t = i / sampleRate;
    noise += (2 * rand() - 1 - noise) * alpha;
    let sum = 0;
    for (const [start, strength, decay] of recipe.pulses) {
      const age = t - start;
      if (age < 0) continue;
      const env = strength * (1 - Math.exp(-age * 1800)) * Math.exp(-age / decay);
      let ring = 0;
      for (const [hz, gain] of recipe.modes) {
        ring += gain * Math.sin(2 * Math.PI * hz * age);
      }
      sum += env * (recipe.noise * noise + ring);
    }
    const tail = Math.min(1, (length - i - 1) / (sampleRate * 0.016));
    samples[i] = sum * tail;
  }

  let peak = 0;
  for (let i = 0; i < length; i++) peak = Math.max(peak, Math.abs(samples[i]));
  if (peak > 1e-9) {
    const scale = 0.88 / peak;
    for (let i = 0; i < length; i++) samples[i] *= scale;
  }
  return samples;
}

/**
 * Encode mono Float32Array [-1..1] into a standard 16-bit PCM WAV Uint8Array (Node & Browser safe).
 */
export function encodeWavMono(samples, sampleRate = SAMPLE_RATE) {
  const dataSize = samples.length * 2;
  const buf = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buf);
  const writeStr = (off, str) => {
    for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + dataSize, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, dataSize, true);
  let off = 44;
  for (let i = 0; i < samples.length; i++, off += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Uint8Array(buf);
}
