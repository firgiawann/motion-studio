#!/usr/bin/env node
/**
 * Motion Studio Localhost Workbench Server (Zero-Dependency Node.js).
 *
 * Single-source-of-truth KINE Workbench:
 * - Materializes `scene.resolved.kine` from `scene.kine.tmpl` + `project.json` slots
 * - Proxies live WYSIWYG frames directly from `python -m kine preview` (/kine/frame)
 * - Honest Frame-Scrub + Cached Playback UI (Zero Badge inside stage)
 * - Real local MP4 export via `kine render` (scale + !canvas FPS) + optional FFmpeg
 *   master CRF 16 / 35mm finish pass + post-export `ffprobe` A/V parity report
 * - Remotion projects are routed to native `npx remotion studio --props=project.json`
 *   and `npx remotion render --props=project.json`
 */

import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import zlib from "node:zlib";
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");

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
  ".aac": "audio/aac",
};

// Note: PIL Image.open() in KINE does not rasterize SVG, so image slots require raster formats.
const ALLOWED_SLOT_EXTS = {
  image: new Set([".png", ".jpg", ".jpeg", ".webp", ".gif"]),
  video: new Set([".mp4", ".webm", ".mov"]),
  audio: new Set([".wav", ".mp3", ".m4a", ".ogg", ".aac"]),
};

const QUALITY_PRESETS = {
  draft: { label: "Draft (0.5x Scale · Fast)", scale: 0.5, crf: 24, reencodeMaster: false },
  hd: { label: "HD (1.0x Native · Standard)", scale: 1.0, crf: 20, reencodeMaster: false },
  master: { label: "Master (1.0x · CRF 16)", scale: 1.0, crf: 16, reencodeMaster: true },
};

const STARTER_MODES = new Set(["music-amv", "editorial-story", "product-explainer"]);
const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;
const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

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

function findPythonBin() {
  const candidates = [];
  const venvPy =
    process.platform === "win32"
      ? path.join(REPO_ROOT, ".venv", "Scripts", "python.exe")
      : path.join(REPO_ROOT, ".venv", "bin", "python");
  if (fs.existsSync(venvPy)) candidates.push(venvPy);

  const finder = process.platform === "win32" ? "where" : "which";
  const names = process.platform === "win32" ? ["python", "python3"] : ["python3", "python"];
  for (const name of names) {
    const res = spawnSync(finder, [name], { encoding: "utf-8" });
    if (res.status === 0 && res.stdout.trim()) {
      for (const line of res.stdout.trim().split(/\r?\n/)) {
        const trimmed = line.trim();
        if (trimmed && !candidates.includes(trimmed)) candidates.push(trimmed);
      }
    }
  }

  // Filter out Windows Microsoft Store AppExecutionAlias stubs by checking actual execution
  for (const cand of candidates) {
    if (process.platform === "win32" && /\\WindowsApps\\python/i.test(cand)) continue;
    const probe = spawnSync(cand, ["-c", "import sys; print(sys.version_info[0])"], {
      encoding: "utf-8",
      stdio: ["ignore", "pipe", "pipe"],
    });
    if (probe.status === 0 && probe.stdout.trim() === "3") {
      return cand;
    }
  }
  return null;
}

function buildPythonEnv() {
  const env = { ...process.env, PYTHONUNBUFFERED: "1" };
  const kineDir = path.join(REPO_ROOT, "packages", "kine-engine");
  const msDir = path.join(REPO_ROOT, "packages", "motion-studio");
  const extras = [kineDir, msDir].filter((d) => fs.existsSync(d));
  if (extras.length > 0) {
    const sep = path.delimiter;
    env.PYTHONPATH = env.PYTHONPATH ? `${extras.join(sep)}${sep}${env.PYTHONPATH}` : extras.join(sep);
  }
  return env;
}

export function safeResolveInside(rootDir, relPath) {
  const raw = String(relPath || "").trim();
  if (!raw || raw.includes("\0")) return null;
  if (/^[a-zA-Z]:/.test(raw) || raw.startsWith("\\\\")) return null;
  const cleaned = raw.replace(/^[/\\]+/, "");
  const rootResolved = path.resolve(rootDir);
  const resolved = path.resolve(rootResolved, cleaned);
  if (resolved !== rootResolved && !resolved.startsWith(rootResolved + path.sep)) {
    return null;
  }
  return resolved;
}

function sanitizeFilename(name, fallbackExt = ".bin") {
  const base = path.basename(String(name || "upload"));
  const ext = path.extname(base).toLowerCase() || fallbackExt;
  const stem =
    path
      .basename(base, ext)
      .replace(/[^a-zA-Z0-9_-]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 48) || "asset";
  return `${stem}${ext}`;
}

function toPosixRelative(rootDir, absPath) {
  return path.relative(path.resolve(rootDir), absPath).split(path.sep).join("/");
}

// Pure-Node minimal RGB PNG generator (zero external deps, PIL-compatible)
const CRC_TABLE = (() => {
  const tbl = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    tbl[n] = c >>> 0;
  }
  return tbl;
})();

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const tBuf = Buffer.from(type, "ascii");
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([tBuf, data])), 0);
  return Buffer.concat([len, tBuf, data, crcBuf]);
}

