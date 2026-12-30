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
  const pythonBin = whichCmd(["python3", "python"]);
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

  const kineNeedsUpgrade = Boolean(kineVersion && kineVersion !== "10.3.2" && kineVersion < "10.3.2");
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
  install      Interactive installer: checks environment, lets you choose target & skills (default)
  doctor       Check Node, Python, FFmpeg, Chrome, GCC, and KINE Engine v10.3.2 version
  list         List all 6 unified skills with beginner-friendly descriptions and preset counts
  gemini-web   Print the self-contained Gemini Web prompt installer

Install Options:
  --target <universal|claude|cursor|antigravity|gemini-cli|gemini-web|custom>
  --scope <project|global>     Install in current project (default) or user home directory
  --dir <path>                 Custom destination directory (used with --target custom)
  --skills <all|s1,s2,...>     Comma-separated subset of skills (default: all)
  --yes, -y                    Non-interactive mode (accept defaults)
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
  const installed = [];
  const copiedExtras = [];

  for (const skill of selectedSkills) {
    const src = path.join(PKG_ROOT, "skills", skill);
    const dst = path.join(destSkillsDir, skill);
    if (!dryRun) {
      copyDirRecursive(src, dst);
    }
    installed.push({ skill, destination: dst });
  }

  if (scope === "project") {
    for (const ex of preset.extras) {
      const src = path.join(PKG_ROOT, ex.src);
      const dst = ex.dst(cwd);
      if (fs.existsSync(src)) {
        if (!dryRun && !fs.existsSync(dst)) {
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
    installed_skills: installed,
    extras: copiedExtras,
    missing_dependencies: env.missing,
  };

  if (asJson) {
    console.log(JSON.stringify(result, null, 2));
  } else {
    console.log(`\n${dryRun ? "[DRY-RUN] Would install" : "Installed"} ${installed.length} skills -> ${destSkillsDir}`);
    for (const item of installed) {
      console.log(`  + ${item.skill}`);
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
      console.log(`  + project.json (${out.project.aspect}, ${out.project.creative_mode})`);
      console.log(`  + assets/  (replaceable image & video slots)`);
      console.log(`  + audio/   (replaceable music & voiceover slots)`);
      console.log(`  + preview.html (live interactive stage)`);
      console.log(`\nLaunch live preview & local MP4 export:\n  npx github:firgiawann/motion-studio studio "${out.projectDir}"`);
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

  if (cmd === "install") {
    await runInstall(parsed.flags);
    return;
  }

  console.error(`Unknown command '${cmd}'. Run with --help for usage.`);
  process.exit(1);
}

main().catch((err) => {
  console.error(`Error: ${err.message}`);
  process.exit(1);
});
