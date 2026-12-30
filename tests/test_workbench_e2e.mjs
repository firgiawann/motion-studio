/**
 * Real End-to-End Workbench & 3-Style KINE Render Verification Suite.
 *
 * Tests actual MP4 rendering via KINE v10.3.2 + FFmpeg + ffprobe (no dryRun shortcuts):
 * - Small-canvas 2s real MP4 export (codec h264, exact FPS & dimensions, duration <= 1 frame)
 * - Real audio slot upload & native KINE audio.src muxing (A/V delta <= 1 frame)
 * - Quotes & newlines in text slots escape cleanly without breaking .kine syntax
 * - Security: path traversal (../../x) rejected, invalid hex color rejected, cross-origin POST rejected (403)
 * - HTTP Range (206 Partial Content + Content-Range)
 * - Export concurrency mutex (409 Conflict)
 * - Direct-run `node bin/studio-server.mjs` listens within 5s (Windows fileURLToPath regression)
 * - Live WYSIWYG localhost preview (`/kine/health`, `/kine/frame` JPEG cold + warm HIT)
 * - 3 Distinct Visual Style Renders:
 *     1) Motion Scrapbook (`editorial-story`)
 *     2) WhatsApp Neo-Pop (`whatsapp-neopop`)
 *     3) Kinetic Prism / New Creative Style (`music-amv` / Neo-Kinetic Glass)
 *
 * Set MS_REQUIRE_E2E=1 to fail instead of skipping when python/kine/ffmpeg are unavailable.
 */

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";

import {
  scaffoldStudioProject,
  startStudioServer,
  createPlaceholderPng,
} from "../bin/studio-server.mjs";

const REPO_ROOT = path.resolve(".");
const SERVER_SCRIPT = path.resolve("bin/studio-server.mjs");
const REQUIRE_E2E = process.env.MS_REQUIRE_E2E === "1";

function findRealPython() {
  const finder = process.platform === "win32" ? "where" : "which";
  const names = process.platform === "win32" ? ["python", "python3"] : ["python3", "python"];
  for (const name of names) {
    const res = spawnSync(finder, [name], { encoding: "utf-8" });
    if (res.status !== 0 || !res.stdout.trim()) continue;
    for (const line of res.stdout.trim().split(/\r?\n/)) {
      const cand = line.trim();
      if (!cand) continue;
      if (process.platform === "win32" && /\\WindowsApps\\python/i.test(cand)) continue;
      const probe = spawnSync(cand, ["-c", "import sys; print(sys.version_info[0])"], { encoding: "utf-8" });
      if (probe.status === 0 && probe.stdout.trim() === "3") return cand;
    }
  }
  return null;
}

function checkE2EPrereqs() {
  const py = findRealPython();
  const ff = spawnSync(process.platform === "win32" ? "where" : "which", ["ffmpeg"], { encoding: "utf-8" });
  const fp = spawnSync(process.platform === "win32" ? "where" : "which", ["ffprobe"], { encoding: "utf-8" });
  if (!py) return { ok: false, reason: "Python 3 not found" };
  if (ff.status !== 0 || fp.status !== 0) return { ok: false, reason: "ffmpeg/ffprobe not found" };

  const pyEnv = {
    ...process.env,
    PYTHONPATH:
      path.join(REPO_ROOT, "packages", "kine-engine") +
      path.delimiter +
      path.join(REPO_ROOT, "packages", "motion-studio"),
  };
  const kCheck = spawnSync(py, ["-c", "import kine; print(kine.__version__)"], {
    env: pyEnv,
    encoding: "utf-8",
  });
  if (kCheck.status !== 0) return { ok: false, reason: "kine-engine import failed" };
  return { ok: true, python: py, pyEnv, kineVersion: kCheck.stdout.trim() };
}

function makeSineWav(durationSec = 2.0, freqHz = 330, sr = 48000) {
  const n = Math.round(sr * durationSec);
  const wav = Buffer.alloc(44 + n * 2);
  wav.write("RIFF", 0);
  wav.writeUInt32LE(36 + n * 2, 4);
  wav.write("WAVE", 8);
  wav.write("fmt ", 12);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(sr, 24);
  wav.writeUInt32LE(sr * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    wav.writeInt16LE(Math.round(9000 * Math.sin((2 * Math.PI * freqHz * i) / sr)), 44 + i * 2);
  }
  return wav;
}