export function createPlaceholderPng(width = 320, height = 400) {
  const stride = width * 3 + 1;
  const raw = Buffer.alloc(stride * height);
  const cx = width * 0.5;
  const cy = height * 0.44;
  const rOuter = Math.min(width, height) * 0.34;
  const rInner = Math.min(width, height) * 0.19;
  for (let y = 0; y < height; y++) {
    const rowOff = y * stride;
    raw[rowOff] = 0; // filter: None
    const fy = y / Math.max(1, height - 1);
    for (let x = 0; x < width; x++) {
      const fx = x / Math.max(1, width - 1);
      let r = Math.round(15 + fx * 18 + fy * 14);
      let g = Math.round(23 + fx * 34 + fy * 28);
      let b = Math.round(42 + fx * 58 + fy * 52);
      const dist = Math.hypot(x - cx, y - cy);
      if (dist < rOuter) {
        r = Math.min(255, r + 14);
        g = Math.min(255, g + 34);
        b = Math.min(255, b + 52);
      }
      if (dist < rInner) {
        r = Math.min(255, r + 18);
        g = Math.min(255, g + 56);
        b = Math.min(255, b + 78);
      }
      const off = rowOff + 1 + x * 3;
      raw[off] = r;
      raw[off + 1] = g;
      raw[off + 2] = b;
    }
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 2; // RGB
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  return Buffer.concat([
    sig,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", zlib.deflateSync(raw, { level: 6 })),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function escapeKineString(val) {
  return String(val ?? "")
    .replace(/\0/g, "")
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/\r\n|\r|\n/g, "\\n");
}

function validateAndFormatSlot(slot, rawValue, projectDir) {
  const val = String(rawValue ?? "");
  const type = String(slot.type || "text").toLowerCase();

  if (type === "color") {
    const trimmed = val.trim();
    if (!HEX_COLOR_RE.test(trimmed)) {
      const err = new Error(`Invalid hex color '${trimmed}' for slot '${slot.id}' (expected #RRGGBB).`);
      err.statusCode = 400;
      throw err;
    }
    return trimmed;
  }

  if (type === "image" || type === "audio") {
    const trimmed = val.trim();
    if (!trimmed) return "";
    if (type === "audio" && trimmed.toLowerCase().startsWith("synthetic:")) {
      return escapeKineString(trimmed);
    }
    if (trimmed.includes("..")) {
      const err = new Error(`Path traversal rejected for slot '${slot.id}': '${trimmed}'`);
      err.statusCode = 400;
      throw err;
    }
    const resolved = safeResolveInside(projectDir, trimmed);
    if (!resolved) {
      const err = new Error(`Asset path escapes project directory for slot '${slot.id}': '${trimmed}'`);
      err.statusCode = 400;
      throw err;
    }
    return escapeKineString(toPosixRelative(projectDir, resolved));
  }

  return escapeKineString(val);
}

export function resolveSceneTemplate(tmplText, project, projectDir, overrides = {}) {
  const width = Math.max(64, Number(overrides.width ?? project.width) || 1080);
  const height = Math.max(64, Number(overrides.height ?? project.height) || 1920);
  const fps = Math.max(1, Math.min(120, Number(overrides.fps ?? project.fps) || 30));
  const dur = Math.max(0.2, Number(overrides.durationSec ?? project.durationSec) || 6);

  const values = {
    width: String(Math.round(width)),
    height: String(Math.round(height)),
    fps: String(Math.round(fps)),
    dur: Number.isInteger(dur) ? `${dur}.0` : String(dur),
  };

  for (const slot of project.slots || []) {
    values[slot.id] = validateAndFormatSlot(slot, slot.value, projectDir);
  }

  // Handle conditional blocks: {{#slot_id}}...{{/slot_id}}
  let out = String(tmplText).replace(
    /\{\{#([a-zA-Z0-9_-]+)\}\}([\s\S]*?)\{\{\/\1\}\}/g,
    (_match, key, inner) => {
      const v = values[key];
      return v && String(v).trim().length > 0 ? inner.replace(/^\r?\n/, "").replace(/\r?\n$/, "") : "";
    }
  );

  // Replace {{key}} tokens
  out = out.replace(/\{\{([a-zA-Z0-9_-]+)\}\}/g, (_match, key) => {
    return key in values ? values[key] : "";
  });

  // Clean up collapsed empty lines
  out = out.replace(/\n{3,}/g, "\n\n").trim() + "\n";
  return out;
}

function loadStarterTemplate(creativeMode) {
  const modeKey = STARTER_MODES.has(creativeMode) ? creativeMode : "editorial-story";
  const starterPath = path.join(REPO_ROOT, "starters", modeKey, "scene.kine.tmpl");
  if (fs.existsSync(starterPath)) {
    return fs.readFileSync(starterPath, "utf-8");
  }
  return `; Fallback Motion Studio starter
!canvas {{width}}x{{height}}@{{fps}} dur={{dur}}s bg=#080B12
!scene s01 dur={{dur}}s at=0.0s
{{#bgm_track}}
#bgm audio.src src="{{bgm_track}}"
{{/bgm_track}}
#s01_bg rect pos=(0,0) box=({{width}},{{height}}) fill=#0F172A
#s01_title text txt="{{headline}}" size=52 font="sans-bold" pos=(0,0) fill={{accent_color}}
`;
}

export function materializeScene(projectDir, project, overrides = {}, outFilename = "scene.resolved.kine") {
  const dir = path.resolve(projectDir);
  const tmplRel = project.templateSource || "scene.kine.tmpl";
  const tmplPath = safeResolveInside(dir, tmplRel);
  const outPath = safeResolveInside(dir, outFilename);
  if (!outPath) throw new Error(`Invalid output scene path: ${outFilename}`);

  if (tmplPath && fs.existsSync(tmplPath)) {
    const tmplText = fs.readFileSync(tmplPath, "utf-8");
    const resolvedText = resolveSceneTemplate(tmplText, project, dir, overrides);
    fs.writeFileSync(outPath, resolvedText, "utf-8");
    return outPath;
  }

  // Fallback: raw renderSource .kine file (patch !canvas FPS if overridden)
  const fallbackRel = project.renderSource || "scene.kine";
  const fallbackPath = safeResolveInside(dir, fallbackRel);
  if (fallbackPath && fs.existsSync(fallbackPath)) {
    let raw = fs.readFileSync(fallbackPath, "utf-8");
    if (overrides.fps) {
      raw = raw.replace(/^(!canvas\s+\d+x\d+)@\d+/m, `$1@${Math.round(Number(overrides.fps))}`);
    }
    fs.writeFileSync(outPath, raw, "utf-8");
    return outPath;
  }

  return null;
}

export function scaffoldStudioProject(projectDir, opts = {}) {
  const dir = path.resolve(projectDir);
  const title = opts.title || path.basename(dir) || "Motion Studio Edit";
  const aspect = opts.aspect || "9:16";
  const creativeMode = opts.creativeMode || "editorial-story";
  const engine = String(opts.engine || "kine").toLowerCase();
  const fps = Number(opts.fps) || 30;
  const durationSec = Number(opts.durationSec) || 4;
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

  const placeholderPngPath = path.join(dir, "assets", "hero_placeholder.png");
  if (!fs.existsSync(placeholderPngPath) || opts.overwrite) {
    fs.writeFileSync(placeholderPngPath, createPlaceholderPng(320, 400));
  }

  const defaultAccent =
    creativeMode === "music-amv"
      ? "#F43F5E"
      : creativeMode === "product-explainer"
        ? "#38BDF8"
        : "#D97706";

  const projectJsonPath = path.join(dir, "project.json");
  const isHtml = engine === "html";
  const projectData = {
    schema: "motion-studio/project@2",
    title,
    creative_mode: creativeMode,
    engine,
    aspect,
    width: dims.width,
    height: dims.height,
    fps,
    durationSec,
    ...(isHtml
      ? {
          entry: "stage.html",
          templateSource: null,
          renderSource: "stage.html",
        }
      : {
          templateSource: "scene.kine.tmpl",
          renderSource: "scene.resolved.kine",
        }),
    scenes: [
      { id: "s01", label: "Intro", startSec: 0, endSec: Number((durationSec * 0.35).toFixed(2)) },
      { id: "s02", label: "Hero", startSec: Number((durationSec * 0.35).toFixed(2)), endSec: Number((durationSec * 0.75).toFixed(2)) },
      { id: "s03", label: "Outro", startSec: Number((durationSec * 0.75).toFixed(2)), endSec: durationSec },
    ],
    slots: [
      {
        id: "hero_photo",
        label: "Hero Photo (PNG/JPG/WebP)",
        type: "image",
        value: "assets/hero_placeholder.png",
        default: "assets/hero_placeholder.png",
      },
      {
        id: "bgm_track",
        label: "Audio Track (WAV/MP3/M4A)",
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
        value: creativeMode === "music-amv" ? "BEAT SYNC EDIT" : "Motion Studio v3.2",
        default: creativeMode === "music-amv" ? "BEAT SYNC EDIT" : "Motion Studio v3.2",
      },
      {
        id: "accent_color",
        label: "Accent Color",
        type: "color",
        value: defaultAccent,
        default: defaultAccent,
      },
    ],
  };

  if (!fs.existsSync(projectJsonPath) || opts.overwrite) {
    fs.writeFileSync(projectJsonPath, JSON.stringify(projectData, null, 2) + "\n", "utf-8");
  }

  const tmplPath = path.join(dir, "scene.kine.tmpl");
  if (engine === "kine" && (!fs.existsSync(tmplPath) || opts.overwrite)) {
    fs.writeFileSync(tmplPath, loadStarterTemplate(creativeMode), "utf-8");
  }

  const stageHtmlPath = path.join(dir, "stage.html");
  if (engine === "html" && (!fs.existsSync(stageHtmlPath) || opts.overwrite)) {
    const starterStage = path.join(REPO_ROOT, "starters", "html-editorial", "stage.html");
    if (fs.existsSync(starterStage)) {
      fs.copyFileSync(starterStage, stageHtmlPath);
    }
  }

  const currentProject = JSON.parse(fs.readFileSync(projectJsonPath, "utf-8"));
  let resolvedScene = null;
  if (currentProject.engine === "kine") {
    resolvedScene = materializeScene(dir, currentProject);
  }

  return {
    projectDir: dir,
    projectJson: projectJsonPath,
    templateScene: engine === "kine" ? tmplPath : null,
    resolvedScene,
    stageHtml: engine === "html" ? stageHtmlPath : null,
    assetsDir: path.join(dir, "assets"),
    audioDir: path.join(dir, "audio"),
    outDir: path.join(dir, "out"),
    project: currentProject,
  };
}

class KinePreviewManager {
  constructor(rootDir, loadProjectFn) {
    this.rootDir = rootDir;
    this.loadProject = loadProjectFn;
    this.proc = null;
    this.url = null;
    this.lastError = null;
    this.startingPromise = null;
    this.restartTimer = null;
    this.closed = false;
  }

  async ensureRunning() {
    if (this.closed) throw new Error("Preview manager is closed");
    if (this.url && this.proc && this.proc.exitCode === null) {
      return this.url;
    }
    if (this.startingPromise) return this.startingPromise;
    this.startingPromise = this._startInternal().finally(() => {
      this.startingPromise = null;
    });
    return this.startingPromise;
  }

  async _startInternal() {
    this.stopChild();
    this.lastError = null;

    const proj = this.loadProject();
    if (String(proj.engine || "kine").toLowerCase() !== "kine") {
      this.lastError = "Preview proxy is KINE-only. For Remotion projects, run: npx remotion studio --props=project.json";
      throw new Error(this.lastError);
    }

    const pyBin = findPythonBin();
    if (!pyBin) {
      this.lastError = "Python 3 not found on PATH. Install Python 3.10+ and kine-engine to enable WYSIWYG KINE preview.";
      throw new Error(this.lastError);
    }

    const scenePath = materializeScene(this.rootDir, proj);
    if (!scenePath) {
      this.lastError = "No KINE scene template or renderSource found (expected scene.kine.tmpl or scene.kine).";
      throw new Error(this.lastError);
    }

    const env = buildPythonEnv();
    return new Promise((resolve, reject) => {
      const child = spawn(
        pyBin,
        ["-u", "-m", "kine", "preview", scenePath, "--host", "127.0.0.1", "--port", "0"],
        { cwd: REPO_ROOT, env, stdio: ["ignore", "pipe", "pipe"] }
      );
      this.proc = child;
      let stdoutBuf = "";
      let stderrBuf = "";
      let settled = false;

      const timer = setTimeout(() => {
        if (!settled) {
          settled = true;
          this.stopChild();
          this.lastError = `Timed out waiting for kine preview server. ${stderrBuf.trim()}`.trim();
          reject(new Error(this.lastError));
        }
      }, 15000);

      child.stdout.on("data", (chunk) => {
        stdoutBuf += chunk.toString("utf-8");
        const lines = stdoutBuf.split(/\r?\n/);
        stdoutBuf = lines.pop() || "";
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed.startsWith("{")) continue;
          try {
            const msg = JSON.parse(trimmed);
            if (msg.status === "running" && msg.url && !settled) {
              settled = true;
              clearTimeout(timer);
              this.url = msg.url;
              resolve(this.url);
            }
          } catch {
            // ignore non-json stdout
          }
        }
      });

      child.stderr.on("data", (chunk) => {
        stderrBuf = (stderrBuf + chunk.toString("utf-8")).slice(-2000);
      });

      child.on("error", (err) => {
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          this.lastError = `Failed to spawn kine preview: ${err.message}`;
          reject(new Error(this.lastError));
        }
      });

      child.on("close", (code) => {
        if (this.proc === child) {
          this.proc = null;
          this.url = null;
        }
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          const hint = /No module named 'kine'/i.test(stderrBuf)
            ? " Install kine-engine: pip install -e packages/kine-engine"
            : "";
          this.lastError = `kine preview exited (code ${code}): ${stderrBuf.trim() || "unknown error"}.${hint}`;
          reject(new Error(this.lastError));
        }
      });
    });
  }

  scheduleReload() {
    if (this.closed) return;
    if (this.restartTimer) clearTimeout(this.restartTimer);
    this.restartTimer = setTimeout(() => {
      this.restartTimer = null;
      const hadRunning = Boolean(this.proc);
      this.stopChild();
      if (hadRunning) {
        this.ensureRunning().catch(() => {});
      }
    }, 220);
  }

  stopChild() {
    if (this.proc) {
      try {
        this.proc.kill();
      } catch {
        // ignore
      }
      this.proc = null;
    }
    this.url = null;
  }

  close() {
    this.closed = true;
    if (this.restartTimer) {
      clearTimeout(this.restartTimer);
      this.restartTimer = null;
    }
    this.stopChild();
  }
}

