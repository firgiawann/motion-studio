import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";

import { compareSemver } from "../bin/motion-studio.mjs";
import { startStudioServer, createPlaceholderPng } from "../bin/studio-server.mjs";

const CLI = path.resolve("bin/motion-studio.mjs");

test("compareSemver handles multi-digit versions numerically", () => {
  assert.equal(compareSemver("10.10.0", "10.3.2"), 1);
  assert.equal(compareSemver("9.9.9", "10.3.2"), -1);
  assert.equal(compareSemver("10.3.2", "10.3.2"), 0);
  assert.equal(compareSemver("v3.2.0", "3.1.9"), 1);
});

test("motion-studio CLI --help documents init, studio, update, and learned policy", () => {
  const help = execFileSync(process.execPath, [CLI, "--help"], { encoding: "utf-8" });
  assert.ok(help.includes("init [dir]"));
  assert.ok(help.includes("studio [dir]"));
  assert.ok(help.includes("update"));
  assert.ok(help.includes("--on-existing"));
  assert.ok(help.includes("--on-learned"));
});

test("motion-studio CLI update archives/renames old & legacy skills and supports learned merge/keep/overwrite", () => {
  const baseTmp = fs.mkdtempSync(path.join(os.tmpdir(), "motion-studio-upd-"));
  const skillsDir = path.join(baseTmp, "skills");
  try {
    // 1. Initial install of motion-director + simulate legacy skill + custom learned files
    execFileSync(
      process.execPath,
      [CLI, "install", "--target", "custom", "--dir", skillsDir, "--skills", "motion-director", "--yes", "--json"],
      { encoding: "utf-8" }
    );
    const legacyDir = path.join(skillsDir, "kine-engine-v10.3-mograph");
    fs.mkdirSync(legacyDir, { recursive: true });
    fs.writeFileSync(path.join(legacyDir, "SKILL.md"), "---\nname: kine-engine-v10.3-mograph\n---\nold\n", "utf-8");

    const customLearnedFile = path.join(skillsDir, "motion-director", "learned", "my_custom_rig.json");
    fs.mkdirSync(path.dirname(customLearnedFile), { recursive: true });
    fs.writeFileSync(customLearnedFile, JSON.stringify({ id: "my_custom_rig", note: "preserve me" }), "utf-8");

    const lessonsPath = path.join(skillsDir, "motion-director", "references", "field-lessons.md");
    fs.appendFileSync(lessonsPath, "\n- CUSTOM USER LESSON: Always keep warm amber glow subtle.\n", "utf-8");

    // 2. Run `update` with --on-learned merge (default archive old/legacy + merge learned)
    const updOut = execFileSync(
      process.execPath,
      [
        CLI, "update", "--target", "custom", "--dir", skillsDir,
        "--skills", "motion-director", "--on-learned", "merge", "--yes", "--json",
      ],
      { encoding: "utf-8" }
    );
    const upd = JSON.parse(updOut);
    assert.equal(upd.status, "OK");
    assert.equal(upd.on_existing, "archive");
    assert.equal(upd.on_learned, "merge");
    assert.ok(upd.legacy_skills.includes("kine-engine-v10.3-mograph"));
    assert.ok(upd.archive_dir && fs.existsSync(upd.archive_dir));
    // Old & legacy skills were moved out of active skillsDir and SKILL.md renamed -> SKILL.md.archived
    assert.equal(fs.existsSync(legacyDir), false, "Legacy skill must be moved out of active skills dir");
    assert.ok(fs.existsSync(path.join(upd.archive_dir, "kine-engine-v10.3-mograph", "SKILL.md.archived")));
    assert.ok(fs.existsSync(path.join(upd.archive_dir, "motion-director", "SKILL.md.archived")));
    // Custom learned JSON & custom field lesson survived merge!
    assert.ok(fs.existsSync(customLearnedFile), "Custom learned file must be preserved on merge");
    const mergedLessons = fs.readFileSync(lessonsPath, "utf-8");
    assert.ok(mergedLessons.includes("CUSTOM USER LESSON: Always keep warm amber glow subtle."));

    // 3. Test --on-existing replace + --on-learned overwrite wipes stale custom files cleanly
    const staleFile = path.join(skillsDir, "motion-director", "stale_old_file.txt");
    fs.writeFileSync(staleFile, "stale", "utf-8");
    const repOut = execFileSync(
      process.execPath,
      [
        CLI, "install", "--target", "custom", "--dir", skillsDir,
        "--skills", "motion-director", "--on-existing", "replace", "--on-learned", "overwrite", "--yes", "--json",
      ],
      { encoding: "utf-8" }
    );
    const rep = JSON.parse(repOut);
    assert.equal(rep.status, "OK");
    assert.equal(fs.existsSync(staleFile), false, "Replace mode must remove stale files");
    assert.equal(fs.existsSync(customLearnedFile), false, "Overwrite learned mode must not re-inject old learned files");
  } finally {
    fs.rmSync(baseTmp, { recursive: true, force: true });
  }
});

test("motion-studio CLI list --json returns 6 skills and 120 presets", () => {
  const out = execFileSync(process.execPath, [CLI, "list", "--json"], { encoding: "utf-8" });
  const data = JSON.parse(out);
  assert.equal(data.name, "motion-studio");
  assert.equal(data.skills.length, 6);
  assert.ok(data.skills.includes("motion-analyze"));
  assert.ok(data.skills.includes("motion-3d"));
  assert.equal(Object.keys(data.skill_descriptions || {}).length, 6);
  assert.ok(data.presets.total >= 120);

  const human = execFileSync(process.execPath, [CLI, "list"], { encoding: "utf-8" });
  assert.ok(human.includes("6 Unified Agent Skills"));
  assert.ok(human.includes("motion-analyze"));
  assert.ok(human.includes("motion-3d"));
});