function ffprobeJson(mp4Path) {
  const res = spawnSync(
    "ffprobe",
    ["-v", "error", "-show_format", "-show_streams", "-of", "json", mp4Path],
    { encoding: "utf-8" }
  );
  assert.equal(res.status, 0, `ffprobe failed: ${res.stderr}`);
  return JSON.parse(res.stdout);
}

async function waitForExport(baseUrl, timeoutMs = 120000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const st = await (await fetch(`${baseUrl}/api/export/status`)).json();
    if (st.state === "done" || st.state === "error") return st;
    await new Promise((r) => setTimeout(r, 600));
  }
  throw new Error("Timed out waiting for export completion");
}

const PREREQS = checkE2EPrereqs();

function skipOrFail(t) {
  if (PREREQS.ok) return false;
  if (REQUIRE_E2E) {
    assert.fail(`MS_REQUIRE_E2E=1 set, but prerequisites missing: ${PREREQS.reason}`);
  }
  t.skip(`Skipping real E2E test: ${PREREQS.reason}`);
  return true;
}

test("Windows/cross-platform direct run: node bin/studio-server.mjs listens within 5s", async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ms-direct-e2e-"));
  const port = 43000 + Math.floor(Math.random() * 10000);
  const child = spawn(process.execPath, [SERVER_SCRIPT, tmp, "--port", String(port)], {
    cwd: REPO_ROOT,
    stdio: ["ignore", "pipe", "pipe"],
  });
  try {
    let listening = false;
    const deadline = Date.now() + 5000;
    while (Date.now() < deadline) {
      if (child.exitCode !== null) break;
      try {
        const res = await fetch(`http://127.0.0.1:${port}/api/project`);
        if (res.status === 200) {
          listening = true;
          break;
        }
      } catch {
        await new Promise((r) => setTimeout(r, 150));
      }
    }
    assert.equal(listening, true, "studio-server.mjs failed to listen within 5s when invoked directly");
  } finally {
    child.kill();
    await new Promise((r) => setTimeout(r, 250));
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test("Security, slot validation, Range 206, WYSIWYG /kine/frame, mutex 409, and real MP4 + audio export", async (t) => {
  if (skipOrFail(t)) return;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ms-e2e-full-"));
  let started = null;
  try {
    scaffoldStudioProject(tmp, {
      title: "E2E Test",
      aspect: "9:16",
      creativeMode: "music-amv",
      durationSec: 2,
      fps: 24,
    });
    // Use compact 360x640 canvas for fast real E2E verification
    const pjPath = path.join(tmp, "project.json");
    const pj = JSON.parse(fs.readFileSync(pjPath, "utf-8"));
    pj.width = 360;
    pj.height = 640;
    fs.writeFileSync(pjPath, JSON.stringify(pj, null, 2) + "\n", "utf-8");

    started = await startStudioServer(tmp, { port: 0 });

    // 1. Cross-origin POST must be blocked (403)
    const csrfRes = await fetch(`${started.url}/api/project`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", Origin: "https://evil.example.com" },
      body: JSON.stringify({ title: "Hijacked" }),
    });
    assert.equal(csrfRes.status, 403);

    // 2. Path traversal in slot value must be rejected (400)
    const travRes = await fetch(`${started.url}/api/project`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: "hero_photo", value: "../../etc/passwd" } }),
    });
    assert.equal(travRes.status, 400);

    // 3. Invalid hex color rejected (400)
    const colRes = await fetch(`${started.url}/api/project`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: "accent_color", value: "red; !del #x" } }),
    });
    assert.equal(colRes.status, 400);

    // 4. Text with quotes & newline escapes safely
    const quoteRes = await fetch(`${started.url}/api/project`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: "headline", value: 'HELLO "KINE"\nLINE 2' } }),
    });
    assert.equal(quoteRes.status, 200);

    // 5. Upload raster PNG + WAV audio track
    const imgRes = await fetch(`${started.url}/api/slots/hero_photo/upload`, {
      method: "POST",
      headers: { "Content-Type": "image/png", "X-Filename": "photo.png" },
      body: createPlaceholderPng(120, 160),
    });
    assert.equal(imgRes.status, 200);

    const audRes = await fetch(`${started.url}/api/slots/bgm_track/upload`, {
      method: "POST",
      headers: { "Content-Type": "audio/wav", "X-Filename": "beat.wav" },
      body: makeSineWav(2.0),
    });
    assert.equal(audRes.status, 200);

    await new Promise((r) => setTimeout(r, 350));

    // 6. Live WYSIWYG localhost preview (/kine/health + /kine/frame JPEG cold & warm HIT)
    const healthRes = await fetch(`${started.url}/kine/health`);
    assert.equal(healthRes.status, 200);
    const healthJson = await healthRes.json();
    assert.equal(healthJson.status, "ok");

    const f1 = await fetch(`${started.url}/kine/frame?t=0.5&scale=0.5&quality=80`);
    assert.equal(f1.status, 200);
    assert.equal(f1.headers.get("content-type"), "image/jpeg");
    const jpeg1 = Buffer.from(await f1.arrayBuffer());
    assert.equal(jpeg1[0], 0xff);
    assert.equal(jpeg1[1], 0xd8);
    assert.ok(jpeg1.length > 500, "WYSIWYG JPEG frame should be non-empty");

    const f2 = await fetch(`${started.url}/kine/frame?t=0.5&scale=0.5&quality=80`);
    assert.equal(f2.status, 200);
    assert.equal(f2.headers.get("x-cache"), "HIT");

    // 7. Trigger REAL MP4 export (hd 1.0x @ 24fps + finished-35mm) + test concurrency mutex (409)
    const exp1 = await fetch(`${started.url}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quality: "hd", fps: 24, postProcess: "finished-35mm" }),
    });
    assert.equal(exp1.status, 202);

    const exp2 = await fetch(`${started.url}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quality: "draft", fps: 24, postProcess: "clean-frame" }),
    });
    assert.equal(exp2.status, 409);

    const finalSt = await waitForExport(started.url);
    assert.equal(finalSt.state, "done", `Export failed: ${finalSt.error}`);
    assert.ok(fs.existsSync(finalSt.outPath), "Exported MP4 file missing on disk");

    // 8. Independent ffprobe verification
    const probe = ffprobeJson(finalSt.outPath);
    const vs = probe.streams.find((s) => s.codec_type === "video");
    const as = probe.streams.find((s) => s.codec_type === "audio");
    assert.ok(vs, "Exported MP4 missing video stream");
    assert.ok(as, "Exported MP4 missing audio stream");
    assert.equal(vs.codec_name, "h264");
    assert.equal(as.codec_name, "aac");
    assert.equal(Number(vs.width), 360);
    assert.equal(Number(vs.height), 640);
    assert.equal(vs.r_frame_rate, "24/1");
    const vDur = Number(vs.duration);
    const aDur = Number(as.duration);
    assert.ok(Math.abs(vDur - 2.0) <= 1 / 24 + 0.01, `Unexpected video duration: ${vDur}`);
    assert.ok(Math.abs(vDur - aDur) <= 1 / 24 + 0.01, `A/V delta > 1 frame: v=${vDur}, a=${aDur}`);

    // 9. HTTP Range 206 check on exported MP4
    const rangeRes = await fetch(`${started.url}${finalSt.downloadUrl}`, {
      headers: { Range: "bytes=0-511" },
    });
    assert.equal(rangeRes.status, 206);
    assert.match(String(rangeRes.headers.get("content-range")), /^bytes 0-511\/\d+$/);
    const rangeBuf = Buffer.from(await rangeRes.arrayBuffer());
    assert.equal(rangeBuf.length, 512);
  } finally {
    if (started?.server) await new Promise((r) => started.server.close(r));
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test("3 Real Visual Styles E2E: Motion Scrapbook, WhatsApp Neo-Pop, and Kinetic Prism (New Creative)", async (t) => {
  if (skipOrFail(t)) return;

  const styles = [
    {
      name: "motion-scrapbook",
      mode: "editorial-story",
      kine: `; Style 1: Motion Scrapbook (Polaroid 3D + Tape + Living Hold)
!canvas 360x640@24 dur=1.5s bg=#F3EDE2
!scene s01 dur=1.5s at=0.0s
#bgm audio.src src="synthetic:104bpm" bpm=104 dur=1.5
#cam cam3d pos=(0,0,1220) fov=45
#bg rect pos=(0,0,-400) box=(3600,3600) fill=#F3EDE2
#paper_card rect pos=(-15,50,0) box=(330,430) r=12 fill=#FFFFFF stroke=#1C1917 stroke_w=3
#tape rect pos=(-15,260,8) box=(120,30) r=4 fill=#EAB308 opacity=0.82 rot=-4
#photo_box rect pos=(0,42,2) box=(286,280) r=6 fill=#D6D3D1 clip=true parent=#paper_card
#photo_img img src="assets/hero_placeholder.png" pos=(0,0) box=(286,280) fit=cover parent=#photo_box
#stamp rect pos=(102,-105,6) box=(74,28) r=4 fill=#B91C1C parent=#paper_card
#stamp_lbl text txt="1998" size=15 font="sans-bold" pos=(0,0,2) fill=#FFFFFF parent=#stamp
#ttl text txt="SCRAPBOOK 3D" size=24 font="sans-bold" pos=(0,-145,4) fill=#1C1917 parent=#paper_card
#sub text txt="POLAROID MEMORY" size=16 font="sans" pos=(0,-180,4) fill=#57534E parent=#paper_card
> #cam pos.z [0.0s..1.5s] 1340 -> 1160 ~silky_out
> #paper_card rot [0.0s..1.5s] -4.0 -> 2.0 ~silky_out
> #paper_card pos.y [0.0s..0.7s] 0 -> 50 ~silky_out
`,
    },
    {
      name: "whatsapp-neopop",
      mode: "editorial-story",
      kine: `; Style 2: WhatsApp Neo-Pop (Single-Platform Chat Bubbles, High Contrast)
!canvas 360x640@24 dur=1.5s bg=#0B141A
!scene s01 dur=1.5s at=0.0s
#bgm audio.src src="synthetic:118bpm" bpm=118 dur=1.5
#bg rect pos=(0,0) box=(600,1000) fill=#0B141A
#hdr rect pos=(0,340) box=(562,92) fill=#1F2C34
#hdr_name text txt="Awan Studio" size=24 font="sans-bold" pos=(-35,346) fill=#E9EDEF
#hdr_sub text txt="online" size=16 font="sans" pos=(-35,318) fill=#25D366
#b1 rect pos=(-42,155) box=(300,90) r=20 fill=#202C33
#b1_txt text txt="Preview Workbench jalan?" size=19 font="sans" pos=(0,4) fill=#E9EDEF parent=#b1
#b2 rect pos=(12,25) box=(306,96) r=20 fill=#005C4B
#b2_txt text txt="Jalan! 100% WYSIWYG" size=20 font="sans-bold" pos=(0,4) fill=#FFFFFF parent=#b2
#b3 rect pos=(-34,-105) box=(314,92) r=20 fill=#202C33
#b3_txt text txt="Export MP4 lokal 0 token" size=19 font="sans" pos=(0,4) fill=#E9EDEF parent=#b3
> #b1 scale [0.05s..0.38s] 0.65 -> 1.00 ~silky_out
> #b2 scale [0.42s..0.78s] 0.65 -> 1.00 ~silky_out
> #b3 scale [0.85s..1.20s] 0.65 -> 1.00 ~silky_out
`,
    },
    {
      name: "kinetic-prism-creative",
      mode: "music-amv",
      kine: `; Style 3: Kinetic Prism (New Creative — Multi-Depth Neon Glass Shards + Velocity)
!canvas 360x640@24 dur=1.5s bg=#050711
!scene s01 dur=1.5s at=0.0s
~prism_hit bezier(0.16, 1.0, 0.30, 1.0)
#bgm audio.src src="synthetic:132bpm" bpm=132 dur=1.5
#cam cam3d pos=(0,0,1200) fov=45
#bg rect pos=(0,0,-400) box=(3600,3600) fill=#060916
#orb1 circle pos=(-110,200,-240) r=190 fill=#EC4899 opacity=0.28
#orb2 circle pos=(110,-120,-220) r=210 fill=#06B6D4 opacity=0.26
#shard_back rect pos=(20,90,-90) box=(310,360) r=26 fill=#111827 stroke=#EC4899 stroke_w=3 rot=9 opacity=0.75
#shard_hero rect pos=(-20,85,0) box=(320,370) r=26 fill=#0F172A stroke=#38BDF8 stroke_w=4 clip=true
#hero_img img src="assets/hero_placeholder.png" pos=(0,0) box=(320,370) fit=cover parent=#shard_hero
#beam rect pos=(-20,-135,18) box=(120,6) r=3 fill=#38BDF8
#ttl text txt="KINETIC PRISM" size=28 font="sans-bold" pos=(-20,-175,24) fill=#F8FAFC
#sub text txt="NEW CREATIVE ENGINE" size=17 font="sans" pos=(-20,-212,24) fill=#38BDF8
> #cam pos.z [0.0s..1.5s] 1380 -> 1090 ~prism_hit
> #shard_back rot [0.0s..1.5s] 14 -> -6 ~prism_hit
> #shard_hero rot [0.0s..1.5s] -7 -> 4 ~prism_hit
> #shard_hero scale [0.0s..0.45s] 0.80 -> 1.04 ~prism_hit
> #ttl scale [0.10s..0.55s] 0.86 -> 1.00 ~prism_hit
`,
    },
  ];

  for (const st of styles) {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), `ms-style-${st.name}-`));
    let started = null;
    try {
      scaffoldStudioProject(tmp, {
        title: st.name,
        aspect: "9:16",
        creativeMode: st.mode,
        durationSec: 1.5,
        fps: 24,
      });
      const pjPath = path.join(tmp, "project.json");
      const pj = JSON.parse(fs.readFileSync(pjPath, "utf-8"));
      pj.width = 360;
      pj.height = 640;
      pj.durationSec = 1.5;
      fs.writeFileSync(pjPath, JSON.stringify(pj, null, 2) + "\n", "utf-8");
      fs.writeFileSync(path.join(tmp, "scene.kine.tmpl"), st.kine, "utf-8");
      fs.writeFileSync(path.join(tmp, "scene.resolved.kine"), st.kine, "utf-8");

      started = await startStudioServer(tmp, { port: 0 });

      // 1. Live localhost preview frame must return valid JPEG
      const frameRes = await fetch(`${started.url}/kine/frame?t=0.8&scale=0.5&quality=85`);
      assert.equal(frameRes.status, 200, `${st.name} /kine/frame failed`);
      const frameBuf = Buffer.from(await frameRes.arrayBuffer());
      assert.equal(frameBuf[0], 0xff);
      assert.equal(frameBuf[1], 0xd8);

      // 2. Real MP4 export through Workbench
      const expRes = await fetch(`${started.url}/api/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quality: "hd", fps: 24, postProcess: "clean-frame" }),
      });
      assert.equal(expRes.status, 202);
      const done = await waitForExport(started.url);
      assert.equal(done.state, "done", `${st.name} export failed: ${done.error}`);
      assert.ok(done.probe?.hasAudio, `${st.name} expected audio stream`);
      assert.equal(done.probe?.videoCodec, "h264");
      assert.equal(done.probe?.fps, 24);
      assert.ok(done.probe?.avDeltaSec <= 1 / 24 + 0.01, `${st.name} A/V delta too high: ${done.probe?.avDeltaSec}`);
    } finally {
      if (started?.server) await new Promise((r) => started.server.close(r));
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  }
});

test("HTML 1:1 Stage E2E: live stage.html + WAV upload + Chrome CDP MP4 export with 35mm & muffled-680hz outro", async (t) => {
  if (skipOrFail(t)) return;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ms-html-e2e-"));
  let started = null;
  try {
    scaffoldStudioProject(tmp, {
      title: "HTML Liquid Glass E2E",
      aspect: "9:16",
      creativeMode: "editorial-story",
      engine: "html",
      durationSec: 2,
      fps: 24,
    });
    const pjPath = path.join(tmp, "project.json");
    const pj = JSON.parse(fs.readFileSync(pjPath, "utf-8"));
    pj.width = 360;
    pj.height = 640;
    fs.writeFileSync(pjPath, JSON.stringify(pj, null, 2) + "\n", "utf-8");

    started = await startStudioServer(tmp, { port: 0 });

    // 1. Live stage.html must be served directly by Workbench
    const stageRes = await fetch(`${started.url}/stage.html`);
    assert.equal(stageRes.status, 200);
    const stageBody = await stageRes.text();
    assert.match(stageBody, /window\.setT/);

    // 2. Patch headline slot & upload WAV audio track
    const patchRes = await fetch(`${started.url}/api/project`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: "headline", value: "DREAMY GLASS" } }),
    });
    assert.equal(patchRes.status, 200);

    const audRes = await fetch(`${started.url}/api/slots/bgm_track/upload`, {
      method: "POST",
      headers: { "Content-Type": "audio/wav", "X-Filename": "dream.wav" },
      body: makeSineWav(2.0, 880),
    });
    assert.equal(audRes.status, 200);

    // 3. Real 1:1 Chrome CDP MP4 export with finished-35mm + muffled-680hz outro
    const expRes = await fetch(`${started.url}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        quality: "hd",
        fps: 24,
        postProcess: "finished-35mm",
        outroAudio: "muffled-680hz",
      }),
    });
    assert.equal(expRes.status, 202);
    const done = await waitForExport(started.url);
    assert.equal(done.state, "done", `HTML export failed: ${done.error}`);
    assert.equal(done.outroAudio, "muffled-680hz");
    assert.ok(fs.existsSync(done.outPath), "HTML exported MP4 missing on disk");

    const probe = ffprobeJson(done.outPath);
    const vs = probe.streams.find((s) => s.codec_type === "video");
    const as = probe.streams.find((s) => s.codec_type === "audio");
    assert.ok(vs, "HTML MP4 missing video stream");
    assert.ok(as, "HTML MP4 missing audio stream");
    assert.equal(vs.codec_name, "h264");
    assert.equal(as.codec_name, "aac");
    assert.equal(Number(vs.width), 360);
    assert.equal(Number(vs.height), 640);
    assert.equal(vs.r_frame_rate, "24/1");
    const vDur = Number(vs.duration);
    const aDur = Number(as.duration);
    assert.ok(Math.abs(vDur - 2.0) <= 1 / 24 + 0.02, `Unexpected HTML video duration: ${vDur}`);
    assert.ok(Math.abs(vDur - aDur) <= 1 / 24 + 0.02, `HTML A/V delta > 1 frame: v=${vDur}, a=${aDur}`);
  } finally {
    if (started?.server) await new Promise((r) => started.server.close(r));
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test("KINE Audio Outro E2E: clean-frame + muffled-680hz produces valid H.264/AAC MP4", async (t) => {
  if (skipOrFail(t)) return;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ms-kine-680hz-"));
  let started = null;
  try {
    scaffoldStudioProject(tmp, {
      title: "Muffled Outro Test",
      aspect: "9:16",
      creativeMode: "editorial-story",
      durationSec: 2,
      fps: 24,
    });
    const pjPath = path.join(tmp, "project.json");
    const pj = JSON.parse(fs.readFileSync(pjPath, "utf-8"));
    pj.width = 360;
    pj.height = 640;
    fs.writeFileSync(pjPath, JSON.stringify(pj, null, 2) + "\n", "utf-8");

    started = await startStudioServer(tmp, { port: 0 });
    const audRes = await fetch(`${started.url}/api/slots/bgm_track/upload`, {
      method: "POST",
      headers: { "Content-Type": "audio/wav", "X-Filename": "tone.wav" },
      body: makeSineWav(2.0, 1200),
    });
    assert.equal(audRes.status, 200);

    const expRes = await fetch(`${started.url}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        quality: "hd",
        fps: 24,
        postProcess: "clean-frame",
        outroAudio: "muffled-680hz",
      }),
    });
    assert.equal(expRes.status, 202);
    const done = await waitForExport(started.url);
    assert.equal(done.state, "done", `KINE 680Hz export failed: ${done.error}`);
    assert.equal(done.outroAudio, "muffled-680hz");

    const probe = ffprobeJson(done.outPath);
    const vs = probe.streams.find((s) => s.codec_type === "video");
    const as = probe.streams.find((s) => s.codec_type === "audio");
    assert.equal(vs.codec_name, "h264");
    assert.equal(as.codec_name, "aac");
    const vDur = Number(vs.duration);
    const aDur = Number(as.duration);
    assert.ok(Math.abs(vDur - aDur) <= 1 / 24 + 0.02, `KINE 680Hz A/V delta > 1 frame: v=${vDur}, a=${aDur}`);
  } finally {
    if (started?.server) await new Promise((r) => started.server.close(r));
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
