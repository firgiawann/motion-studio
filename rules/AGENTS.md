# Motion Studio Plugin Rules (v3.0)

- Route production orchestration to `motion-director`, reference video reverse engineering (`motion window`, 6 Lenses, Look-Frame Gate, `eval-video --finish --pairs-out`, optional `motion animatic`) to `motion-analyze`, choreography/camera/styles/Foley SFX/AM forensics to `motion-craft`, KINE v10.3.2 rendering to `motion-kine`, React/TS UI & maps to `motion-remotion`, and opt-in 3D Studio (RGBA 3D props, `@remotion/three` stages & 3D cutaway explainers) to `motion-3d`.
- Never overwrite core `library/` JSON files when learning; ingest into `library/learned/` via `motion learn`.
- Run `motion doctor --json` before invoking headless Chrome or FFmpeg renders.
