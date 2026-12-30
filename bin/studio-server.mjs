#!/usr/bin/env node
/**
 * Motion Studio Localhost Workbench Server (Zero-Dependency Node.js).
 *
 * Provides:
 * - Instant live browser preview with Zero Badge inside the video stage
 * - Responsive desktop & mobile Dark Studio Glass UI
 * - Remotion-like separated assets/, audio/, out/, project.json with replaceable slots
 *   (image, video, audio, text, color)
 * - Local Export MP4 modal with selectable Quality (draft/hd/master), FPS (24/30/60),
 *   and Post-Process (clean-frame vs finished-35mm)
 */

import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".mp4": "video/mp4",
  ".webm": "video/webm",
  ".mov": "video/quicktime",
  ".mp3": "audio/mpeg",
  ".wav": "audio/wav",
  ".m4a": "audio/mp4",
  ".ogg": "audio/ogg",
};

const ALLOWED_SLOT_EXTS = {
  image: new Set([".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"]),
  video: new Set([".mp4", ".webm", ".mov"]),
  audio: new Set([".mp3", ".wav", ".m4a", ".ogg", ".aac"]),
};

const QUALITY_PRESETS = {
  draft: { label: "Draft (540p · Fast)", scaleHeight: 540, crf: 24 },
  hd: { label: "HD (1080p · Balanced)", scaleHeight: 1080, crf: 20 },
  master: { label: "Master (1080p · CRF 16)", scaleHeight: 1080, crf: 16 },
};

function whichSimple(names) {
  const finder = process.platform === "win32" ? "where" : "which";
  for (const bin of names) {
    const res = spawnSync(finder, [bin], { encoding: "utf-8" });
    if (res.status === 0 && res.stdout.trim()) {
      return res.stdout.trim().split(/\r?\n/)[0];
    }
  }
  return null;
}

function safeResolveInside(rootDir, relPath) {
  const cleaned = String(relPath || "").replace(/^\/+/, "");
  const resolved = path.resolve(rootDir, cleaned);
  const rootResolved = path.resolve(rootDir);
  if (resolved !== rootResolved && !resolved.startsWith(rootResolved + path.sep)) {
    return null;
  }
  return resolved;
}

function sanitizeFilename(name, fallbackExt = ".bin") {
  const base = path.basename(String(name || "upload"));
  const ext = path.extname(base).toLowerCase() || fallbackExt;
  const stem = path
    .basename(base, ext)
    .replace(/[^a-zA-Z0-9_-]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 48) || "asset";
  return `${stem}${ext}`;
}

