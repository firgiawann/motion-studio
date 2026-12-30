#!/usr/bin/env node
/**
 * motion-studio CLI — Zero-dependency npx installer & environment checker.
 *
 * Usage:
 *   npx github:firgiawann/motion-studio            # Interactive installer + dependency check
 *   npx github:firgiawann/motion-studio install --target claude --yes
 *   npx github:firgiawann/motion-studio doctor --json
 *   npx github:firgiawann/motion-studio list --json
 *   npx github:firgiawann/motion-studio gemini-web
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import { createInterface } from "node:readline/promises";
import { fileURLToPath } from "node:url";

import { scaffoldStudioProject, startStudioServer } from "./studio-server.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PKG_ROOT = path.resolve(__dirname, "..");

const ALL_SKILLS = [
  "motion-director",
  "motion-analyze",
  "motion-craft",
  "motion-kine",
  "motion-remotion",
  "motion-3d",
];

const LEGACY_SKILL_NAMES = [
  "chunked-3s",
  "kine",
  "kine-engine-v10.3-mograph",
  "motion-camera-craft",
  "motion-3d-explainer",
  "motion-art-direction",
  "motion-video-director",
  "style-whatsapp",
  "style-editorial-scrapbook",
  "rea-video",
];

const SKILL_DESCRIPTIONS = {
  "motion-director":
    "Production Director — Brief Intake, Creative Modes, Engine Matrix, Stage 0, Preview/Studio & QA (auto-calls motion-analyze)",
  "motion-analyze":
    "Video Reverse Engineering & Teardown — 6 Lenses, Measured/Seen/Inferred, motion window, Look-Frame Gate, comparative finish & optional animatic",
  "motion-craft":
    "Choreography & Aesthetics — Mode-aware AMV/PMV velocity + C1 splineAt, Living Hold, 19 Card/Grid/3D patterns, 7 transitions, 12 Style Packs & Foley SFX",
  "motion-kine":
    "KINE Engine v10.3.2 (CPU-SIMD) — fast 2D/2.5D motion graphics via .kine DSL, Alight Motion remakes & Polaroid 3D edits",
  "motion-remotion":
    "Remotion v4 (React/TS) — crisp iOS/macOS UI mockups, Liquid Glass, complex clipping, emoji & interactive maps",
  "motion-3d":
    "Opt-in 3D Studio — offline Three.js RGBA 3D props, @remotion/three stages & 9:16/3:4 3D cutaway explainers",
};

const TARGET_PRESETS = {
  universal: {
    label: "Project Universal (./skills + AGENTS.md)",
    skillsDir: (cwd, _home) => path.join(cwd, "skills"),
    extras: [{ src: "AGENTS.md", dst: (cwd) => path.join(cwd, "AGENTS.md") }],
  },
  claude: {
    label: "Claude Code (.claude/skills)",
    skillsDir: (cwd, home, scope) =>
      scope === "global"
        ? path.join(home, ".claude", "skills")
        : path.join(cwd, ".claude", "skills"),
    extras: [{ src: "CLAUDE.md", dst: (cwd) => path.join(cwd, "CLAUDE.md") }],
  },
  cursor: {
    label: "Cursor (.cursor/rules/motion-studio.mdc + ./skills)",
    skillsDir: (cwd) => path.join(cwd, "skills"),
    extras: [
      {
        src: ".cursor/rules/motion-studio.mdc",
        dst: (cwd) => path.join(cwd, ".cursor", "rules", "motion-studio.mdc"),
      },
    ],
  },
  antigravity: {
    label: "Antigravity / OpenCode (./skills + AGENTS.md + plugin.json)",
    skillsDir: (cwd, home, scope) =>
      scope === "global"
        ? path.join(home, ".agents", "skills")
        : path.join(cwd, "skills"),
    extras: [
      { src: "AGENTS.md", dst: (cwd) => path.join(cwd, "AGENTS.md") },
      { src: "plugin.json", dst: (cwd) => path.join(cwd, "plugin.json") },
    ],
  },
  "gemini-cli": {
    label: "Gemini CLI (.gemini/skills + GEMINI.md)",
    skillsDir: (cwd, home, scope) =>
      scope === "global"
        ? path.join(home, ".gemini", "skills")
        : path.join(cwd, ".gemini", "skills"),
    extras: [{ src: "GEMINI.md", dst: (cwd) => path.join(cwd, "GEMINI.md") }],
  },
  "gemini-web": {
    label: "Gemini Web (print copy-paste prompt installer)",
    skillsDir: null,
    extras: [],
  },
  custom: {
    label: "Custom directory path",
    skillsDir: (_cwd, _home, _scope, customDir) => path.resolve(customDir),
    extras: [],
  },
};

function parseArgs(argv) {
  const args = { _: [], flags: {} };
  for (let i = 0; i < argv.length; i++) {
    const tok = argv[i];
    if (tok.startsWith("--")) {
      const key = tok.slice(2);
      const next = argv[i + 1];
      if (!next || next.startsWith("--")) {
        args.flags[key] = true;
      } else {
        args.flags[key] = next;
        i++;
      }
    } else if (tok === "-y") {
      args.flags.yes = true;
    } else if (tok === "-h") {
      args.flags.help = true;
    } else {
      args._.push(tok);
    }
  }
  return args;
}

function whichCmd(candidates) {
  const isWin = process.platform === "win32";
  const finder = isWin ? "where" : "which";
  for (const bin of candidates) {
    const res = spawnSync(finder, [bin], { encoding: "utf-8" });
    if (res.status === 0 && res.stdout.trim()) {
      return res.stdout.trim().split(/\r?\n/)[0];
    }
  }
  return null;
}

function findPythonBin() {
  const finder = process.platform === "win32" ? "where" : "which";
  const names = process.platform === "win32" ? ["python", "python3"] : ["python3", "python"];
  const candidates = [];
  for (const name of names) {
    const res = spawnSync(finder, [name], { encoding: "utf-8" });
    if (res.status === 0 && res.stdout.trim()) {
      for (const line of res.stdout.trim().split(/\r?\n/)) {
        const trimmed = line.trim();
        if (trimmed && !candidates.includes(trimmed)) candidates.push(trimmed);
      }
    }
  }
  for (const cand of candidates) {
    if (process.platform === "win32" && /\\WindowsApps\\python/i.test(cand)) continue;
    const probe = spawnSync(cand, ["-c", "import sys; print(sys.version_info[0])"], {
      encoding: "utf-8",
      stdio: ["ignore", "pipe", "pipe"],
    });
    if (probe.status === 0 && probe.stdout.trim() === "3") return cand;
  }
  return null;
}

function findBrowserBin() {
  const direct = whichCmd(["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"]);
  if (direct) return direct;
  const knownPaths =
    process.platform === "darwin"
      ? [
          "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Chromium.app/Contents/MacOS/Chromium",
          "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
      : process.platform === "win32"
        ? [
            "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
            "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
            "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
          ]
        : [];
  for (const p of knownPaths) {
    if (fs.existsSync(p)) return p;
  }
  return null;
}

function detectRuntimeContext() {
  const isCi = Boolean(process.env.CI || process.env.GITHUB_ACTIONS || process.env.CODESPACES);
  const isSsh = Boolean(process.env.SSH_CONNECTION || process.env.SSH_TTY);
  const hasDisplay =
    process.platform === "darwin" ||
    process.platform === "win32" ||
    Boolean(process.env.DISPLAY || process.env.WAYLAND_DISPLAY);
  const headless = isCi || isSsh || !hasDisplay;
  return {
    mode: headless ? "headless_vm" : "local_interactive",
    hasDisplay,
    supportsLocalhostPreview: !headless,
    recommendedPreview: headless
      ? "Offline HTML (motion preview) or direct headless MP4 render"
      : "Live Localhost Studio Workbench (npx github:firgiawann/motion-studio studio <dir>)",
  };
}

export function compareSemver(a, b) {
  const pa = String(a || "")
    .replace(/^v/i, "")
    .split(".")
    .map((n) => parseInt(n, 10) || 0);
  const pb = String(b || "")
    .replace(/^v/i, "")
    .split(".")
    .map((n) => parseInt(n, 10) || 0);
  const len = Math.max(pa.length, pb.length, 3);
  for (let i = 0; i < len; i++) {
    const diff = (pa[i] || 0) - (pb[i] || 0);
    if (diff !== 0) return diff > 0 ? 1 : -1;
  }
  return 0;
}

function getCmdVersion(bin, args = ["--version"]) {
  try {
    const out = execFileSync(bin, args, { encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"] });
    return out.trim().split(/\r?\n/)[0];
  } catch {
    return null;
  }
}

function checkEnvironment() {
  const runtimeContext = detectRuntimeContext();
  const pythonBin = findPythonBin();
  const ffmpegBin = whichCmd(["ffmpeg"]);
  const ffprobeBin = whichCmd(["ffprobe"]);
  const chromeBin = findBrowserBin();
  const gccBin = whichCmd(["gcc", "clang"]);
  const gitBin = whichCmd(["git"]);

  let kineVersion = null;
  let motionStudioVersion = null;
  if (pythonBin) {
    try {
      const out = execFileSync(
        pythonBin,
        [
          "-c",
          "import json\n" +
            "res = {}\n" +
            "try:\n  import kine; res['kine'] = getattr(kine, '__version__', 'installed')\n" +
            "except Exception: res['kine'] = None\n" +
            "try:\n  import motion_studio; res['motion_studio'] = getattr(motion_studio, '__version__', 'installed')\n" +
            "except Exception: res['motion_studio'] = None\n" +
            "print(json.dumps(res))",
        ],
        { encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"] }
      );
      const parsed = JSON.parse(out.trim());
      kineVersion = parsed.kine;
      motionStudioVersion = parsed.motion_studio;
    } catch {
      // ignore
    }
  }

  const kineNeedsUpgrade = Boolean(kineVersion && /^\d/.test(String(kineVersion)) && compareSemver(kineVersion, "10.3.2") < 0);
  const missing = [];
  if (!pythonBin) missing.push({ name: "python3 (optional)", requiredFor: "KINE Engine & motion CLI", hint: "Install Python 3.10+" });
  if (!ffmpegBin) missing.push({ name: "ffmpeg", requiredFor: "Video/audio muxing & SSIM/PSNR QA", hint: "sudo apt install ffmpeg  # or brew install ffmpeg" });
  if (!chromeBin) {
    missing.push({
      name: "chrome/chromium (optional)",
      requiredFor: "Headless Remotion & Studio3D MP4 export (KINE & Live Studio Preview work without it)",
      hint: "Install Google Chrome/Chromium, or run 'npx remotion browser ensure' inside a Remotion project",
    });
  }
  if (!gccBin) missing.push({ name: "gcc (optional)", requiredFor: "KINE CPU-SIMD acceleration (falls back to NumPy)", hint: "sudo apt install build-essential" });
  if (!kineVersion) {
    missing.push({
      name: "kine-engine (v10.3.2, optional)",
      requiredFor: "Rendering .kine DSL & flow-audit",
      hint: "pip install 'git+https://github.com/firgiawann/motion-studio.git#subdirectory=packages/kine-engine'",
    });
  } else if (kineNeedsUpgrade) {
    missing.push({
      name: `kine-engine upgrade (${kineVersion} -> 10.3.2)`,
      requiredFor: "Fixes UTF-8 mojibake, parented APCA, cam3d fixed=true Z-order",
      hint: "pip install --upgrade 'git+https://github.com/firgiawann/motion-studio.git#subdirectory=packages/kine-engine'",
    });
  }
  if (!motionStudioVersion) {
    missing.push({
      name: "motion-studio CLI (optional)",
      requiredFor: "motion doctor / plan / window / animatic / sound / audit-geo / audit-seams / eval-video / preview / studio / learn",
      hint: "pip install 'git+https://github.com/firgiawann/motion-studio.git#subdirectory=packages/motion-studio'",
    });
  }

  return {
    node: process.version,
    platform: process.platform,
    runtimeContext,
    binaries: {
      python: pythonBin ? { ok: true, path: pythonBin, version: getCmdVersion(pythonBin) } : { ok: false },
      ffmpeg: ffmpegBin ? { ok: true, path: ffmpegBin } : { ok: false },
      ffprobe: ffprobeBin ? { ok: true, path: ffprobeBin } : { ok: false },
      chrome: chromeBin ? { ok: true, path: chromeBin } : { ok: false },
      gcc: gccBin ? { ok: true, path: gccBin } : { ok: false },
      git: gitBin ? { ok: true, path: gitBin } : { ok: false },
    },
    pythonPackages: {
      kine: { installed: Boolean(kineVersion), version: kineVersion, needsUpgrade: kineNeedsUpgrade },
      motion_studio: { installed: Boolean(motionStudioVersion), version: motionStudioVersion },
    },
    missing,
  };
}

function printDoctorHuman(env) {
  console.log("\n=== Motion Studio Environment Check ===");
  console.log(`  Runtime Mode   : ${env.runtimeContext.mode} (${env.runtimeContext.recommendedPreview})`);
  console.log(`  Node.js        : ${env.node} (OK)`);
  for (const [k, v] of Object.entries(env.binaries)) {
    const label = k === "chrome" ? "browser" : k;
    console.log(`  ${label.padEnd(14)} : ${v.ok ? `OK (${v.path})` : "MISSING (optional for KINE/Studio)"}`);
  }
  const k = env.pythonPackages.kine;
  console.log(
    `  kine-engine    : ${
      k.installed
        ? k.needsUpgrade
          ? `OUTDATED (${k.version} -> upgrade to 10.3.2 recommended)`
          : `OK (${k.version})`
        : "NOT INSTALLED (optional if using Remotion only)"
    }`
  );
  const m = env.pythonPackages.motion_studio;
  console.log(`  motion CLI     : ${m.installed ? `OK (${m.version})` : "NOT INSTALLED (skills work standalone)"}`);
  if (env.missing.length > 0) {
    console.log("\nOptional / recommended installs:");
    for (const item of env.missing) {
      console.log(`  - ${item.name} — ${item.requiredFor}`);
      console.log(`    $ ${item.hint}`);
    }
  } else {
    console.log("\nAll recommended tools & Python engines are ready!");
  }
}

function copyDirRecursive(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const s = path.join(src, entry.name);
    const d = path.join(dst, entry.name);
    if (entry.isDirectory()) copyDirRecursive(s, d);
    else fs.copyFileSync(s, d);
  }
}

function disableSkillMarkersRecursive(dir) {
  if (!fs.existsSync(dir)) return;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      disableSkillMarkersRecursive(full);
    } else if (entry.name.toLowerCase() === "skill.md") {
      fs.renameSync(full, path.join(dir, `${entry.name}.archived`));
    }
  }
}

function moveOrCopyArchive(srcDir, dstDir) {
  fs.mkdirSync(path.dirname(dstDir), { recursive: true });
  try {
    fs.renameSync(srcDir, dstDir);
  } catch {
    copyDirRecursive(srcDir, dstDir);
    fs.rmSync(srcDir, { recursive: true, force: true });
  }
  disableSkillMarkersRecursive(dstDir);
}

function collectFilesRecursive(dir, baseDir = dir) {
  const out = [];
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...collectFilesRecursive(full, baseDir));
    } else {
      out.push({ abs: full, rel: path.relative(baseDir, full).replace(/\\/g, "/") });
    }
  }
  return out;
}

export function detectExistingAndLearned(destSkillsDir, selectedSkills, cwd) {
  const existingSkills = [];
  const legacySkills = [];
  const detectedLearned = [];

  if (fs.existsSync(destSkillsDir)) {
    const entries = fs.readdirSync(destSkillsDir, { withFileTypes: true }).filter((e) => e.isDirectory());
    for (const e of entries) {
      if (selectedSkills.includes(e.name)) existingSkills.push(e.name);
      else if (LEGACY_SKILL_NAMES.includes(e.name)) legacySkills.push(e.name);
    }

    // Detect any custom `learned/` directories, `*learned*` files, or customized `field-lessons.md` inside existing skills
    for (const skill of existingSkills) {
      const skillDir = path.join(destSkillsDir, skill);
      const files = collectFilesRecursive(skillDir);
      for (const f of files) {
        const lowerRel = f.rel.toLowerCase();
        if (lowerRel.startsWith("learned/") || lowerRel.includes("/learned/") || /learned.*\.(json|jsonl|md)$/i.test(lowerRel)) {
          detectedLearned.push({ kind: "skill-learned-file", skill, rel: f.rel, abs: f.abs });
        }
      }
      if (skill === "motion-director") {
        const existingLessons = path.join(skillDir, "references", "field-lessons.md");
        const incomingLessons = path.join(PKG_ROOT, "skills", "motion-director", "references", "field-lessons.md");
        if (fs.existsSync(existingLessons) && fs.existsSync(incomingLessons)) {
          const oldTxt = fs.readFileSync(existingLessons, "utf-8").replace(/\r\n/g, "\n").trim();
          const newTxt = fs.readFileSync(incomingLessons, "utf-8").replace(/\r\n/g, "\n").trim();
          if (oldTxt && oldTxt !== newTxt && !newTxt.includes(oldTxt)) {
            detectedLearned.push({
              kind: "field-lessons",
              skill,
              rel: "references/field-lessons.md",
              abs: existingLessons,
            });
          }
        }
      }
    }
  }

  // Also check adjacent `library/learned` vault (project cwd or parent of skillsDir)
  const vaultCandidates = [...new Set([path.join(cwd, "library", "learned"), path.join(path.dirname(destSkillsDir), "library", "learned")])];
  for (const vDir of vaultCandidates) {
    if (!fs.existsSync(vDir)) continue;
    const files = collectFilesRecursive(vDir).filter((f) => f.rel !== "INDEX.json" && (f.rel.endsWith(".json") || f.rel.endsWith(".jsonl")));
    if (files.length > 0) {
      detectedLearned.push({
        kind: "library-learned-vault",
        skill: null,
        rel: "library/learned",
        abs: vDir,
        fileCount: files.length,
      });
    }
  }

  return { existingSkills, legacySkills, detectedLearned };
}

function mergeJsonlUnique(oldTxt, newTxt) {
  const seen = new Set();
  const out = [];
  for (const raw of [...newTxt.split(/\r?\n/), ...oldTxt.split(/\r?\n/)]) {
    const line = raw.trim();
    if (!line) continue;
    let key = line;
    try {
      const obj = JSON.parse(line);
      if (obj && typeof obj.id === "string") key = `id:${obj.id}`;
    } catch {
      // keep raw line key
    }
    if (!seen.has(key)) {
      seen.add(key);
      out.push(line);
    }
  }
  return out.join("\n") + (out.length ? "\n" : "");
}

function mergeFieldLessons(oldTxt, newTxt) {
  const normOld = oldTxt.replace(/\r\n/g, "\n").trim();
  const normNew = newTxt.replace(/\r\n/g, "\n").trim();
  if (!normOld || normNew.includes(normOld)) return normNew + "\n";
  const newLines = new Set(normNew.split("\n").map((l) => l.trim()).filter(Boolean));
  const extraLines = normOld
    .split("\n")
    .filter((l) => {
      const t = l.trim();
      return t.length > 0 && !t.startsWith("# ") && !newLines.has(t);
    });
  if (extraLines.length === 0) return normNew + "\n";
  return `${normNew}\n\n---\n\n## Preserved Local Field Lessons (Merged on Update)\n\n${extraLines.join("\n")}\n`;
}

function applyLearnedPolicy(snapshots, destSkillsDir, onLearned) {
  const actions = [];
  if (onLearned === "overwrite") {
    return actions;
  }
  for (const snap of snapshots) {
    if (snap.kind === "skill-learned-file") {
      const dst = path.join(destSkillsDir, snap.skill, snap.rel);
      fs.mkdirSync(path.dirname(dst), { recursive: true });
      if (onLearned === "keep" || !fs.existsSync(dst)) {
        fs.writeFileSync(dst, snap.content);
        actions.push({ action: onLearned === "keep" ? "kept" : "merged-preserved", target: dst });
      } else if (snap.rel.endsWith(".jsonl")) {
        const merged = mergeJsonlUnique(snap.content.toString("utf-8"), fs.readFileSync(dst, "utf-8"));
        fs.writeFileSync(dst, merged, "utf-8");
        actions.push({ action: "merged-jsonl", target: dst });
      } else if (snap.rel.endsWith(".json")) {
        try {
          const oldObj = JSON.parse(snap.content.toString("utf-8"));
          const newObj = JSON.parse(fs.readFileSync(dst, "utf-8"));
          if (Array.isArray(oldObj) && Array.isArray(newObj)) {
            const byId = new Map();
            for (const item of [...newObj, ...oldObj]) {
              byId.set(item?.id || JSON.stringify(item), item);
            }
            fs.writeFileSync(dst, JSON.stringify([...byId.values()], null, 2) + "\n", "utf-8");
          } else if (oldObj && newObj && typeof oldObj === "object" && typeof newObj === "object") {
            fs.writeFileSync(dst, JSON.stringify({ ...newObj, ...oldObj }, null, 2) + "\n", "utf-8");
          }
          actions.push({ action: "merged-json", target: dst });
        } catch {
          fs.writeFileSync(dst, snap.content);
          actions.push({ action: "kept-fallback", target: dst });
        }
      } else {
        const merged = mergeFieldLessons(snap.content.toString("utf-8"), fs.readFileSync(dst, "utf-8"));
        fs.writeFileSync(dst, merged, "utf-8");
        actions.push({ action: "merged-text", target: dst });
      }
    } else if (snap.kind === "field-lessons") {
      const dst = path.join(destSkillsDir, snap.skill, snap.rel);
      if (onLearned === "keep") {
        fs.writeFileSync(dst, snap.content);
        actions.push({ action: "kept", target: dst });
      } else if (onLearned === "merge" && fs.existsSync(dst)) {
        const merged = mergeFieldLessons(snap.content.toString("utf-8"), fs.readFileSync(dst, "utf-8"));
        fs.writeFileSync(dst, merged, "utf-8");
        actions.push({ action: "merged-field-lessons", target: dst });
      }
    }
  }
  return actions;
}

function loadLibrarySummary() {
  const idxPath = path.join(PKG_ROOT, "library", "INDEX.json");
  if (!fs.existsSync(idxPath)) return { total: 0, counts: {} };
  const data = JSON.parse(fs.readFileSync(idxPath, "utf-8"));
  return { total: data.total_presets ?? data.total ?? 0, counts: data.counts || {} };
}

function printHelp() {
  console.log(`motion-studio — Unified Motion Graphics, Video Teardown & 3D Studio Skill Suite (npx CLI)

Usage:
  npx github:firgiawann/motion-studio [command] [options]

Commands:
  install      Interactive installer: checks environment, handles updates/archives & learned merge (default)
  update       Update existing skills cleanly (archives & disables old/legacy skills, preserves learned data)
  doctor       Check Node, Python, FFmpeg, Chrome, GCC, and KINE Engine v10.3.2 version
  list         List all 6 unified skills with beginner-friendly descriptions and preset counts
  init [dir]   Scaffold a separated project (--engine kine|html|remotion, --aspect, --mode)
  studio [dir] Launch live localhost Workbench (KINE WYSIWYG + HTML 1:1 60fps preview & local MP4 export)
  gemini-web   Print the self-contained Gemini Web prompt installer

Install / Update Options:
  --target <universal|claude|cursor|antigravity|gemini-cli|gemini-web|custom>
  --scope <project|global>     Install in current project (default) or user home directory
  --dir <path>                 Custom destination directory (used with --target custom)
  --skills <all|s1,s2,...>     Comma-separated subset of skills (default: all)
  --on-existing <archive|replace|skip>
                               How to handle existing/legacy skills (default: archive -> renames SKILL.md outside skills/)
  --on-learned <merge|keep|overwrite>
                               How to handle existing learned data/field-lessons (interactive asks; --yes defaults to merge)
  --yes, -y                    Non-interactive mode (accept safe defaults: archive old skills + merge learned)
  --dry-run                    Preview files without writing anything
  --json                       Output machine-readable JSON
`);
}

async function runInstall(flags) {
  const asJson = Boolean(flags.json);
  const dryRun = Boolean(flags["dry-run"]);
  const nonInteractive = Boolean(flags.yes || asJson || !process.stdin.isTTY);
  const cwd = process.cwd();
  const home = os.homedir();

  const env = checkEnvironment();
  if (!asJson) {
    printDoctorHuman(env);
  }

  let target = typeof flags.target === "string" ? flags.target : null;
  let scope = flags.scope === "global" ? "global" : "project";
  let customDir = typeof flags.dir === "string" ? flags.dir : null;
  let selectedSkills = ALL_SKILLS;

  if (typeof flags.skills === "string" && flags.skills !== "all") {
    selectedSkills = flags.skills
      .split(",")
      .map((s) => s.trim())
      .filter((s) => ALL_SKILLS.includes(s));
    if (selectedSkills.length === 0) {
      throw new Error(`No valid skills specified. Valid: ${ALL_SKILLS.join(", ")}`);
    }
  }

  if (!target && !nonInteractive) {
    const rl = createInterface({ input: process.stdin, output: process.stdout });
    try {
      console.log("\nWhere would you like to install the Motion Studio skills?");
      const keys = Object.keys(TARGET_PRESETS);
      keys.forEach((k, idx) => {
        console.log(`  ${idx + 1}. ${TARGET_PRESETS[k].label}`);
      });
      const ans = (await rl.question("\nSelect target [1-7, default 1]: ")).trim();
      const idx = ans ? Number(ans) - 1 : 0;
      target = keys[idx] || "universal";

      if (["claude", "antigravity", "gemini-cli"].includes(target)) {
        const sc = (await rl.question("Scope? (1) Current project [default], (2) Global home: ")).trim();
        scope = sc === "2" ? "global" : "project";
      }

      if (target === "custom") {
        customDir = (await rl.question("Enter destination directory path: ")).trim() || path.join(cwd, "skills");
      }

      if (target !== "gemini-web") {
        console.log(`\nSkills to install (ALL ${ALL_SKILLS.length} by default):`);
        for (const s of ALL_SKILLS) {
          console.log(`  - ${s.padEnd(16)} : ${SKILL_DESCRIPTIONS[s]}`);
        }
        const skAns = (await rl.question(`\nPress Enter for ALL ${ALL_SKILLS.length}, or type comma-separated names: `)).trim();
        if (skAns) {
          const filtered = skAns
            .split(",")
            .map((s) => s.trim())
            .filter((s) => ALL_SKILLS.includes(s));
          if (filtered.length > 0) selectedSkills = filtered;
        }
      }
    } finally {
      rl.close();
    }
  }

  target = target || "universal";
  if (!TARGET_PRESETS[target]) {
    throw new Error(`Unknown --target '${target}'. Valid: ${Object.keys(TARGET_PRESETS).join(", ")}`);
  }

  if (target === "gemini-web") {
    const promptFile = path.join(PKG_ROOT, "integrations", "gemini-web", "INSTALL_VIA_PROMPT.md");
    const content = fs.readFileSync(promptFile, "utf-8");
    if (asJson) {
      console.log(JSON.stringify({ target, dry_run: dryRun, prompt_file: promptFile, length: content.length }, null, 2));
    } else {
      console.log("\n" + content);
    }
    return;
  }

  if (target === "custom" && !customDir) {
    customDir = path.join(cwd, "skills");
  }

  const preset = TARGET_PRESETS[target];
  const destSkillsDir = preset.skillsDir(cwd, home, scope, customDir);

  const detected = detectExistingAndLearned(destSkillsDir, selectedSkills, cwd);
  const validExistingModes = new Set(["archive", "replace", "skip"]);
  const validLearnedModes = new Set(["merge", "keep", "overwrite"]);

  let onExisting = typeof flags["on-existing"] === "string" ? flags["on-existing"].toLowerCase() : null;
  if (onExisting === "update") onExisting = "archive";
  if (onExisting && !validExistingModes.has(onExisting)) {
    throw new Error(`Unknown --on-existing '${onExisting}'. Valid: archive, replace, skip`);
  }

  let onLearned = typeof flags["on-learned"] === "string" ? flags["on-learned"].toLowerCase() : null;
  if (onLearned && !validLearnedModes.has(onLearned)) {
    throw new Error(`Unknown --on-learned '${onLearned}'. Valid: merge, keep, overwrite`);
  }

  const hasExistingOrLegacy = detected.existingSkills.length > 0 || detected.legacySkills.length > 0;
  const hasLearned = detected.detectedLearned.length > 0;

  if (!nonInteractive && ((hasExistingOrLegacy && !onExisting) || (hasLearned && !onLearned))) {
    const rl = createInterface({ input: process.stdin, output: process.stdout });
    try {
      if (hasExistingOrLegacy && !onExisting) {
        console.log("\nExisting / legacy motion skills detected:");
        if (detected.existingSkills.length > 0) {
          console.log(`  - Installed : ${detected.existingSkills.join(", ")}`);
        }
        if (detected.legacySkills.length > 0) {
          console.log(`  - Legacy    : ${detected.legacySkills.join(", ")}`);
        }
        console.log("How should existing/legacy skills be handled?");
        console.log("  1. Archive & Update [Recommended] — move old/legacy skills to backup folder & rename SKILL.md -> SKILL.md.archived, then install fresh");
        console.log("  2. Replace in-place — delete old copies & overwrite cleanly");
        console.log("  3. Skip existing — keep existing skills untouched, install missing only");
        const exAns = (await rl.question("Select action [1-3, default 1]: ")).trim();
        onExisting = exAns === "2" ? "replace" : exAns === "3" ? "skip" : "archive";
      }

      if (hasLearned && !onLearned) {
        console.log("\nExisting learned knowledge / custom field lessons detected:");
        for (const item of detected.detectedLearned) {
          console.log(`  - ${item.skill ? `${item.skill}/${item.rel}` : item.rel} (${item.kind})`);
        }
        console.log("How should existing `learned` data be handled?");
        console.log("  1. Merge [Recommended] — combine old + new learned entries & keep custom field lessons");
        console.log("  2. Keep existing — preserve all old learned files verbatim");
        console.log("  3. Overwrite — replace cleanly with fresh package files (old copy kept in archive if archiving)");
        const lAns = (await rl.question("Select learned policy [1-3, default 1]: ")).trim();
        onLearned = lAns === "2" ? "keep" : lAns === "3" ? "overwrite" : "merge";
      }
    } finally {
      rl.close();
    }
  }

  onExisting = onExisting || (hasExistingOrLegacy ? "archive" : "replace");
  onLearned = onLearned || "merge";

  // Snapshot existing skill-internal learned data BEFORE archiving/replacing
  const learnedSnapshots = [];
  if (hasLearned && onExisting !== "skip") {
    for (const item of detected.detectedLearned) {
      if (item.kind === "skill-learned-file" || item.kind === "field-lessons") {
        if (fs.existsSync(item.abs)) {
          learnedSnapshots.push({ ...item, content: fs.readFileSync(item.abs) });
        }
      }
    }
  }

  const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14);
  const archiveDir =
    hasExistingOrLegacy && onExisting === "archive"
      ? path.join(path.dirname(path.resolve(destSkillsDir)), "_archived_motion_skills", stamp)
      : null;

  const archived = [];
  const skipped = [];
  const installed = [];
  const copiedExtras = [];

  // Handle legacy skills (archive or remove only when archiving/replacing)
  for (const legacy of detected.legacySkills) {
    const srcLegacy = path.join(destSkillsDir, legacy);
    if (onExisting === "archive" && archiveDir) {
      const dstArchive = path.join(archiveDir, legacy);
      if (!dryRun && fs.existsSync(srcLegacy)) {
        moveOrCopyArchive(srcLegacy, dstArchive);
      }
      archived.push({ skill: legacy, reason: "legacy", destination: dstArchive });
    }
  }

  for (const skill of selectedSkills) {
    const src = path.join(PKG_ROOT, "skills", skill);
    const dst = path.join(destSkillsDir, skill);
    const exists = fs.existsSync(dst);

    if (exists && onExisting === "skip") {
      skipped.push({ skill, destination: dst });
      continue;
    }
    if (exists && onExisting === "archive" && archiveDir) {
      const dstArchive = path.join(archiveDir, skill);
      if (!dryRun) {
        moveOrCopyArchive(dst, dstArchive);
      }
      archived.push({ skill, reason: "updated", destination: dstArchive });
    } else if (exists && onExisting === "replace") {
      if (!dryRun) {
        fs.rmSync(dst, { recursive: true, force: true });
      }
    }

    if (!dryRun) {
      copyDirRecursive(src, dst);
    }
    installed.push({ skill, destination: dst, action: exists ? onExisting : "fresh" });
  }

  let learnedActions = [];
  if (!dryRun && learnedSnapshots.length > 0 && onExisting !== "skip") {
    learnedActions = applyLearnedPolicy(learnedSnapshots, destSkillsDir, onLearned);
  }

  if (scope === "project") {
    for (const ex of preset.extras) {
      const src = path.join(PKG_ROOT, ex.src);
      const dst = ex.dst(cwd);
      if (fs.existsSync(src)) {
        if (!dryRun && (!fs.existsSync(dst) || onExisting === "replace" || onExisting === "archive")) {
          fs.mkdirSync(path.dirname(dst), { recursive: true });
          fs.copyFileSync(src, dst);
        }
        copiedExtras.push({ file: ex.src, destination: dst });
      }
    }
  }

  const result = {
    status: "OK",
    dry_run: dryRun,
    target,
    scope,
    skills_dir: destSkillsDir,
    on_existing: onExisting,
    on_learned: onLearned,
    existing_skills: detected.existingSkills,
    legacy_skills: detected.legacySkills,
    detected_learned: detected.detectedLearned.map(({ kind, skill, rel, fileCount }) => ({ kind, skill, rel, fileCount })),
    archive_dir: archiveDir,
    archived_skills: archived,
    skipped_skills: skipped,
    learned_actions: learnedActions,
    installed_skills: installed,
    extras: copiedExtras,
    missing_dependencies: env.missing,
  };

  if (asJson) {
    console.log(JSON.stringify(result, null, 2));
  } else {
    if (archived.length > 0) {
      console.log(`\n${dryRun ? "[DRY-RUN] Would archive" : "Archived"} ${archived.length} old/legacy skills -> ${archiveDir} (SKILL.md renamed to SKILL.md.archived)`);
      for (const a of archived) console.log(`  ~ ${a.skill} (${a.reason})`);
    }
    console.log(`\n${dryRun ? "[DRY-RUN] Would install" : "Installed"} ${installed.length} skills -> ${destSkillsDir}`);
    for (const item of installed) {
      console.log(`  + ${item.skill} (${item.action})`);
    }
    if (skipped.length > 0) {
      console.log(`Skipped ${skipped.length} existing skills: ${skipped.map((s) => s.skill).join(", ")}`);
    }
    if (learnedActions.length > 0) {
      console.log(`Learned data policy (${onLearned}):`);
      for (const la of learnedActions) console.log(`  * ${la.action}: ${la.target}`);
    }
    if (copiedExtras.length > 0) {
      console.log("Workspace adapters synced:");
      for (const ex of copiedExtras) console.log(`  + ${ex.destination}`);
    }
    if (env.missing.length > 0) {
      console.log("\nReminder: run any optional dependency commands shown above if you want local KINE/FFmpeg/3D rendering.");
    }
  }
}

async function main() {
  const parsed = parseArgs(process.argv.slice(2));
  if (parsed.flags.help) {
    printHelp();
    return;
  }

  const cmd = parsed._[0] || "install";
  const asJson = Boolean(parsed.flags.json);

  if (cmd === "doctor") {
    const env = checkEnvironment();
    if (asJson) console.log(JSON.stringify(env, null, 2));
    else printDoctorHuman(env);
    return;
  }

  if (cmd === "list") {
    const lib = loadLibrarySummary();
    const payload = {
      name: "motion-studio",
      skills: ALL_SKILLS,
      skill_descriptions: SKILL_DESCRIPTIONS,
      presets: lib,
    };
    if (asJson) {
      console.log(JSON.stringify(payload, null, 2));
    } else {
      console.log(`Motion Studio Suite — ${ALL_SKILLS.length} Unified Agent Skills:`);
      for (const s of ALL_SKILLS) {
        console.log(`  - ${s.padEnd(16)} : ${SKILL_DESCRIPTIONS[s]}`);
      }
      console.log(`\nUniversal Presets: ${lib.total} (${JSON.stringify(lib.counts)})`);
    }
    return;
  }

  if (cmd === "init") {
    const targetDir = parsed._[1] || ".";
    const out = scaffoldStudioProject(targetDir, {
      title: parsed.flags.title,
      aspect: parsed.flags.aspect || "9:16",
      creativeMode: parsed.flags.mode || "editorial-story",
      engine: parsed.flags.engine || "kine",
      overwrite: Boolean(parsed.flags.force),
    });
    if (asJson) {
      console.log(JSON.stringify({ status: "OK", ...out }, null, 2));
    } else {
      console.log(`\nInitialized Motion Studio project -> ${out.projectDir}`);
      console.log(`  + project.json (${out.project.aspect}, ${out.project.creative_mode}, engine=${out.project.engine})`);
      if (out.templateScene) console.log(`  + scene.kine.tmpl + scene.resolved.kine (WYSIWYG KINE single source of truth)`);
      if (out.stageHtml) console.log(`  + stage.html (60fps Live HTML/Liquid Glass stage + 1:1 Chrome CDP MP4 export)`);
      console.log(`  + assets/  (replaceable raster image slots, incl. hero_placeholder.png)`);
      console.log(`  + audio/   (replaceable WAV/MP3/M4A audio slots)`);
      console.log(`  + out/     (local MP4 exports)`);
      console.log(`\nLaunch live WYSIWYG Workbench & local MP4 export:\n  npx github:firgiawann/motion-studio studio "${out.projectDir}"`);
    }
    return;
  }

  if (cmd === "studio") {
    const targetDir = parsed._[1] || ".";
    const port = Number(parsed.flags.port) || 4310;
    const host = parsed.flags.host || "127.0.0.1";
    if (parsed.flags["dry-run"]) {
      const payload = {
        dry_run: true,
        project_dir: path.resolve(targetDir),
        host,
        port,
        url: `http://${host}:${port}`,
      };
      if (asJson) console.log(JSON.stringify(payload, null, 2));
      else console.log(`[DRY-RUN] Would start Motion Studio Workbench at ${payload.url} for ${payload.project_dir}`);
      return;
    }
    const started = await startStudioServer(targetDir, {
      port,
      host,
      aspect: parsed.flags.aspect,
      creativeMode: parsed.flags.mode,
    });
    if (asJson) {
      console.log(JSON.stringify({ status: "RUNNING", url: started.url, project_dir: path.resolve(targetDir) }, null, 2));
    } else {
      console.log(`\nMotion Studio Workbench running at ${started.url}`);
      console.log(`Project : ${path.resolve(targetDir)}`);
      console.log("Press Ctrl+C to stop.");
    }
    return;
  }

  if (cmd === "gemini-web") {
    const promptFile = path.join(PKG_ROOT, "integrations", "gemini-web", "INSTALL_VIA_PROMPT.md");
    console.log(fs.readFileSync(promptFile, "utf-8"));
    return;
  }

  if (cmd === "install" || cmd === "update") {
    const installFlags = cmd === "update" && !parsed.flags["on-existing"] ? { ...parsed.flags, "on-existing": "archive" } : parsed.flags;
    await runInstall(installFlags);
    return;
  }

  console.error(`Unknown command '${cmd}'. Run with --help for usage.`);
  process.exit(1);
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename)) {
  main().catch((err) => {
    console.error(`Error: ${err.message}`);
    process.exit(1);
  });
}
