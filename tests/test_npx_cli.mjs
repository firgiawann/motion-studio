import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";

import { startStudioServer } from "../bin/studio-server.mjs";

const CLI = path.resolve("bin/motion-studio.mjs");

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

test("motion-studio init & Localhost Studio Workbench serve live preview, replaceable slots, and export dry-run", async () => {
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
    assert.ok(fs.existsSync(path.join(tmp, "preview.html")));
    assert.ok(fs.existsSync(path.join(tmp, "assets", "hero_placeholder.svg")));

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

    const upRes = await fetch(`${started.url}/api/slots/hero_photo/upload`, {
      method: "POST",
      headers: { "Content-Type": "image/svg+xml", "X-Filename": "custom_cover.svg" },
      body: "<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'/>",
    });
    const upJson = await upRes.json();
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
  } finally {
    if (started?.server) {
      await new Promise((resolve) => started.server.close(resolve));
    }
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