export function scaffoldStudioProject(projectDir, opts = {}) {
  const dir = path.resolve(projectDir);
  const title = opts.title || path.basename(dir) || "Motion Studio Edit";
  const aspect = opts.aspect || "9:16";
  const creativeMode = opts.creativeMode || "editorial-story";
  const fps = Number(opts.fps) || 30;
  const durationSec = Number(opts.durationSec) || 8;
  const dims =
    aspect === "16:9"
      ? { width: 1920, height: 1080 }
      : aspect === "3:4"
        ? { width: 1080, height: 1440 }
        : aspect === "1:1"
          ? { width: 1080, height: 1080 }
          : { width: 1080, height: 1920 };

  fs.mkdirSync(path.join(dir, "assets"), { recursive: true });
  fs.mkdirSync(path.join(dir, "audio"), { recursive: true });
  fs.mkdirSync(path.join(dir, "out"), { recursive: true });

  const placeholderSvgPath = path.join(dir, "assets", "hero_placeholder.svg");
  if (!fs.existsSync(placeholderSvgPath)) {
    fs.writeFileSync(
      placeholderSvgPath,
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 1000">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="55%" stop-color="#1e293b"/>
      <stop offset="100%" stop-color="#0c4a6e"/>
    </linearGradient>
  </defs>
  <rect width="800" height="1000" fill="url(#g)"/>
  <circle cx="400" cy="430" r="150" fill="#38bdf8" opacity="0.22"/>
  <circle cx="400" cy="430" r="88" fill="#38bdf8" opacity="0.45"/>
  <text x="400" y="655" text-anchor="middle" fill="#e2e8f0" font-family="sans-serif" font-size="34" font-weight="700">PLACEHOLDER PHOTO</text>
  <text x="400" y="700" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="22">Swap via Slots panel</text>
</svg>\n`,
      "utf-8"
    );
  }

  const projectJsonPath = path.join(dir, "project.json");
  const projectData = {
    schema: "motion-studio/project@1",
    title,
    creative_mode: creativeMode,
    engine: opts.engine || "kine",
    aspect,
    width: dims.width,
    height: dims.height,
    fps,
    durationSec,
    entry: "preview.html",
    renderSource: opts.renderSource || "scene.kine",
    scenes: [
      { id: "s01", label: "Intro", startSec: 0, endSec: 2.5 },
      { id: "s02", label: "Hero", startSec: 2.5, endSec: 5.5 },
      { id: "s03", label: "Outro", startSec: 5.5, endSec: durationSec },
    ],
    slots: [
      {
        id: "hero_photo",
        label: "Hero Photo",
        type: "image",
        value: "assets/hero_placeholder.svg",
        default: "assets/hero_placeholder.svg",
      },
      {
        id: "footage_clip",
        label: "Video Footage (AMV/PMV)",
        type: "video",
        value: "",
        default: "",
      },
      {
        id: "bgm_track",
        label: "Audio / Music Track",
        type: "audio",
        value: "",
        default: "",
      },
      {
        id: "headline",
        label: "Main Headline",
        type: "text",
        value: title.toUpperCase(),
        default: title.toUpperCase(),
      },
      {
        id: "subline",
        label: "Subline / Lyrics",
        type: "text",
        value: "Live Preview · Replaceable Slots",
        default: "Live Preview · Replaceable Slots",
      },
      {
        id: "accent_color",
        label: "Accent Color",
        type: "color",
        value: "#38BDF8",
        default: "#38BDF8",
      },
    ],
  };

  if (!fs.existsSync(projectJsonPath) || opts.overwrite) {
    fs.writeFileSync(projectJsonPath, JSON.stringify(projectData, null, 2) + "\n", "utf-8");
  }

  const previewHtmlPath = path.join(dir, "preview.html");
  if (!fs.existsSync(previewHtmlPath) || opts.overwrite) {
    fs.writeFileSync(previewHtmlPath, buildStarterPreviewHtml(), "utf-8");
  }

  return {
    projectDir: dir,
    projectJson: projectJsonPath,
    previewHtml: previewHtmlPath,
    assetsDir: path.join(dir, "assets"),
    audioDir: path.join(dir, "audio"),
    outDir: path.join(dir, "out"),
    project: projectData,
  };
}

function buildStarterPreviewHtml() {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Motion Studio Live Stage</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%; overflow: hidden;
    background: #070a12; color: #f8fafc;
    font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  }
  #stage {
    position: relative; width: 100%; height: 100%; overflow: hidden;
    display: flex; align-items: center; justify-content: center;
    background: radial-gradient(circle at 25% 20%, rgba(56,189,248,0.22), transparent 55%),
                radial-gradient(circle at 80% 80%, rgba(99,102,241,0.18), transparent 55%),
                #070a12;
  }
  #bg-media {
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; opacity: 0.42; will-change: transform, opacity;
  }
  #hero-card {
    position: relative; z-index: 2; width: 76%; max-width: 520px;
    border-radius: 24px; overflow: hidden;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: 0 28px 80px rgba(0, 0, 0, 0.55);
    backdrop-filter: blur(18px);
    padding: 18px;
    will-change: transform, opacity;
  }
  #hero-img {
    width: 100%; aspect-ratio: 4 / 5; object-fit: cover;
    border-radius: 16px; display: block; background: #0f172a;
  }
  #copy { margin-top: 16px; text-align: center; }
  #headline {
    font-size: clamp(20px, 5.2vw, 40px); font-weight: 800; letter-spacing: -0.02em;
    line-height: 1.08;
  }
  #subline {
    margin-top: 8px; font-size: clamp(12px, 2.8vw, 18px);
    color: rgba(226, 232, 240, 0.78); font-weight: 500;
  }
  #accent-bar {
    height: 4px; width: 64px; margin: 14px auto 0; border-radius: 999px;
    background: #38bdf8;
  }
</style>
</head>
<body>
<div id="stage">
  <video id="bg-media" muted playsinline loop style="display:none"></video>
  <div id="hero-card">
    <img id="hero-img" alt="" />
    <div id="copy">
      <div id="headline">MOTION STUDIO</div>
      <div id="subline">Live Preview</div>
      <div id="accent-bar"></div>
    </div>
  </div>
</div>
<audio id="bgm-audio" preload="auto"></audio>
<script>
  let project = null;
  let playing = false;
  let tSec = 0;
  let rate = 1;
  let loop = true;
  let lastTs = null;

  const card = document.getElementById("hero-card");
  const img = document.getElementById("hero-img");
  const bgVid = document.getElementById("bg-media");
  const bgm = document.getElementById("bgm-audio");
  const headlineEl = document.getElementById("headline");
  const sublineEl = document.getElementById("subline");
  const accentBar = document.getElementById("accent-bar");

  function slotVal(id, fallback = "") {
    const s = (project?.slots || []).find((x) => x.id === id);
    return s && s.value ? s.value : fallback;
  }

  function applyProject(p) {
    project = p;
    const imgSrc = slotVal("hero_photo");
    if (imgSrc) img.src = "/" + imgSrc.replace(/^\\/+/, "") + "?v=" + Date.now();
    const vidSrc = slotVal("footage_clip");
    if (vidSrc) {
      bgVid.src = "/" + vidSrc.replace(/^\\/+/, "") + "?v=" + Date.now();
      bgVid.style.display = "block";
    } else {
      bgVid.removeAttribute("src");
      bgVid.style.display = "none";
    }
    const audioSrc = slotVal("bgm_track");
    if (audioSrc) {
      bgm.src = "/" + audioSrc.replace(/^\\/+/, "") + "?v=" + Date.now();
    } else {
      bgm.removeAttribute("src");
    }
    headlineEl.textContent = slotVal("headline", project.title || "MOTION STUDIO");
    sublineEl.textContent = slotVal("subline", "");
    const accent = slotVal("accent_color", "#38BDF8");
    accentBar.style.background = accent;
    renderAt(tSec);
  }

  function renderAt(sec) {
    const dur = Math.max(0.5, Number(project?.durationSec) || 8);
    const u = Math.max(0, Math.min(1, sec / dur));
    const intro = Math.min(1, sec / 0.85);
    const ease = 1 - Math.pow(1 - intro, 3);
    const breathe = 1 + 0.03 * Math.sin(sec * 1.4);
    const floatY = Math.sin(sec * 2.1) * 8;
    const tilt = Math.sin(sec * 1.2) * 1.8;
    card.style.opacity = String(ease);
    card.style.transform =
      "translateY(" + ((1 - ease) * 32 + floatY).toFixed(2) + "px) " +
      "scale(" + ((0.92 + 0.08 * ease) * breathe).toFixed(4) + ") " +
      "rotate(" + tilt.toFixed(2) + "deg)";
    if (bgVid.src && Number.isFinite(bgVid.duration) && bgVid.duration > 0) {
      const targetV = sec % bgVid.duration;
      if (Math.abs(bgVid.currentTime - targetV) > 0.12) bgVid.currentTime = targetV;
    }
    window.parent?.postMessage({ type: "timeupdate", timeSec: sec, durationSec: dur, playing }, "*");
  }

  function tick(ts) {
    if (playing) {
      if (lastTs !== null) {
        const dt = ((ts - lastTs) / 1000) * rate;
        const dur = Math.max(0.5, Number(project?.durationSec) || 8);
        tSec += dt;
        if (tSec >= dur) {
          if (loop) tSec = tSec % dur;
          else { tSec = dur; playing = false; bgm.pause(); }
        }
        renderAt(tSec);
      }
      lastTs = ts;
    } else {
      lastTs = null;
    }
    requestAnimationFrame(tick);
  }

  window.addEventListener("message", (ev) => {
    const msg = ev.data || {};
    if (msg.type === "play") {
      playing = true;
      if (bgm.src) { bgm.currentTime = tSec; bgm.playbackRate = rate; bgm.play().catch(() => {}); }
      if (bgVid.src) bgVid.play().catch(() => {});
    } else if (msg.type === "pause") {
      playing = false;
      bgm.pause();
      bgVid.pause();
      renderAt(tSec);
    } else if (msg.type === "seek") {
      tSec = Math.max(0, Number(msg.timeSec) || 0);
      if (bgm.src && Number.isFinite(bgm.duration)) bgm.currentTime = Math.min(tSec, bgm.duration);
      renderAt(tSec);
    } else if (msg.type === "rate") {
      rate = Number(msg.rate) || 1;
      bgm.playbackRate = rate;
      bgVid.playbackRate = rate;
    } else if (msg.type === "loop") {
      loop = Boolean(msg.loop);
    } else if (msg.type === "slots-updated" && msg.project) {
      applyProject(msg.project);
    }
  });

  fetch("/api/project").then((r) => r.json()).then((d) => {
    if (d.project) applyProject(d.project);
  });
  requestAnimationFrame(tick);
</script>
</body>
</html>
`;
}

function buildWorkbenchHtml() {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<title>Motion Studio Workbench</title>
<style>
  :root {
    --bg: #080b12;
    --panel: #0f1420;
    --panel-2: #151c2c;
    --border: rgba(148, 163, 184, 0.16);
    --text: #f1f5f9;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-hover: #0ea5e9;
    --ok: #22c55e;
    --warn: #f59e0b;
    --err: #ef4444;
    --radius: 12px;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    height: 100%; background: var(--bg); color: var(--text);
    font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .app {
    display: grid;
    grid-template-rows: 56px 1fr;
    height: 100dvh;
    overflow: hidden;
  }
  header {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 0 16px; background: var(--panel); border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .dot {
    width: 10px; height: 10px; border-radius: 50%;
    background: var(--accent); box-shadow: 0 0 12px var(--accent); flex: none;
  }
  .title { font-weight: 700; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .meta-chips { display: flex; gap: 6px; flex-wrap: nowrap; }
  .chip {
    font-size: 11px; color: var(--muted); background: var(--panel-2);
    border: 1px solid var(--border); padding: 3px 8px; border-radius: 999px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .header-actions { display: flex; align-items: center; gap: 8px; flex: none; }
  .btn {
    border: 1px solid var(--border); background: var(--panel-2); color: var(--text);
    border-radius: 8px; padding: 7px 12px; font-size: 12px; font-weight: 600;
    cursor: pointer; transition: background 0.15s, border-color 0.15s;
    display: inline-flex; align-items: center; gap: 6px;
  }
  .btn:hover { background: #1d263b; border-color: rgba(148,163,184,0.3); }
  .btn-primary {
    background: var(--accent); color: #06131f; border-color: transparent;
  }
  .btn-primary:hover { background: var(--accent-hover); }
  .btn-sm { padding: 5px 9px; font-size: 11px; }

  .workspace {
    display: grid;
    grid-template-columns: 1fr 340px;
    min-height: 0; overflow: hidden;
  }
  .stage-col {
    display: grid; grid-template-rows: 1fr auto; min-height: 0;
    background: radial-gradient(circle at 50% 45%, #111827 0%, #080b12 72%);
  }
  .stage-wrap {
    display: flex; align-items: center; justify-content: center;
    padding: 18px; min-height: 0; overflow: hidden;
  }
  .stage-frame {
    position: relative; background: #000;
    border-radius: 14px; overflow: hidden;
    box-shadow: 0 24px 70px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255,255,255,0.08);
    max-width: 100%; max-height: 100%;
    aspect-ratio: 9 / 16;
    height: 100%;
  }
  .stage-frame.wide { width: 100%; height: auto; max-height: 100%; }
  .stage-frame iframe {
    width: 100%; height: 100%; border: 0; display: block; background: #000;
  }

  .transport {
    background: var(--panel); border-top: 1px solid var(--border);
    padding: 10px 16px 12px; display: flex; flex-direction: column; gap: 8px;
  }
  .scrubber-row { display: flex; align-items: center; gap: 10px; }
  .timecode {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px; color: var(--muted); min-width: 96px;
  }
  input[type="range"] {
    flex: 1; accent-color: var(--accent); cursor: pointer; height: 6px;
  }
  .controls-row {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; flex-wrap: wrap;
  }
  .ctrl-group { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .scene-pills { display: flex; align-items: center; gap: 6px; overflow-x: auto; max-width: 100%; }
  .pill {
    font-size: 11px; padding: 4px 10px; border-radius: 999px;
    background: var(--panel-2); border: 1px solid var(--border);
    color: var(--muted); cursor: pointer; white-space: nowrap;
  }
  .pill:hover, .pill.active { color: var(--text); border-color: var(--accent); }

  aside.sidebar {
    background: var(--panel); border-left: 1px solid var(--border);
    display: flex; flex-direction: column; min-height: 0; overflow: hidden;
  }
  .sidebar-head {
    padding: 12px 14px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
  }
  .sidebar-head h2 { font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }
  .slot-list {
    flex: 1; overflow-y: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 12px;
  }
  .slot-card {
    background: var(--panel-2); border: 1px solid var(--border);
    border-radius: var(--radius); padding: 10px 12px; display: flex; flex-direction: column; gap: 8px;
  }
  .slot-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .slot-label { font-size: 12px; font-weight: 600; }
  .slot-type {
    font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--accent); background: rgba(56,189,248,0.12);
    padding: 2px 7px; border-radius: 999px;
  }
  .slot-input {
    width: 100%; background: var(--bg); color: var(--text);
    border: 1px solid var(--border); border-radius: 8px; padding: 7px 9px; font-size: 12px;
  }
  .slot-file-row { display: flex; align-items: center; gap: 8px; }
  .slot-path {
    flex: 1; font-size: 11px; color: var(--muted);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .slot-thumb {
    width: 38px; height: 38px; border-radius: 6px; object-fit: cover;
    background: #080b12; border: 1px solid var(--border); flex: none;
  }

  .mobile-tabs {
    display: none; background: var(--panel); border-top: 1px solid var(--border);
    grid-template-columns: repeat(3, 1fr);
  }
  .mobile-tab {
    padding: 11px 8px; font-size: 12px; font-weight: 600; color: var(--muted);
    background: none; border: 0; border-top: 2px solid transparent; cursor: pointer;
  }
  .mobile-tab.active { color: var(--accent); border-top-color: var(--accent); }

  .modal-backdrop {
    position: fixed; inset: 0; background: rgba(4, 7, 14, 0.75);
    backdrop-filter: blur(6px); display: none; align-items: center; justify-content: center;
    padding: 16px; z-index: 40;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    width: 100%; max-width: 440px; background: var(--panel);
    border: 1px solid var(--border); border-radius: 16px; padding: 18px;
    box-shadow: 0 24px 80px rgba(0,0,0,0.65); display: flex; flex-direction: column; gap: 14px;
  }
  .modal-head { display: flex; align-items: center; justify-content: space-between; }
  .modal-head h3 { font-size: 15px; font-weight: 700; }
  .field { display: flex; flex-direction: column; gap: 6px; }
  .field label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; }
  .field select {
    background: var(--bg); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 9px 10px; font-size: 13px;
  }
  .export-status {
    font-size: 12px; padding: 10px 12px; border-radius: 10px;
    background: var(--panel-2); border: 1px solid var(--border);
    color: var(--muted); display: none; word-break: break-word;
  }
  .export-status.show { display: block; }
  .export-status a { color: var(--accent); font-weight: 600; text-decoration: none; }

  @media (max-width: 919px) {
    .app { grid-template-rows: 52px 1fr 44px; }
    .meta-chips { display: none; }
    .workspace { grid-template-columns: 1fr; }
    aside.sidebar { display: none; border-left: 0; }
    .workspace.show-slots .stage-col { display: none; }
    .workspace.show-slots aside.sidebar { display: flex; }
    .mobile-tabs { display: grid; }
    .stage-wrap { padding: 10px; }
    .btn { min-height: 36px; }
  }
</style>
</head>
<body>
<div class="app">
  <header>
    <div class="brand">
      <span class="dot"></span>
      <span class="title" id="proj-title">Motion Studio</span>
      <div class="meta-chips">
        <span class="chip" id="chip-aspect">9:16</span>
        <span class="chip" id="chip-fps">30 fps</span>
        <span class="chip" id="chip-mode">editorial-story</span>
      </div>
    </div>
    <div class="header-actions">
      <button class="btn btn-primary" id="btn-open-export">Export MP4</button>
    </div>
  </header>

  <div class="workspace" id="workspace">
    <section class="stage-col">
      <div class="stage-wrap">
        <div class="stage-frame" id="stage-frame">
          <iframe id="preview-iframe" title="Motion Studio Stage"></iframe>
        </div>
      </div>

      <div class="transport">
        <div class="scrubber-row">
          <span class="timecode" id="timecode">0.00s / 8.00s</span>
          <input type="range" id="scrubber" min="0" max="8" step="0.01" value="0" />
          <span class="timecode" id="framecode" style="text-align:right;min-width:64px">f 0</span>
        </div>
        <div class="controls-row">
          <div class="ctrl-group">
            <button class="btn btn-sm" id="btn-play">Play</button>
            <button class="btn btn-sm" id="btn-prev-f">-1f</button>
            <button class="btn btn-sm" id="btn-next-f">+1f</button>
            <button class="btn btn-sm" id="btn-rate">1x</button>
            <button class="btn btn-sm" id="btn-loop">Loop: On</button>
          </div>
          <div class="scene-pills" id="scene-pills"></div>
        </div>
      </div>
    </section>

    <aside class="sidebar">
      <div class="sidebar-head">
        <h2>Slots &amp; Assets</h2>
        <button class="btn btn-sm" id="btn-reload">Reload</button>
      </div>
      <div class="slot-list" id="slot-list"></div>
    </aside>
  </div>

  <nav class="mobile-tabs">
    <button class="mobile-tab active" data-tab="stage">Preview</button>
    <button class="mobile-tab" data-tab="slots">Slots</button>
    <button class="mobile-tab" data-tab="export">Export MP4</button>
  </nav>
</div>

<div class="modal-backdrop" id="export-modal">
  <div class="modal">
    <div class="modal-head">
      <h3>Export MP4</h3>
      <button class="btn btn-sm" id="btn-close-export">Close</button>
    </div>
    <div class="field">
      <label for="exp-quality">Quality</label>
      <select id="exp-quality">
        <option value="draft">Draft (540p · Fast)</option>
        <option value="hd" selected>HD (1080p · Balanced)</option>
        <option value="master">Master (1080p · CRF 16)</option>
      </select>
    </div>
    <div class="field">
      <label for="exp-fps">Frame Rate (FPS)</label>
      <select id="exp-fps">
        <option value="24">24 fps (Cinema)</option>
        <option value="30" selected>30 fps (Standard)</option>
        <option value="60">60 fps (Smooth)</option>
      </select>
    </div>
    <div class="field">
      <label for="exp-post">Post-Process</label>
      <select id="exp-post">
        <option value="clean-frame" selected>Clean Frame (CapCut / AE Ready)</option>
        <option value="finished-35mm">35mm Indie Finish (Grain + Vignette)</option>
      </select>
    </div>
    <div class="export-status" id="export-status"></div>
    <div style="display:flex;justify-content:flex-end;gap:8px">
      <button class="btn" id="btn-cancel-export">Cancel</button>
      <button class="btn btn-primary" id="btn-run-export">Render MP4</button>
    </div>
  </div>
</div>

<script>
  let project = null;
  let playing = false;
  let loop = true;
  const rates = [1, 0.5, 0.25];
  let rateIdx = 0;
  let currentSec = 0;
  let pollTimer = null;

  const iframe = document.getElementById("preview-iframe");
  const stageFrame = document.getElementById("stage-frame");
  const scrubber = document.getElementById("scrubber");
  const timecode = document.getElementById("timecode");
  const framecode = document.getElementById("framecode");
  const btnPlay = document.getElementById("btn-play");
  const btnRate = document.getElementById("btn-rate");
  const btnLoop = document.getElementById("btn-loop");
  const scenePills = document.getElementById("scene-pills");
  const slotList = document.getElementById("slot-list");
  const workspace = document.getElementById("workspace");
  const exportModal = document.getElementById("export-modal");
  const exportStatus = document.getElementById("export-status");

  function post(msg) {
    iframe.contentWindow?.postMessage(msg, "*");
  }

  function applyAspect(aspect) {
    const [w, h] = String(aspect || "9:16").split(":").map(Number);
    if (w > 0 && h > 0) {
      stageFrame.style.aspectRatio = w + " / " + h;
      stageFrame.classList.toggle("wide", w >= h);
    }
  }

  function renderScenes() {
    scenePills.innerHTML = "";
    (project?.scenes || []).forEach((sc) => {
      const b = document.createElement("button");
      b.className = "pill";
      b.textContent = sc.label || sc.id;
      b.onclick = () => post({ type: "seek", timeSec: Number(sc.startSec) || 0 });
      scenePills.appendChild(b);
    });
  }

  function renderSlots() {
    slotList.innerHTML = "";
    (project?.slots || []).forEach((slot) => {
      const card = document.createElement("div");
      card.className = "slot-card";

      const top = document.createElement("div");
      top.className = "slot-top";
      top.innerHTML =
        '<span class="slot-label">' + escapeHtml(slot.label || slot.id) + "</span>" +
        '<span class="slot-type">' + escapeHtml(slot.type || "text") + "</span>";
      card.appendChild(top);

      if (slot.type === "text" || slot.type === "color") {
        const inp = document.createElement("input");
        inp.className = "slot-input";
        inp.type = slot.type === "color" ? "color" : "text";
        inp.value = slot.value || "";
        if (slot.type === "color") inp.style.height = "36px";
        inp.onchange = () => updateSlotValue(slot.id, inp.value);
        card.appendChild(inp);
      } else {
        const row = document.createElement("div");
        row.className = "slot-file-row";
        if (slot.type === "image" && slot.value) {
          const thumb = document.createElement("img");
          thumb.className = "slot-thumb";
          thumb.src = "/" + slot.value.replace(/^\\/+/, "") + "?v=" + Date.now();
          row.appendChild(thumb);
        }
        const pathEl = document.createElement("span");
        pathEl.className = "slot-path";
        pathEl.textContent = slot.value || "(empty placeholder)";
        row.appendChild(pathEl);

        const fileInp = document.createElement("input");
        fileInp.type = "file";
        fileInp.style.display = "none";
        fileInp.accept =
          slot.type === "image" ? "image/*" : slot.type === "video" ? "video/*" : "audio/*";
        fileInp.onchange = async () => {
          const f = fileInp.files?.[0];
          if (!f) return;
          const res = await fetch("/api/slots/" + encodeURIComponent(slot.id) + "/upload", {
            method: "POST",
            headers: { "Content-Type": f.type || "application/octet-stream", "X-Filename": f.name },
            body: f,
          });
          const data = await res.json();
          if (data.project) {
            project = data.project;
            renderSlots();
            post({ type: "slots-updated", project });
          }
        };
        const btn = document.createElement("button");
        btn.className = "btn btn-sm";
        btn.textContent = "Replace";
        btn.onclick = () => fileInp.click();
        row.appendChild(btn);
        row.appendChild(fileInp);
        card.appendChild(row);
      }
      slotList.appendChild(card);
    });
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  async function updateSlotValue(slotId, value) {
    const res = await fetch("/api/project", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: slotId, value } }),
    });
    const data = await res.json();
    if (data.project) {
      project = data.project;
      post({ type: "slots-updated", project });
    }
  }

  async function loadProject() {
    const res = await fetch("/api/project");
    const data = await res.json();
    project = data.project;
    document.getElementById("proj-title").textContent = project.title || "Motion Studio";
    document.getElementById("chip-aspect").textContent = project.aspect || "9:16";
    document.getElementById("chip-fps").textContent = (project.fps || 30) + " fps";
    document.getElementById("chip-mode").textContent = project.creative_mode || "editorial-story";
    document.getElementById("exp-fps").value = String(project.fps || 30);
    scrubber.max = String(project.durationSec || 8);
    applyAspect(project.aspect);
    iframe.src = "/" + String(project.entry || "preview.html").replace(/^\\/+/, "");
    renderScenes();
    renderSlots();
  }

  window.addEventListener("message", (ev) => {
    const msg = ev.data || {};
    if (msg.type === "timeupdate") {
      currentSec = Number(msg.timeSec) || 0;
      const dur = Number(msg.durationSec) || Number(project?.durationSec) || 8;
      const fps = Number(project?.fps) || 30;
      playing = Boolean(msg.playing);
      btnPlay.textContent = playing ? "Pause" : "Play";
      scrubber.value = String(currentSec);
      timecode.textContent = currentSec.toFixed(2) + "s / " + dur.toFixed(2) + "s";
      framecode.textContent = "f " + Math.round(currentSec * fps);
    }
  });

  btnPlay.onclick = () => post({ type: playing ? "pause" : "play" });
  document.getElementById("btn-prev-f").onclick = () => {
    const step = 1 / (Number(project?.fps) || 30);
    post({ type: "pause" });
    post({ type: "seek", timeSec: Math.max(0, currentSec - step) });
  };
  document.getElementById("btn-next-f").onclick = () => {
    const step = 1 / (Number(project?.fps) || 30);
    post({ type: "pause" });
    post({ type: "seek", timeSec: currentSec + step });
  };
  btnRate.onclick = () => {
    rateIdx = (rateIdx + 1) % rates.length;
    btnRate.textContent = rates[rateIdx] + "x";
    post({ type: "rate", rate: rates[rateIdx] });
  };
  btnLoop.onclick = () => {
    loop = !loop;
    btnLoop.textContent = "Loop: " + (loop ? "On" : "Off");
    post({ type: "loop", loop });
  };
  scrubber.oninput = () => post({ type: "seek", timeSec: Number(scrubber.value) });
  document.getElementById("btn-reload").onclick = loadProject;

  function openExport() { exportModal.classList.add("open"); }
  function closeExport() { exportModal.classList.remove("open"); }
  document.getElementById("btn-open-export").onclick = openExport;
  document.getElementById("btn-close-export").onclick = closeExport;
  document.getElementById("btn-cancel-export").onclick = closeExport;

  document.querySelectorAll(".mobile-tab").forEach((tab) => {
    tab.onclick = () => {
      const target = tab.dataset.tab;
      if (target === "export") { openExport(); return; }
      document.querySelectorAll(".mobile-tab").forEach((t) => t.classList.toggle("active", t === tab));
      workspace.classList.toggle("show-slots", target === "slots");
    };
  });

  async function pollExport() {
    const res = await fetch("/api/export/status");
    const st = await res.json();
    exportStatus.classList.add("show");
    if (st.state === "running") {
      exportStatus.textContent = "Rendering locally (" + st.quality + " @ " + st.fps + " fps)...";
    } else if (st.state === "done") {
      clearInterval(pollTimer);
      exportStatus.innerHTML =
        'Export complete: <a href="' + st.downloadUrl + '" download>' + escapeHtml(st.filename) + "</a>";
    } else if (st.state === "error") {
      clearInterval(pollTimer);
      exportStatus.textContent = "Export error: " + (st.error || "Unknown error");
    }
  }

  document.getElementById("btn-run-export").onclick = async () => {
    const body = {
      quality: document.getElementById("exp-quality").value,
      fps: Number(document.getElementById("exp-fps").value),
      postProcess: document.getElementById("exp-post").value,
    };
    exportStatus.classList.add("show");
    exportStatus.textContent = "Starting local render...";
    const res = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      exportStatus.textContent = data.error || "Export failed to start.";
      return;
    }
    clearInterval(pollTimer);
    pollTimer = setInterval(pollExport, 900);
    pollExport();
  };

  loadProject();
</script>
</body>
</html>
`;
}

function buildExportPlan(projectDir, project, opts) {
  const qualityKey = QUALITY_PRESETS[opts.quality] ? opts.quality : "hd";
  const preset = QUALITY_PRESETS[qualityKey];
  const fps = [24, 30, 60].includes(Number(opts.fps)) ? Number(opts.fps) : Number(project.fps) || 30;
  const postProcess = opts.postProcess === "finished-35mm" ? "finished-35mm" : "clean-frame";
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const filename = `export_${qualityKey}_${fps}fps_${stamp}.mp4`;
  const outPath = path.join(projectDir, "out", filename);

  const engine = String(project.engine || "kine").toLowerCase();
  const renderSource = project.renderSource ? safeResolveInside(projectDir, project.renderSource) : null;

  if (engine === "remotion" && fs.existsSync(path.join(projectDir, "package.json"))) {
    const compId = project.compositionId || "Main";
    const npxBin = process.platform === "win32" ? "npx.cmd" : "npx";
    return {
      ok: true,
      engine: "remotion",
      quality: qualityKey,
      fps,
      postProcess,
      filename,
      outPath,
      command: [npxBin, "remotion", "render", compId, outPath, `--fps=${fps}`, `--crf=${preset.crf}`],
    };
  }

  if (renderSource && fs.existsSync(renderSource) && renderSource.endsWith(".kine")) {
    const pyBin = whichSimple(["python3", "python"]) || "python3";
    return {
      ok: true,
      engine: "kine",
      quality: qualityKey,
      fps,
      postProcess,
      filename,
      outPath,
      command: [pyBin, "-m", "kine", "render", renderSource, "-o", outPath, "--fps", String(fps)],
    };
  }

  return {
    ok: false,
    engine,
    quality: qualityKey,
    fps,
    postProcess,
    filename,
    outPath,
    error: `No renderable source found in project (expected '${project.renderSource || "scene.kine"}' or a Remotion package.json).`,
  };
}

function readJsonBody(req, maxBytes = 2 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    req.on("data", (c) => {
      total += c.length;
      if (total > maxBytes) {
        reject(new Error("Payload too large"));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => {
      try {
        resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf-8")) : {});
      } catch (err) {
        reject(err);
      }
    });
    req.on("error", reject);
  });
}

function readRawBody(req, maxBytes = 100 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    req.on("data", (c) => {
      total += c.length;
      if (total > maxBytes) {
        reject(new Error("Upload exceeds 100 MB limit"));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

export function createStudioServer(projectDir, opts = {}) {
  const rootDir = path.resolve(projectDir);
  if (!fs.existsSync(path.join(rootDir, "project.json"))) {
    scaffoldStudioProject(rootDir, opts);
  }
  fs.mkdirSync(path.join(rootDir, "assets"), { recursive: true });
  fs.mkdirSync(path.join(rootDir, "audio"), { recursive: true });
  fs.mkdirSync(path.join(rootDir, "out"), { recursive: true });

  const projectJsonPath = path.join(rootDir, "project.json");
  let exportState = { state: "idle" };

  function loadProject() {
    return JSON.parse(fs.readFileSync(projectJsonPath, "utf-8"));
  }
  function saveProject(data) {
    fs.writeFileSync(projectJsonPath, JSON.stringify(data, null, 2) + "\n", "utf-8");
  }
  function sendJson(res, status, obj) {
    const body = JSON.stringify(obj);
    res.writeHead(status, {
      "Content-Type": "application/json; charset=utf-8",
      "Content-Length": Buffer.byteLength(body),
      "Cache-Control": "no-store",
    });
    res.end(body);
  }

  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url || "/", "http://127.0.0.1");
      const pathname = decodeURIComponent(url.pathname);

      if (req.method === "GET" && pathname === "/") {
        const html = buildWorkbenchHtml();
        res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
        res.end(html);
        return;
      }

      if (req.method === "GET" && pathname === "/api/project") {
        sendJson(res, 200, { project: loadProject() });
        return;
      }

      if (req.method === "PATCH" && pathname === "/api/project") {
        const body = await readJsonBody(req);
        const proj = loadProject();
        if (body.slotUpdate && typeof body.slotUpdate.id === "string") {
          const slot = (proj.slots || []).find((s) => s.id === body.slotUpdate.id);
          if (slot) slot.value = String(body.slotUpdate.value ?? "");
        }
        if (typeof body.title === "string") proj.title = body.title;
        if (typeof body.creative_mode === "string") proj.creative_mode = body.creative_mode;
        saveProject(proj);
        sendJson(res, 200, { project: proj });
        return;
      }

      const uploadMatch = pathname.match(/^\/api\/slots\/([^/]+)\/upload$/);
      if (req.method === "POST" && uploadMatch) {
        const slotId = uploadMatch[1];
        const proj = loadProject();
        const slot = (proj.slots || []).find((s) => s.id === slotId);
        if (!slot) {
          sendJson(res, 404, { error: `Unknown slot '${slotId}'` });
          return;
        }
        const allowed = ALLOWED_SLOT_EXTS[slot.type];
        if (!allowed) {
          sendJson(res, 400, { error: `Slot '${slotId}' of type '${slot.type}' does not accept file uploads.` });
          return;
        }
        const rawName = req.headers["x-filename"] || `${slotId}.bin`;
        const cleanName = sanitizeFilename(rawName);
        const ext = path.extname(cleanName).toLowerCase();
        if (!allowed.has(ext)) {
          sendJson(res, 400, { error: `Unsupported extension '${ext}' for ${slot.type} slot.` });
          return;
        }
        const subDir = slot.type === "audio" ? "audio" : "assets";
        const buf = await readRawBody(req);
        const relPath = `${subDir}/${slotId}_${cleanName}`;
        const absPath = safeResolveInside(rootDir, relPath);
        if (!absPath) {
          sendJson(res, 400, { error: "Invalid destination path" });
          return;
        }
        fs.writeFileSync(absPath, buf);
        slot.value = relPath;
        saveProject(proj);
        sendJson(res, 200, { ok: true, relPath, bytes: buf.length, project: proj });
        return;
      }

      if (req.method === "GET" && pathname === "/api/export/status") {
        sendJson(res, 200, exportState);
        return;
      }

      if (req.method === "POST" && pathname === "/api/export") {
        const body = await readJsonBody(req);
        const proj = loadProject();
        const plan = buildExportPlan(rootDir, proj, body);
        if (body.dryRun) {
          sendJson(res, 200, { dry_run: true, ...plan });
          return;
        }
        if (!plan.ok) {
          exportState = { state: "error", error: plan.error };
          sendJson(res, 400, { error: plan.error, plan });
          return;
        }
        exportState = {
          state: "running",
          quality: plan.quality,
          fps: plan.fps,
          postProcess: plan.postProcess,
          filename: plan.filename,
        };
        const [cmd, ...cmdArgs] = plan.command;
        const child = spawn(cmd, cmdArgs, { cwd: rootDir, stdio: ["ignore", "pipe", "pipe"] });
        let stderrBuf = "";
        child.stderr.on("data", (d) => {
          stderrBuf = (stderrBuf + d.toString()).slice(-2000);
        });
        child.on("close", (code) => {
          if (code === 0 && fs.existsSync(plan.outPath)) {
            exportState = {
              state: "done",
              quality: plan.quality,
              fps: plan.fps,
              filename: plan.filename,
              downloadUrl: `/out/${encodeURIComponent(plan.filename)}`,
            };
          } else {
            exportState = {
              state: "error",
              error: stderrBuf.trim() || `Renderer exited with code ${code}`,
            };
          }
        });
        child.on("error", (err) => {
          exportState = { state: "error", error: err.message };
        });
        sendJson(res, 202, { ok: true, status: exportState });
        return;
      }

      if (req.method === "GET") {
        const target = safeResolveInside(rootDir, pathname);
        if (target && fs.existsSync(target) && fs.statSync(target).isFile()) {
          const ext = path.extname(target).toLowerCase();
          const mime = MIME_TYPES[ext] || "application/octet-stream";
          res.writeHead(200, { "Content-Type": mime, "Cache-Control": "no-store" });
          fs.createReadStream(target).pipe(res);
          return;
        }
      }

      res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("Not Found");
    } catch (err) {
      sendJson(res, 500, { error: err?.message || String(err) });
    }
  });

  return server;
}

export async function startStudioServer(projectDir, opts = {}) {
  const port = Number(opts.port) || 4310;
  const host = opts.host || "127.0.0.1";
  const server = createStudioServer(projectDir, opts);
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, host, resolve);
  });
  const addr = server.address();
  const actualPort = typeof addr === "object" && addr ? addr.port : port;
  return { server, host, port: actualPort, url: `http://${host}:${actualPort}` };
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const dir = process.argv[2] || process.cwd();
  const portFlagIdx = process.argv.indexOf("--port");
  const port = portFlagIdx >= 0 ? Number(process.argv[portFlagIdx + 1]) : 4310;
  startStudioServer(dir, { port }).then(({ url }) => {
    console.log(`Motion Studio Workbench running at ${url}`);
    console.log(`Project directory: ${path.resolve(dir)}`);
    console.log("Press Ctrl+C to stop.");
  });
}