function probeVideoFile(mp4Path) {
  const ffprobeBin = whichSimple(["ffprobe"]);
  if (!ffprobeBin || !fs.existsSync(mp4Path)) return null;
  const res = spawnSync(
    ffprobeBin,
    [
      "-v",
      "error",
      "-show_entries",
      "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration,nb_frames",
      "-of",
      "json",
      mp4Path,
    ],
    { encoding: "utf-8" }
  );
  if (res.status !== 0 || !res.stdout.trim()) return null;
  try {
    const data = JSON.parse(res.stdout);
    const streams = data.streams || [];
    const vs = streams.find((s) => s.codec_type === "video");
    const as = streams.find((s) => s.codec_type === "audio");
    if (!vs) return null;

    const rateStr = String(vs.r_frame_rate || vs.avg_frame_rate || "0/1");
    let fps = 0;
    if (rateStr.includes("/")) {
      const [n, d] = rateStr.split("/").map(Number);
      if (d > 0) fps = Number((n / d).toFixed(3));
    }
    const vDur = Number(vs.duration ?? data.format?.duration ?? 0);
    const aDur = as ? Number(as.duration ?? data.format?.duration ?? 0) : null;
    const avDeltaSec = aDur !== null ? Number(Math.abs(vDur - aDur).toFixed(4)) : 0;
    const frameDur = fps > 0 ? 1 / fps : 1 / 30;
    const avWarning =
      aDur !== null && avDeltaSec > frameDur + 0.005
        ? `Audio/video duration delta (${avDeltaSec.toFixed(3)}s) exceeds 1 frame (${frameDur.toFixed(3)}s).`
        : null;

    return {
      width: Number(vs.width) || 0,
      height: Number(vs.height) || 0,
      fps,
      videoCodec: vs.codec_name || null,
      hasAudio: Boolean(as),
      audioCodec: as ? as.codec_name || null : null,
      videoDurationSec: Number(vDur.toFixed(4)),
      audioDurationSec: aDur !== null ? Number(aDur.toFixed(4)) : null,
      avDeltaSec,
      avWarning,
    };
  } catch {
    return null;
  }
}

export function buildExportPlan(projectDir, project, opts = {}) {
  const qualityKey = QUALITY_PRESETS[opts.quality] ? opts.quality : "hd";
  const preset = QUALITY_PRESETS[qualityKey];
  const fps = [24, 30, 60].includes(Number(opts.fps)) ? Number(opts.fps) : Number(project.fps) || 30;
  const postProcess = opts.postProcess === "finished-35mm" ? "finished-35mm" : "clean-frame";
  const outroAudio = opts.outroAudio === "muffled-680hz" ? "muffled-680hz" : "standard";
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const filename = `export_${qualityKey}_${fps}fps_${stamp}.mp4`;
  const outPath = path.join(projectDir, "out", filename);
  const engine = String(project.engine || "kine").toLowerCase();

  if (engine === "html") {
    const entryRel = project.entry || project.renderSource || "stage.html";
    const entryAbs = safeResolveInside(projectDir, entryRel);
    if (!entryAbs || !fs.existsSync(entryAbs)) {
      return {
        ok: false,
        engine: "html",
        quality: qualityKey,
        fps,
        postProcess,
        outroAudio,
        filename,
        outPath,
        error: `No renderable HTML stage found (expected '${entryRel}').`,
      };
    }

    const pyBin = findPythonBin();
    if (!pyBin) {
      return {
        ok: false,
        engine: "html",
        quality: qualityKey,
        fps,
        postProcess,
        outroAudio,
        filename,
        outPath,
        error: "Python 3 not found on PATH for HTML 1:1 Chrome CDP export.",
      };
    }

    const width = Number(project.width) || 720;
    const height = Number(project.height) || 1280;
    const durationSec = Math.max(0.2, Number(project.durationSec) || 4);
    const audioSlot = (project.slots || []).find(
      (s) => s.type === "audio" && s.value && !String(s.value).startsWith("synthetic:")
    );
    const audioAbs = audioSlot ? safeResolveInside(projectDir, audioSlot.value) : null;
    const sourceArgs = opts.serverBaseUrl
      ? ["--url", `${opts.serverBaseUrl}/${toPosixRelative(projectDir, entryAbs)}`]
      : ["--html", entryAbs];

    const cmdArgs = [
      "-m",
      "motion_studio.html_capture",
      ...sourceArgs,
      "-o",
      outPath,
      "--width",
      String(Math.round(width)),
      "--height",
      String(Math.round(height)),
      "--fps",
      String(fps),
      "--dur",
      String(durationSec),
      "--scale",
      String(preset.scale),
      "--crf",
      String(preset.crf),
      "--post-process",
      postProcess,
      "--outro-audio",
      outroAudio,
    ];
    if (audioAbs && fs.existsSync(audioAbs)) {
      cmdArgs.push("--audio", audioAbs);
    }

    return {
      ok: true,
      engine: "html",
      quality: qualityKey,
      scale: preset.scale,
      crf: preset.crf,
      fps,
      postProcess,
      outroAudio,
      reencodeMaster: false,
      needsPostPass: false,
      filename,
      outPath,
      shell: false,
      command: [pyBin, ...cmdArgs],
    };
  }

  if (engine === "remotion") {
    if (!fs.existsSync(path.join(projectDir, "package.json"))) {
      return {
        ok: false,
        engine,
        quality: qualityKey,
        fps,
        postProcess,
        outroAudio,
        filename,
        outPath,
        error: "Remotion export requires package.json in project directory.",
      };
    }
    const compId = project.compositionId || "Main";
    const npxBin = process.platform === "win32" ? "npx.cmd" : "npx";
    const needsPostPass = postProcess === "finished-35mm" || outroAudio === "muffled-680hz";
    const rawOutPath = needsPostPass ? path.join(projectDir, "out", `.raw_${filename}`) : outPath;
    const args = [
      "remotion",
      "render",
      compId,
      rawOutPath,
      "--props=project.json",
      `--fps=${fps}`,
      `--crf=${preset.crf}`,
    ];
    if (preset.scale !== 1.0) args.push(`--scale=${preset.scale}`);
    return {
      ok: true,
      engine: "remotion",
      quality: qualityKey,
      scale: preset.scale,
      crf: preset.crf,
      fps,
      postProcess,
      outroAudio,
      reencodeMaster: false,
      needsPostPass,
      rawOutPath,
      filename,
      outPath,
      shell: process.platform === "win32",
      command: [npxBin, ...args],
    };
  }

  // KINE engine (single source of truth: scene.kine.tmpl or scene.kine)
  const tmplRel = project.templateSource || "scene.kine.tmpl";
  const fallbackRel = project.renderSource || "scene.kine";
  const tmplAbs = safeResolveInside(projectDir, tmplRel);
  const fallbackAbs = safeResolveInside(projectDir, fallbackRel);
  const hasSource = Boolean((tmplAbs && fs.existsSync(tmplAbs)) || (fallbackAbs && fs.existsSync(fallbackAbs)));

  if (!hasSource) {
    return {
      ok: false,
      engine: "kine",
      quality: qualityKey,
      fps,
      postProcess,
      outroAudio,
      filename,
      outPath,
      error: `No renderable KINE source found (expected '${tmplRel}' or '${fallbackRel}').`,
    };
  }

  const pyBin = findPythonBin();
  if (!pyBin) {
    return {
      ok: false,
      engine: "kine",
      quality: qualityKey,
      fps,
      postProcess,
      outroAudio,
      filename,
      outPath,
      error: "Python 3 not found on PATH for KINE rendering.",
    };
  }

  const needsPostPass =
    postProcess === "finished-35mm" || Boolean(preset.reencodeMaster) || outroAudio === "muffled-680hz";
  const rawOutPath = needsPostPass ? path.join(projectDir, "out", `.raw_${filename}`) : outPath;
  const tempSceneRel = `.export_${stamp}.kine`;
  const tempSceneAbs = path.join(projectDir, tempSceneRel);

  // Note: KINE reads FPS directly from `!canvas WxH@FPS` (no `--fps` CLI flag).
  return {
    ok: true,
    engine: "kine",
    quality: qualityKey,
    scale: preset.scale,
    crf: preset.crf,
    fps,
    postProcess,
    outroAudio,
    reencodeMaster: Boolean(preset.reencodeMaster),
    needsPostPass,
    tempSceneRel,
    tempSceneAbs,
    rawOutPath,
    filename,
    outPath,
    shell: false,
    command: [
      pyBin,
      "-m",
      "kine",
      "render",
      tempSceneAbs,
      "-o",
      rawOutPath,
      "--scale",
      String(preset.scale),
      "--workers",
      "0",
    ],
  };
}

