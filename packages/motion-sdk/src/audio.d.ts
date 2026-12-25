export declare const SAMPLE_RATE: number;
export declare const SFX_KINDS: readonly string[];
export declare function synthesizeSfx(
  kind: string,
  opts?: { seed?: number; sampleRate?: number }
): Float32Array;
export declare function encodeWavMono(samples: Float32Array, sampleRate?: number): Uint8Array;