test("motion-studio CLI doctor --json inspects environment & runtimeContext cleanly", () => {
  const out = execFileSync(process.execPath, [CLI, "doctor", "--json"], { encoding: "utf-8" });
  const data = JSON.parse(out);
  assert.ok(data.node.startsWith("v"));
  assert.ok("binaries" in data);
  assert.ok("pythonPackages" in data);
  assert.ok(Array.isArray(data.missing));
  assert.ok(data.runtimeContext && (data.runtimeContext.mode === "headless_vm" || data.runtimeContext.mode === "local_interactive"));
});

test("motion-studio CLI install supports custom directory, subset skills, and dry-run", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "motion-studio-npx-"));
  try {
    const dryOut = execFileSync(
      process.execPath,
      [CLI, "install", "--target", "custom", "--dir", tmp, "--dry-run", "--json"],
      { encoding: "utf-8" }
    );
    const dry = JSON.parse(dryOut);
    assert.equal(dry.dry_run, true);
    assert.equal(dry.installed_skills.length, 6);
    assert.equal(fs.readdirSync(tmp).length, 0);

    const realOut = execFileSync(
      process.execPath,
      [CLI, "install", "--target", "custom", "--dir", tmp, "--skills", "motion-analyze,motion-3d", "--yes", "--json"],
      { encoding: "utf-8" }
    );
    const real = JSON.parse(realOut);
    assert.equal(real.status, "OK");
    assert.equal(real.installed_skills.length, 2);
    assert.ok(fs.existsSync(path.join(tmp, "motion-analyze", "SKILL.md")));
    assert.ok(fs.existsSync(path.join(tmp, "motion-analyze", "references", "teardown-protocol.md")));
    assert.ok(fs.existsSync(path.join(tmp, "motion-3d", "SKILL.md")));
    assert.ok(fs.existsSync(path.join(tmp, "motion-3d", "references", "standalone-3d-fallback.md")));
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test("motion-studio init & Localhost KINE Workbench serve slots, raster upload, and valid export plan", async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "motion-studio-wb-"));
  let started = null;
  try {
    const initOut = execFileSync(
      process.execPath,
      [CLI, "init", tmp, "--aspect", "9:16", "--mode", "music-amv", "--json"],
      { encoding: "utf-8" }
    );
    const initData = JSON.parse(initOut);
    assert.equal(initData.status, "OK");
    assert.equal(initData.project.creative_mode, "music-amv");
    assert.ok(fs.existsSync(path.join(tmp, "project.json")));
    assert.ok(fs.existsSync(path.join(tmp, "scene.kine.tmpl")));
    assert.ok(fs.existsSync(path.join(tmp, "scene.resolved.kine")));
    assert.ok(fs.existsSync(path.join(tmp, "assets", "hero_placeholder.png")));

    started = await startStudioServer(tmp, { port: 0 });
    const homeRes = await fetch(`${started.url}/`);
    assert.equal(homeRes.status, 200);
    const homeHtml = await homeRes.text();
    assert.ok(homeHtml.includes("Export MP4"));
    assert.ok(homeHtml.includes("Slots &amp; Assets"));

    const projRes = await fetch(`${started.url}/api/project`);
    const projJson = await projRes.json();
    assert.equal(projJson.project.creative_mode, "music-amv");

    const patchRes = await fetch(`${started.url}/api/project`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slotUpdate: { id: "headline", value: "AMV DROP" } }),
    });
    const patched = await patchRes.json();
    assert.equal(patched.project.slots.find((s) => s.id === "headline").value, "AMV DROP");
    const resolvedTxt = fs.readFileSync(path.join(tmp, "scene.resolved.kine"), "utf-8");
    assert.ok(resolvedTxt.includes('txt="AMV DROP"'));

    // Reject SVG uploads cleanly (PIL does not rasterize SVG)
    const svgRes = await fetch(`${started.url}/api/slots/hero_photo/upload`, {
      method: "POST",
      headers: { "Content-Type": "image/svg+xml", "X-Filename": "bad.svg" },
      body: "<svg xmlns='http://www.w3.org/2000/svg'/>",
    });
    assert.equal(svgRes.status, 400);

    // Accept real PNG upload
    const upRes = await fetch(`${started.url}/api/slots/hero_photo/upload`, {
      method: "POST",
      headers: { "Content-Type": "image/png", "X-Filename": "custom_cover.png" },
      body: createPlaceholderPng(64, 64),
    });
    const upJson = await upRes.json();
    assert.equal(upRes.status, 200);
    assert.equal(upJson.ok, true);
    assert.ok(upJson.relPath.startsWith("assets/hero_photo_"));
    assert.ok(fs.existsSync(path.join(tmp, upJson.relPath)));

    const expRes = await fetch(`${started.url}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quality: "master", fps: 60, postProcess: "clean-frame", dryRun: true }),
    });
    const expJson = await expRes.json();
    assert.equal(expJson.dry_run, true);
    assert.equal(expJson.quality, "master");
    assert.equal(expJson.fps, 60);
    assert.equal(expJson.ok, true);
    assert.ok(!expJson.command.includes("--fps"), "KINE export must not pass invalid --fps CLI flag");
  } finally {
    if (started?.server) {
      await new Promise((resolve) => started.server.close(resolve));
    }
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