function runChildAsync(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { ...opts, stdio: ["ignore", "pipe", "pipe"] });
    let stderrBuf = "";
    let stdoutBuf = "";
    child.stdout.on("data", (d) => {
      stdoutBuf = (stdoutBuf + d.toString("utf-8")).slice(-2000);
    });
    child.stderr.on("data", (d) => {
      stderrBuf = (stderrBuf + d.toString("utf-8")).slice(-3000);
    });
    child.on("error", (err) => resolve({ code: -1, stdout: stdoutBuf, stderr: err.message }));
    child.on("close", (code) => resolve({ code: code ?? 1, stdout: stdoutBuf, stderr: stderrBuf }));
  });
}

async function runPostPassFfmpeg(rawPath, outPath, plan) {
  const rawProbe = probeVideoFile(rawPath);
  const hasAudio = Boolean(rawProbe?.hasAudio);
  const needsVideoReencode = plan.postProcess === "finished-35mm" || Boolean(plan.reencodeMaster);
  const needsAudioFilter =
    hasAudio && (plan.outroAudio === "muffled-680hz" || plan.postProcess === "finished-35mm");

  if (!needsVideoReencode && !needsAudioFilter) {
    fs.copyFileSync(rawPath, outPath);
    return;
  }

  const ffmpegBin = whichSimple(["ffmpeg"]);
  if (!ffmpegBin) {
    throw new Error("ffmpeg not found on PATH; cannot run master CRF / 35mm / muffled-680hz post-process.");
  }
  const args = ["-y", "-v", "error", "-i", rawPath];

  if (plan.postProcess === "finished-35mm") {
    args.push("-vf", "eq=contrast=1.05:saturation=0.92:brightness=-0.01,noise=alls=6:allf=t+u,vignette=PI/4.8");
  }

  if (needsVideoReencode) {
    args.push(
      "-c:v",
      "libx264",
      "-crf",
      String(plan.crf || 17),
      "-pix_fmt",
      "yuv420p",
      "-video_track_timescale",
      "90000"
    );
  } else {
    args.push("-c:v", "copy");
  }

  if (hasAudio) {
    const dur = Math.max(0.2, rawProbe.videoDurationSec || 2);
    const fadeDur = Math.min(1.2, dur * 0.35);
    const fadeStart = Math.max(0, dur - fadeDur);
    if (plan.outroAudio === "muffled-680hz") {
      const mufDur = Math.min(1.5, dur * 0.45);
      const mufStart = Math.max(0, dur - mufDur);
      args.push(
        "-af",
        `lowpass=f=680:enable='gte(t,${mufStart.toFixed(4)})',afade=t=out:st=${fadeStart.toFixed(4)}:d=${fadeDur.toFixed(4)}`,
        "-c:a",
        "aac",
        "-b:a",
        "192k"
      );
    } else if (plan.postProcess === "finished-35mm") {
      args.push(
        "-af",
        `afade=t=out:st=${fadeStart.toFixed(4)}:d=${fadeDur.toFixed(4)}`,
        "-c:a",
        "aac",
        "-b:a",
        "192k"
      );
    } else {
      args.push("-c:a", "copy");
    }
  }
  args.push("-movflags", "+faststart", outPath);

  const res = await runChildAsync(ffmpegBin, args);
  if (res.code !== 0 || !fs.existsSync(outPath)) {
    throw new Error(`FFmpeg post-pass failed (code ${res.code}): ${res.stderr.trim()}`);
  }
}

function convertAudioToWavIfNeeded(absPath, rootDir) {
  const ext = path.extname(absPath).toLowerCase();
  if (ext === ".wav") return absPath;
  const ffmpegBin = whichSimple(["ffmpeg"]);
  if (!ffmpegBin) {
    throw new Error(`KINE audio.src requires WAV or ffmpeg on PATH to convert '${ext}'.`);
  }
  const wavPath = absPath.slice(0, -ext.length) + ".wav";
  const res = spawnSync(
    ffmpegBin,
    ["-y", "-v", "error", "-i", absPath, "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", wavPath],
    { cwd: rootDir, encoding: "utf-8" }
  );
  if (res.status !== 0 || !fs.existsSync(wavPath)) {
    throw new Error(`Failed to convert '${ext}' audio to WAV: ${(res.stderr || "").trim()}`);
  }
  try {
    fs.unlinkSync(absPath);
  } catch {
    // ignore cleanup error
  }
  return wavPath;
}

function isSameOriginAllowed(req) {
  const origin = req.headers.origin;
  if (!origin) return true; // curl / Node fetch / non-browser client
  try {
    const o = new URL(origin);
    const reqHost = String(req.headers.host || "").toLowerCase();
    if (o.host.toLowerCase() === reqHost) return true;
    const isLocalOrigin = o.hostname === "127.0.0.1" || o.hostname === "localhost";
    const reqPort = reqHost.includes(":") ? reqHost.split(":")[1] : "";
    return isLocalOrigin && (!reqPort || o.port === reqPort);
  } catch {
    return false;
  }
}

function readJsonBody(req, maxBytes = 2 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    req.on("data", (c) => {
      total += c.length;
      if (total > maxBytes) {
        const err = new Error("Payload too large");
        err.statusCode = 413;
        reject(err);
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => {
      try {
        resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf-8")) : {});
      } catch (err) {
        err.statusCode = 400;
        reject(err);
      }
    });
    req.on("error", reject);
  });
}

function streamUploadToFile(req, destPath, maxBytes = MAX_UPLOAD_BYTES) {
  return new Promise((resolve, reject) => {
    const tmpPath = `${destPath}.part_${Date.now()}_${Math.random().toString(16).slice(2, 8)}`;
    const ws = fs.createWriteStream(tmpPath);
    let total = 0;
    let aborted = false;

    const fail = (err) => {
      if (aborted) return;
      aborted = true;
      ws.destroy();
      try {
        if (fs.existsSync(tmpPath)) fs.unlinkSync(tmpPath);
      } catch {
        // ignore
      }
      reject(err);
    };

    req.on("data", (chunk) => {
      total += chunk.length;
      if (total > maxBytes) {
        const err = new Error(`Upload exceeds ${Math.round(maxBytes / (1024 * 1024))} MB limit`);
        err.statusCode = 413;
        req.destroy();
        fail(err);
        return;
      }
      if (!ws.write(chunk)) {
        req.pause();
        ws.once("drain", () => req.resume());
      }
    });

    req.on("end", () => {
      if (aborted) return;
      ws.end(() => {
        try {
          fs.renameSync(tmpPath, destPath);
          resolve(total);
        } catch (err) {
          fail(err);
        }
      });
    });

    req.on("error", fail);
    ws.on("error", fail);
  });
}

function serveStaticWithRange(req, res, targetPath) {
  const stat = fs.statSync(targetPath);
  const total = stat.size;
  const ext = path.extname(targetPath).toLowerCase();
  const mime = MIME_TYPES[ext] || "application/octet-stream";
  const rangeHdr = req.headers.range;

  if (rangeHdr) {
    const match = /^bytes=(\d*)-(\d*)$/.exec(String(rangeHdr).trim());
    if (!match) {
      res.writeHead(416, { "Content-Range": `bytes */${total}` });
      res.end();
      return;
    }
    let start = match[1] === "" ? total - Number(match[2]) : Number(match[1]);
    let end = match[2] === "" ? total - 1 : Number(match[2]);
    if (Number.isNaN(start) || Number.isNaN(end) || start < 0 || end >= total || start > end) {
      res.writeHead(416, { "Content-Range": `bytes */${total}` });
      res.end();
      return;
    }
    const chunkLen = end - start + 1;
    res.writeHead(206, {
      "Content-Type": mime,
      "Content-Range": `bytes ${start}-${end}/${total}`,
      "Accept-Ranges": "bytes",
      "Content-Length": chunkLen,
      "Cache-Control": "no-store",
    });
    fs.createReadStream(targetPath, { start, end }).pipe(res);
    return;
  }

  res.writeHead(200, {
    "Content-Type": mime,
    "Content-Length": total,
    "Accept-Ranges": "bytes",
    "Cache-Control": "no-store",
  });
  fs.createReadStream(targetPath).pipe(res);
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
  .app { display: grid; grid-template-rows: 56px 1fr; height: 100dvh; overflow: hidden; }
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
  .btn-primary { background: var(--accent); color: #06131f; border-color: transparent; }
  .btn-primary:hover { background: var(--accent-hover); }
  .btn-sm { padding: 5px 9px; font-size: 11px; }

  .workspace { display: grid; grid-template-columns: 1fr 340px; min-height: 0; overflow: hidden; }
  .stage-col {
    display: grid; grid-template-rows: 1fr auto; min-height: 0;
    background: radial-gradient(circle at 50% 45%, #111827 0%, #080b12 72%);
  }
  .stage-wrap {
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    padding: 18px; min-height: 0; overflow: hidden; gap: 12px;
  }
  .stage-frame {
    position: relative; background: #000;
    border-radius: 14px; overflow: hidden;
    box-shadow: 0 24px 70px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255,255,255,0.08);
    max-width: 100%; max-height: 100%;
    aspect-ratio: 9 / 16; height: 100%;
  }
  .stage-frame.wide { width: 100%; height: auto; max-height: 100%; }
  .stage-frame img {
    width: 100%; height: 100%; object-fit: contain; display: block; background: #000;
  }
  .stage-notice {
    max-width: 480px; background: var(--panel); border: 1px solid var(--border);
    border-radius: 14px; padding: 18px; font-size: 13px; line-height: 1.5; color: var(--muted);
    display: none;
  }
  .stage-notice.show { display: block; }
  .stage-notice strong { color: var(--text); display: block; margin-bottom: 6px; }
  .stage-notice code {
    display: block; margin-top: 8px; padding: 8px 10px; border-radius: 8px;
    background: var(--bg); color: var(--accent); font-family: ui-monospace, Menlo, monospace; font-size: 12px;
  }

  .transport {
    background: var(--panel); border-top: 1px solid var(--border);
    padding: 10px 16px 12px; display: flex; flex-direction: column; gap: 8px;
  }
  .scrubber-row { display: flex; align-items: center; gap: 10px; }
  .timecode {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px; color: var(--muted); min-width: 96px; font-variant-numeric: tabular-nums;
  }
  input[type="range"] { flex: 1; accent-color: var(--accent); cursor: pointer; height: 6px; }
  .controls-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .ctrl-group { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .scene-pills { display: flex; align-items: center; gap: 6px; overflow-x: auto; max-width: 100%; }
  .pill {
    font-size: 11px; padding: 4px 10px; border-radius: 999px;
    background: var(--panel-2); border: 1px solid var(--border);
    color: var(--muted); cursor: pointer; white-space: nowrap;
  }
  .pill:hover, .pill.active { color: var(--text); border-color: var(--accent); }
  .frame-meta {
    font-size: 11px; color: var(--muted); font-family: ui-monospace, Menlo, monospace;
  }

  aside.sidebar {
    background: var(--panel); border-left: 1px solid var(--border);
    display: flex; flex-direction: column; min-height: 0; overflow: hidden;
  }
  .sidebar-head {
    padding: 12px 14px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
  }
  .sidebar-head h2 { font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }
  .slot-filter-bar {
    display: flex; align-items: center; gap: 6px; padding: 8px 12px;
    border-bottom: 1px solid var(--border); overflow-x: auto; flex: none;
    scrollbar-width: none;
  }
  .slot-filter-bar::-webkit-scrollbar { display: none; }
  .filter-pill {
    font-size: 11px; font-weight: 600; padding: 4px 9px; border-radius: 999px;
    background: var(--panel-2); border: 1px solid var(--border); color: var(--muted);
    cursor: pointer; white-space: nowrap; transition: background 0.15s, color 0.15s, border-color 0.15s;
  }
  .filter-pill:hover { color: var(--text); border-color: rgba(148,163,184,0.32); }
  .filter-pill.active {
    background: rgba(56,189,248,0.16); color: var(--accent); border-color: rgba(56,189,248,0.45);
  }
  .slot-list {
    flex: 1; overflow-y: auto; padding: 10px 12px 14px; display: flex; flex-direction: column; gap: 10px;
    scrollbar-width: thin; scrollbar-color: rgba(148,163,184,0.28) transparent;
  }
  .slot-list::-webkit-scrollbar { width: 6px; }
  .slot-list::-webkit-scrollbar-track { background: transparent; }
  .slot-list::-webkit-scrollbar-thumb { background: rgba(148,163,184,0.26); border-radius: 999px; }
  .slot-list::-webkit-scrollbar-thumb:hover { background: rgba(148,163,184,0.42); }
  .slot-group {
    border: 1px solid var(--border); border-radius: var(--radius);
    background: rgba(21, 28, 44, 0.42); overflow: hidden;
  }
  .slot-group summary {
    list-style: none; cursor: pointer; user-select: none;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 10px 12px; background: rgba(15, 20, 32, 0.72);
    border-bottom: 1px solid transparent; transition: background 0.15s;
  }
  .slot-group summary:hover { background: rgba(29, 38, 59, 0.72); }
  .slot-group[open] summary { border-bottom-color: var(--border); }
  .slot-group summary::-webkit-details-marker { display: none; }
  .slot-group-title {
    display: inline-flex; align-items: center; gap: 8px;
    font-size: 11.5px; font-weight: 700; letter-spacing: 0.04em; color: var(--text);
  }
  .slot-folder-icon {
    width: 15px; height: 15px; color: var(--accent); flex: none; opacity: 0.9;
  }
  .slot-group-right { display: inline-flex; align-items: center; gap: 6px; }
  .slot-group-chevron {
    width: 12px; height: 12px; color: var(--muted); transition: transform 0.15s ease; flex: none;
  }
  .slot-group[open] .slot-group-chevron { transform: rotate(90deg); }
  .slot-group-count {
    font-size: 10px; font-weight: 700; color: var(--muted);
    background: var(--bg); border: 1px solid var(--border);
    padding: 1px 7px; border-radius: 999px; font-family: ui-monospace, Menlo, monospace;
  }
  .slot-group-body { padding: 9px; display: flex; flex-direction: column; gap: 9px; }
  .slot-card {
    background: var(--panel-2); border: 1px solid var(--border);
    border-radius: 10px; padding: 9px 10px; display: flex; flex-direction: column; gap: 7px;
  }
  .slot-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .slot-label { font-size: 12px; font-weight: 600; }
  .slot-type {
    font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--accent); background: rgba(56,189,248,0.12); padding: 2px 7px; border-radius: 999px;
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
  .slot-err { font-size: 11px; color: var(--err); }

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
    color: var(--muted); display: none; word-break: break-word; line-height: 1.45;
  }
  .export-status.show { display: block; }
  .export-status a { color: var(--accent); font-weight: 600; text-decoration: none; }
  .warn-text { color: var(--warn); margin-top: 6px; display: block; }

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
        <span class="chip" id="chip-engine">kine</span>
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
          <img id="stage-img" alt="KINE WYSIWYG Frame" />
          <div id="stage-iframe-wrap" style="display:none;position:relative;width:100%;height:100%;overflow:hidden;background:#000">
            <iframe id="stage-iframe" title="HTML Stage" style="position:absolute;top:0;left:0;border:0;transform-origin:0 0;background:#000"></iframe>
          </div>
        </div>
        <div class="stage-notice" id="stage-notice"></div>
      </div>

      <div class="transport">
        <div class="scrubber-row">
          <span class="timecode" id="timecode">0.00s / 4.00s</span>
          <input type="range" id="scrubber" min="0" max="4" step="0.033" value="0" />
          <span class="timecode" id="framecode" style="text-align:right;min-width:64px">f 0</span>
        </div>
        <div class="controls-row">
          <div class="ctrl-group">
            <button class="btn btn-sm" id="btn-play">Step Play</button>
            <button class="btn btn-sm" id="btn-prev-f">-1f</button>
            <button class="btn btn-sm" id="btn-next-f">+1f</button>
            <button class="btn btn-sm" id="btn-scale">Scale: 0.33x</button>
            <button class="btn btn-sm" id="btn-rate" style="display:none">1x</button>
            <span class="frame-meta" id="frame-meta">Ready</span>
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
      <div class="slot-filter-bar" id="slot-filter-bar"></div>
      <div class="slot-list" id="slot-list"></div>
    </aside>
  </div>

  <nav class="mobile-tabs">
    <button class="mobile-tab active" data-tab="stage">Preview</button>
    <button class="mobile-tab" data-tab="slots">Slots</button>
    <button class="mobile-tab" data-tab="export">Export MP4</button>
  </nav>
</div>

<audio id="bgm-audio" preload="auto"></audio>

<div class="modal-backdrop" id="export-modal">
  <div class="modal">
    <div class="modal-head">
      <h3>Export MP4</h3>
      <button class="btn btn-sm" id="btn-close-export">Close</button>
    </div>
    <div class="field">
      <label for="exp-quality">Quality</label>
      <select id="exp-quality">
        <option value="draft">Draft (0.5x Scale · Fast)</option>
        <option value="hd" selected>HD (1.0x Native · Standard)</option>
        <option value="master">Master (1.0x · CRF 16)</option>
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
        <option value="finished-35mm">35mm Indie Finish (Grain + Vignette + Audio Fade)</option>
      </select>
    </div>
    <div class="field">
      <label for="exp-outro-audio">Audio Outro</label>
      <select id="exp-outro-audio">
        <option value="standard" selected>Standard</option>
        <option value="muffled-680hz">Muffled 680Hz Dream Fade (Final 1.5s)</option>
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
  let currentSec = 0;
  let playing = false;
  let playTimer = null;
  let rafId = null;
  let lastRafTs = null;
  let playbackRate = 1;
  let previewScale = 0.333;
  let frameSeq = 0;
  let lastBlobUrl = null;
  let pollTimer = null;

  const stageFrame = document.getElementById("stage-frame");
  const stageImg = document.getElementById("stage-img");
  const stageIframeWrap = document.getElementById("stage-iframe-wrap");
  const stageIframe = document.getElementById("stage-iframe");
  const stageNotice = document.getElementById("stage-notice");
  const scrubber = document.getElementById("scrubber");
  const timecode = document.getElementById("timecode");
  const framecode = document.getElementById("framecode");
  const frameMeta = document.getElementById("frame-meta");
  const btnPlay = document.getElementById("btn-play");
  const btnScale = document.getElementById("btn-scale");
  const btnRate = document.getElementById("btn-rate");
  const scenePills = document.getElementById("scene-pills");
  const slotFilterBar = document.getElementById("slot-filter-bar");
  const slotList = document.getElementById("slot-list");
  let activeSlotCategory = "all";
  const workspace = document.getElementById("workspace");
  const exportModal = document.getElementById("export-modal");
  const exportStatus = document.getElementById("export-status");
  const bgmAudio = document.getElementById("bgm-audio");

  function engineName() {
    return String(project?.engine || "kine").toLowerCase();
  }

  function fitHtmlIframe() {
    if (engineName() !== "html") return;
    const natW = Number(project?.width) || 720;
    const natH = Number(project?.height) || 1280;
    const rect = stageFrame.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const s = Math.min(rect.width / natW, rect.height / natH);
    stageIframe.style.width = natW + "px";
    stageIframe.style.height = natH + "px";
    stageIframe.style.transform = "scale(" + s.toFixed(6) + ")";
    stageIframe.style.left = Math.round((rect.width - natW * s) / 2) + "px";
    stageIframe.style.top = Math.round((rect.height - natH * s) / 2) + "px";
  }

  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(() => fitHtmlIframe()).observe(stageFrame);
  }
  window.addEventListener("resize", fitHtmlIframe);

  function setHtmlTime(sec) {
    updateTimeUI(sec);
    try {
      const win = stageIframe.contentWindow;
      if (win && typeof win.setT === "function") {
        win.setT(currentSec);
      } else if (win) {
        win.postMessage({ type: "seek", timeSec: currentSec }, "*");
      }
    } catch {
      // ignore before iframe loads
    }
  }

  function notifyHtmlSlots() {
    if (engineName() !== "html" || !project) return;
    try {
      stageIframe.contentWindow?.postMessage({ type: "slots-updated", project }, "*");
    } catch {
      // ignore
    }
  }

  function seekTo(sec) {
    if (engineName() === "html") {
      setHtmlTime(sec);
    } else {
      fetchFrame(sec);
    }
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function showNotice(title, body, cmd) {
    stageFrame.style.display = "none";
    stageNotice.classList.add("show");
    stageNotice.innerHTML =
      "<strong>" + escapeHtml(title) + "</strong>" +
      escapeHtml(body) +
      (cmd ? "<code>" + escapeHtml(cmd) + "</code>" : "");
  }

  function hideNotice() {
    stageNotice.classList.remove("show");
    stageFrame.style.display = "block";
  }

  function applyAspect(aspect) {
    const [w, h] = String(aspect || "9:16").split(":").map(Number);
    if (w > 0 && h > 0) {
      stageFrame.style.aspectRatio = w + " / " + h;
      stageFrame.classList.toggle("wide", w >= h);
    }
  }

  function syncAudioSlot() {
    const s = (project?.slots || []).find((x) => x.type === "audio");
    const val = s && s.value ? s.value : "";
    if (val && !val.startsWith("synthetic:")) {
      bgmAudio.src = "/" + val.replace(/^\\/+/, "") + "?v=" + Date.now();
    } else {
      bgmAudio.removeAttribute("src");
    }
  }

  function updateTimeUI(sec) {
    const dur = Math.max(0.2, Number(project?.durationSec) || 4);
    const fps = Number(project?.fps) || 30;
    currentSec = Math.max(0, Math.min(dur, sec));
    scrubber.value = String(currentSec);
    timecode.textContent = currentSec.toFixed(2) + "s / " + dur.toFixed(2) + "s";
    framecode.textContent = "f " + Math.round(currentSec * fps);
  }

  async function fetchFrame(sec) {
    updateTimeUI(sec);
    if (!project || String(project.engine || "kine").toLowerCase() !== "kine") return;
    const seq = ++frameSeq;
    frameMeta.textContent = "Rendering...";
    try {
      const res = await fetch(
        "/kine/frame?t=" + currentSec.toFixed(4) + "&scale=" + previewScale + "&quality=80"
      );
      if (seq !== frameSeq) return;
      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: "HTTP " + res.status }));
        showNotice("KINE Preview Unavailable", err.error || "Unable to render frame.", "pip install -e packages/kine-engine");
        frameMeta.textContent = "Error";
        return;
      }
      hideNotice();
      const cache = res.headers.get("X-Cache") || "MISS";
      const ms = res.headers.get("X-Render-Ms") || "?";
      const blob = await res.blob();
      if (seq !== frameSeq) return;
      if (lastBlobUrl) URL.revokeObjectURL(lastBlobUrl);
      lastBlobUrl = URL.createObjectURL(blob);
      stageImg.src = lastBlobUrl;
      frameMeta.textContent = cache + " · " + ms + "ms";
    } catch (e) {
      frameMeta.textContent = "Offline";
    }
  }

  function stopPlay() {
    playing = false;
    btnPlay.textContent = engineName() === "html" ? "Play" : "Step Play";
    if (playTimer) { clearTimeout(playTimer); playTimer = null; }
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    lastRafTs = null;
    bgmAudio.pause();
  }

  function htmlRafLoop(ts) {
    if (!playing || engineName() !== "html") return;
    const dur = Math.max(0.2, Number(project?.durationSec) || 4);
    if (lastRafTs !== null) {
      const dt = ((ts - lastRafTs) / 1000) * playbackRate;
      let nextT = currentSec + dt;
      if (nextT >= dur) {
        nextT = nextT % dur;
        if (bgmAudio.src && Number.isFinite(bgmAudio.duration)) {
          bgmAudio.currentTime = Math.min(nextT, bgmAudio.duration);
        }
      }
      setHtmlTime(nextT);
    }
    lastRafTs = ts;
    rafId = requestAnimationFrame(htmlRafLoop);
  }

  async function stepLoop() {
    if (!playing) return;
    const dur = Math.max(0.2, Number(project?.durationSec) || 4);
    const fps = Number(project?.fps) || 30;
    const step = 1 / Math.min(fps, 10); // Honest scrub playback step
    const nextT = currentSec + step >= dur ? 0 : currentSec + step;
    if (nextT === 0 && bgmAudio.src) {
      bgmAudio.currentTime = 0;
    }
    await fetchFrame(nextT);
    if (playing) {
      playTimer = setTimeout(stepLoop, 100);
    }
  }

  function renderScenes() {
    scenePills.innerHTML = "";
    (project?.scenes || []).forEach((sc) => {
      const b = document.createElement("button");
      b.className = "pill";
      b.textContent = sc.label || sc.id;
      b.onclick = () => { stopPlay(); seekTo(Number(sc.startSec) || 0); };
      scenePills.appendChild(b);
    });
  }

  const SLOT_GROUP_META = {
    clips: { label: "Clips / Video", order: 1 },
    assets: { label: "Assets / Images", order: 2 },
    audio: { label: "Audio", order: 3 },
    text: { label: "Text & Lyrics", order: 4 },
    colors: { label: "Colors & Theme", order: 5 },
  };

  function resolveSlotGroup(slot) {
    if (slot.group && typeof slot.group === "string" && slot.group.trim()) {
      const k = slot.group.trim().toLowerCase();
      return SLOT_GROUP_META[k] ? { key: k, label: SLOT_GROUP_META[k].label, order: SLOT_GROUP_META[k].order } : { key: k, label: slot.group.trim(), order: 6 };
    }
    const t = String(slot.type || "text").toLowerCase();
    if (t === "video") return { key: "clips", ...SLOT_GROUP_META.clips };
    if (t === "image") return { key: "assets", ...SLOT_GROUP_META.assets };
    if (t === "audio") return { key: "audio", ...SLOT_GROUP_META.audio };
    if (t === "color") return { key: "colors", ...SLOT_GROUP_META.colors };
    return { key: "text", ...SLOT_GROUP_META.text };
  }

  function buildSlotCard(slot) {
    const card = document.createElement("div");
    card.className = "slot-card";

    const top = document.createElement("div");
    top.className = "slot-top";
    top.innerHTML =
      '<span class="slot-label">' + escapeHtml(slot.label || slot.id) + "</span>" +
      '<span class="slot-type">' + escapeHtml(slot.type || "text") + "</span>";
    card.appendChild(top);

    const errEl = document.createElement("div");
    errEl.className = "slot-err";

    if (slot.type === "text" || slot.type === "color") {
      const inp = document.createElement("input");
      inp.className = "slot-input";
      inp.type = slot.type === "color" ? "color" : "text";
      inp.value = slot.value || "";
      if (slot.type === "color") inp.style.height = "36px";
      inp.onchange = async () => {
        errEl.textContent = "";
        const err = await updateSlotValue(slot.id, inp.value);
        if (err) errEl.textContent = err;
      };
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
      pathEl.textContent = slot.value || "(empty)";
      row.appendChild(pathEl);

      const fileInp = document.createElement("input");
      fileInp.type = "file";
      fileInp.style.display = "none";
      fileInp.accept =
        slot.type === "image"
          ? ".png,.jpg,.jpeg,.webp,.gif"
          : slot.type === "video"
            ? ".mp4,.webm,.mov"
            : ".wav,.mp3,.m4a,.ogg,.aac";
      fileInp.onchange = async () => {
        const f = fileInp.files?.[0];
        if (!f) return;
        errEl.textContent = "";
        const res = await fetch("/api/slots/" + encodeURIComponent(slot.id) + "/upload", {
          method: "POST",
          headers: { "Content-Type": f.type || "application/octet-stream", "X-Filename": f.name },
          body: f,
        });
        const data = await res.json();
        if (!res.ok) {
          errEl.textContent = data.error || "Upload failed";
          return;
        }
        if (data.project) {
          project = data.project;
          syncAudioSlot();
          renderSlots();
          if (engineName() === "html") {
            notifyHtmlSlots();
            setHtmlTime(currentSec);
          } else {
            setTimeout(() => fetchFrame(currentSec), 320);
          }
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
    card.appendChild(errEl);
    return card;
  }

  function renderSlots() {
    slotList.innerHTML = "";
    slotFilterBar.innerHTML = "";
    const slots = project?.slots || [];
    const groupsMap = new Map();
    for (const slot of slots) {
      const g = resolveSlotGroup(slot);
      if (!groupsMap.has(g.key)) {
        groupsMap.set(g.key, { ...g, items: [] });
      }
      groupsMap.get(g.key).items.push(slot);
    }
    const groups = [...groupsMap.values()].sort((a, b) => a.order - b.order || a.label.localeCompare(b.label));
    if (activeSlotCategory !== "all" && !groupsMap.has(activeSlotCategory)) {
      activeSlotCategory = "all";
    }

    // Category filter pills (All + each non-empty group)
    const addFilter = (key, label, count) => {
      const btn = document.createElement("button");
      btn.className = "filter-pill" + (activeSlotCategory === key ? " active" : "");
      btn.textContent = label + " (" + count + ")";
      btn.onclick = () => {
        activeSlotCategory = key;
        renderSlots();
      };
      slotFilterBar.appendChild(btn);
    };
    addFilter("all", "All", slots.length);
    for (const g of groups) {
      const shortName = g.label.split("/")[0].trim();
      addFilter(g.key, shortName, g.items.length);
    }

    const visibleGroups = activeSlotCategory === "all" ? groups : groups.filter((g) => g.key === activeSlotCategory);
    for (const g of visibleGroups) {
      if (activeSlotCategory !== "all") {
        // Specific tab active: render cards directly without extra folder wrapper
        for (const slot of g.items) {
          slotList.appendChild(buildSlotCard(slot));
        }
        continue;
      }
      // "All" view: compact collapsed folder cards by default (click folder to expand)
      const det = document.createElement("details");
      det.className = "slot-group";
      det.open = false;

      const sum = document.createElement("summary");
      sum.innerHTML =
        '<span class="slot-group-title">' +
        '<svg class="slot-folder-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>' +
        escapeHtml(g.label) +
        "</span>" +
        '<span class="slot-group-right">' +
        '<span class="slot-group-count">' + g.items.length + "</span>" +
        '<svg class="slot-group-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 4 10 8 6 12"/></svg>' +
        "</span>";
      det.appendChild(sum);

      const body = document.createElement("div");
      body.className = "slot-group-body";
      for (const slot of g.items) {
        body.appendChild(buildSlotCard(slot));
      }
      det.appendChild(body);
      slotList.appendChild(det);
    }
  }

  async function updateSlotValue(slotId, value) {
    const res = await fetch("/api/project", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: slotId, value } }),
    });
    const data = await res.json();
    if (!res.ok) return data.error || "Update failed";
    if (data.project) {
      project = data.project;
      if (engineName() === "html") {
        notifyHtmlSlots();
        setHtmlTime(currentSec);
      } else {
        setTimeout(() => fetchFrame(currentSec), 320);
      }
    }
    return null;
  }

  async function loadProject() {
    const res = await fetch("/api/project");
    const data = await res.json();
    project = data.project;
    document.getElementById("proj-title").textContent = project.title || "Motion Studio";
    document.getElementById("chip-engine").textContent = project.engine || "kine";
    document.getElementById("chip-aspect").textContent = project.aspect || "9:16";
    document.getElementById("chip-fps").textContent = (project.fps || 30) + " fps";
    document.getElementById("chip-mode").textContent = project.creative_mode || "editorial-story";
    document.getElementById("exp-fps").value = String(project.fps || 30);
    scrubber.max = String(project.durationSec || 4);
    scrubber.step = String((1 / (Number(project.fps) || 30)).toFixed(4));
    applyAspect(project.aspect);
    syncAudioSlot();
    renderScenes();
    renderSlots();

    const eng = engineName();
    if (eng === "remotion") {
      stageImg.style.display = "none";
      stageIframeWrap.style.display = "none";
      btnScale.style.display = "none";
      btnRate.style.display = "none";
      showNotice(
        "Remotion Project Detected",
        "Live interactive preview for Remotion uses native Remotion Studio with project.json as inputProps. You can still trigger local MP4 export via the Export MP4 button.",
        "npx remotion studio --props=project.json"
      );
      frameMeta.textContent = "Use Remotion Studio";
    } else if (eng === "html") {
      hideNotice();
      stageImg.style.display = "none";
      stageIframeWrap.style.display = "block";
      btnScale.style.display = "none";
      btnRate.style.display = "inline-flex";
      btnPlay.textContent = playing ? "Pause" : "Play";
      const entry = project.entry || project.renderSource || "stage.html";
      stageIframe.onload = () => {
        fitHtmlIframe();
        setHtmlTime(currentSec);
        frameMeta.textContent = "HTML 1:1 · 60fps";
      };
      stageIframe.src = "/" + String(entry).replace(/^\\/+/, "") + "?v=" + Date.now();
      requestAnimationFrame(fitHtmlIframe);
      frameMeta.textContent = "Loading stage...";
    } else {
      hideNotice();
      stageIframeWrap.style.display = "none";
      stageImg.style.display = "block";
      btnScale.style.display = "inline-flex";
      btnRate.style.display = "none";
      btnPlay.textContent = playing ? "Stop" : "Step Play";
      fetchFrame(currentSec);
    }
  }

  btnPlay.onclick = () => {
    if (playing) {
      stopPlay();
    } else {
      playing = true;
      btnPlay.textContent = engineName() === "html" ? "Pause" : "Stop";
      if (bgmAudio.src) {
        bgmAudio.currentTime = currentSec;
        bgmAudio.playbackRate = engineName() === "html" ? playbackRate : 1;
        bgmAudio.play().catch(() => {});
      }
      if (engineName() === "html") {
        lastRafTs = null;
        rafId = requestAnimationFrame(htmlRafLoop);
      } else {
        stepLoop();
      }
    }
  };
  document.getElementById("btn-prev-f").onclick = () => {
    stopPlay();
    const step = 1 / (Number(project?.fps) || 30);
    seekTo(Math.max(0, currentSec - step));
  };
  document.getElementById("btn-next-f").onclick = () => {
    stopPlay();
    const step = 1 / (Number(project?.fps) || 30);
    const dur = Math.max(0.2, Number(project?.durationSec) || 4);
    seekTo(Math.min(dur, currentSec + step));
  };
  btnScale.onclick = () => {
    previewScale = previewScale < 0.4 ? 0.5 : 0.333;
    btnScale.textContent = "Scale: " + (previewScale < 0.4 ? "0.33x" : "0.50x");
    fetchFrame(currentSec);
  };
  btnRate.onclick = () => {
    playbackRate = playbackRate === 1 ? 0.5 : playbackRate === 0.5 ? 0.25 : 1;
    btnRate.textContent = playbackRate + "x";
    bgmAudio.playbackRate = playbackRate;
  };
  scrubber.oninput = () => { stopPlay(); seekTo(Number(scrubber.value)); };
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
      exportStatus.textContent = "Rendering locally (" + st.quality + " @ " + st.fps + " fps, " + st.postProcess + ")...";
    } else if (st.state === "done") {
      clearInterval(pollTimer);
      const p = st.probe;
      const info = p
        ? " (" + p.width + "x" + p.height + " @ " + p.fps + "fps, " + p.videoDurationSec + "s" + (p.hasAudio ? ", audio " + p.audioCodec : ", silent") + ")"
        : "";
      const warn = p && p.avWarning ? '<span class="warn-text">Warning: ' + escapeHtml(p.avWarning) + "</span>" : "";
      exportStatus.innerHTML =
        'Export complete: <a href="' + st.downloadUrl + '" download>' + escapeHtml(st.filename) + "</a>" + escapeHtml(info) + warn;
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
      outroAudio: document.getElementById("exp-outro-audio").value,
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

  const previewMgr = new KinePreviewManager(rootDir, loadProject);

  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url || "/", "http://127.0.0.1");
      const pathname = decodeURIComponent(url.pathname);

      // Same-origin CSRF guard on mutating methods
      if ((req.method === "POST" || req.method === "PATCH") && !isSameOriginAllowed(req)) {
        sendJson(res, 403, { error: "Cross-origin mutating requests are forbidden." });
        return;
      }

      if (req.method === "GET" && pathname === "/") {
        const html = buildWorkbenchHtml();
        res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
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
          if (!slot) {
            sendJson(res, 404, { error: `Unknown slot '${body.slotUpdate.id}'` });
            return;
          }
          // Validate slot value strictly before persisting
          validateAndFormatSlot(slot, body.slotUpdate.value ?? "", rootDir);
          slot.value = String(body.slotUpdate.value ?? "");
        }
        if (typeof body.title === "string") proj.title = body.title;
        if (typeof body.creative_mode === "string") proj.creative_mode = body.creative_mode;
        if (proj.engine === "kine") {
          materializeScene(rootDir, proj);
        }
        saveProject(proj);
        previewMgr.scheduleReload();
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
        const rawName = String(req.headers["x-filename"] || `${slotId}.bin`);
        const cleanName = sanitizeFilename(rawName);
        const ext = path.extname(cleanName).toLowerCase();
        if (!allowed.has(ext)) {
          sendJson(res, 400, {
            error: `Unsupported extension '${ext}' for ${slot.type} slot. Allowed: ${[...allowed].join(", ")}`,
          });
          return;
        }
        const subDir = slot.type === "audio" ? "audio" : "assets";
        const initialRel = `${subDir}/${slotId}_${cleanName}`;
        const initialAbs = safeResolveInside(rootDir, initialRel);
        if (!initialAbs) {
          sendJson(res, 400, { error: "Invalid destination path" });
          return;
        }

        const bytes = await streamUploadToFile(req, initialAbs, MAX_UPLOAD_BYTES);
        let finalAbs = initialAbs;
        if (slot.type === "audio" && String(proj.engine || "kine").toLowerCase() === "kine") {
          finalAbs = convertAudioToWavIfNeeded(initialAbs, rootDir);
        }
        const finalRel = toPosixRelative(rootDir, finalAbs);
        slot.value = finalRel;
        if (String(proj.engine || "kine").toLowerCase() === "kine") {
          materializeScene(rootDir, proj);
        }
        saveProject(proj);
        previewMgr.scheduleReload();
        sendJson(res, 200, { ok: true, relPath: finalRel, bytes, project: proj });
        return;
      }

      // Proxy WYSIWYG KINE preview server endpoints (/kine/health, /kine/frame)
      if (req.method === "GET" && (pathname === "/kine/health" || pathname === "/kine/frame")) {
        try {
          const baseUrl = await previewMgr.ensureRunning();
          const upstreamPath = pathname.replace(/^\/kine/, "") + (url.search || "");
          const upstreamRes = await fetch(`${baseUrl}${upstreamPath}`);
          const buf = Buffer.from(await upstreamRes.arrayBuffer());
          const headers = {
            "Content-Type": upstreamRes.headers.get("content-type") || "application/octet-stream",
            "Content-Length": buf.length,
            "Cache-Control": "no-store",
          };
          const xCache = upstreamRes.headers.get("x-cache");
          const xMs = upstreamRes.headers.get("x-render-ms");
          if (xCache) headers["X-Cache"] = xCache;
          if (xMs) headers["X-Render-Ms"] = xMs;
          res.writeHead(upstreamRes.status, headers);
          res.end(buf);
        } catch (err) {
          sendJson(res, 503, { error: err?.message || "KINE preview server unavailable" });
        }
        return;
      }

      if (req.method === "GET" && pathname === "/api/export/status") {
        sendJson(res, 200, exportState);
        return;
      }

      if (req.method === "POST" && pathname === "/api/export") {
        const body = await readJsonBody(req);
        if (!body.dryRun && exportState.state === "running") {
          sendJson(res, 409, { error: "An export is already in progress.", status: exportState });
          return;
        }
        const proj = loadProject();
        const addr = server.address();
        const serverBaseUrl =
          addr && typeof addr === "object" && addr.port ? `http://127.0.0.1:${addr.port}` : null;
        const plan = buildExportPlan(rootDir, proj, { ...body, serverBaseUrl });
        if (body.dryRun) {
          sendJson(res, 200, { dry_run: true, ...plan });
          return;
        }
        if (!plan.ok) {
          exportState = { state: "error", error: plan.error };
          sendJson(res, 400, { error: plan.error, plan });
          return;
        }

        // Materialize export scene synchronously to validate slots before accepting 202
        if (plan.engine === "kine") {
          materializeScene(rootDir, proj, { fps: plan.fps }, plan.tempSceneRel);
        }

        exportState = {
          state: "running",
          engine: plan.engine,
          quality: plan.quality,
          fps: plan.fps,
          postProcess: plan.postProcess,
          outroAudio: plan.outroAudio,
          filename: plan.filename,
        };

        // Run asynchronous export pipeline
        (async () => {
          try {
            const [cmd, ...cmdArgs] = plan.command;
            const env = plan.engine === "kine" || plan.engine === "html" ? buildPythonEnv() : process.env;
            const renderRes = await runChildAsync(cmd, cmdArgs, {
              cwd: rootDir,
              env,
              shell: Boolean(plan.shell),
            });

            const expectedRaw = plan.needsPostPass ? plan.rawOutPath : plan.outPath;
            if (renderRes.code !== 0 || !fs.existsSync(expectedRaw)) {
              throw new Error(renderRes.stderr.trim() || renderRes.stdout.trim() || `Renderer exited with code ${renderRes.code}`);
            }

            if (plan.needsPostPass) {
              await runPostPassFfmpeg(plan.rawOutPath, plan.outPath, plan);
            }

            const probe = probeVideoFile(plan.outPath);
            exportState = {
              state: "done",
              engine: plan.engine,
              quality: plan.quality,
              fps: plan.fps,
              postProcess: plan.postProcess,
              outroAudio: plan.outroAudio,
              filename: plan.filename,
              outPath: plan.outPath,
              downloadUrl: `/out/${encodeURIComponent(plan.filename)}`,
              probe,
              warning: probe?.avWarning || null,
            };
          } catch (err) {
            exportState = {
              state: "error",
              engine: plan.engine,
              quality: plan.quality,
              fps: plan.fps,
              postProcess: plan.postProcess,
              outroAudio: plan.outroAudio,
              error: err?.message || String(err),
            };
          } finally {
            // Cleanup temporary export files
            for (const tmpF of [plan.tempSceneAbs, plan.needsPostPass ? plan.rawOutPath : null]) {
              if (tmpF && fs.existsSync(tmpF)) {
                try {
                  fs.unlinkSync(tmpF);
                } catch {
                  // ignore
                }
              }
            }
          }
        })();

        sendJson(res, 202, { ok: true, status: exportState });
        return;
      }

      if (req.method === "GET") {
        const target = safeResolveInside(rootDir, pathname);
        if (target && fs.existsSync(target) && fs.statSync(target).isFile()) {
          serveStaticWithRange(req, res, target);
          return;
        }
      }

      res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("Not Found");
    } catch (err) {
      const code = Number(err?.statusCode) || 500;
      sendJson(res, code, { error: err?.message || String(err) });
    }
  });

  server.on("close", () => {
    previewMgr.close();
  });

  return server;
}

export async function startStudioServer(projectDir, opts = {}) {
  const basePort = opts.port !== undefined ? Number(opts.port) : 4310;
  const host = opts.host || "127.0.0.1";
  const server = createStudioServer(projectDir, opts);

  const tryListen = (p) =>
    new Promise((resolve, reject) => {
      const onErr = (err) => {
        server.removeListener("listening", onListen);
        reject(err);
      };
      const onListen = () => {
        server.removeListener("error", onErr);
        resolve();
      };
      server.once("error", onErr);
      server.once("listening", onListen);
      server.listen(p, host);
    });

  let listenPort = basePort;
  const maxTries = basePort > 0 && !opts.strictPort ? 20 : 1;
  for (let attempt = 0; attempt < maxTries; attempt++) {
    try {
      await tryListen(listenPort);
      break;
    } catch (err) {
      if (err && err.code === "EADDRINUSE" && attempt + 1 < maxTries) {
        listenPort = basePort + attempt + 1;
        continue;
      }
      throw err;
    }
  }

  const addr = server.address();
  const actualPort = typeof addr === "object" && addr ? addr.port : listenPort;
  return { server, host, port: actualPort, url: `http://${host}:${actualPort}` };
}

// Cross-platform direct-run guard (works on Windows, macOS, Linux)
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename)) {
  const dir = process.argv[2] || process.cwd();
  const portFlagIdx = process.argv.indexOf("--port");
  const port = portFlagIdx >= 0 ? Number(process.argv[portFlagIdx + 1]) : 4310;
  startStudioServer(dir, { port }).then(({ server, url }) => {
    console.log(`Motion Studio Workbench running at ${url}`);
    console.log(`Project directory: ${path.resolve(dir)}`);
    console.log("Press Ctrl+C to stop.");
    const shutdown = () => {
      server.close(() => process.exit(0));
    };
    process.on("SIGINT", shutdown);
    process.on("SIGTERM", shutdown);
  });
}
