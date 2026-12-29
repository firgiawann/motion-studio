import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";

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

test("motion-studio CLI doctor --json inspects environment cleanly", () => {
  const out = execFileSync(process.execPath, [CLI, "doctor", "--json"], { encoding: "utf-8" });
  const data = JSON.parse(out);
  assert.ok(data.node.startsWith("v"));
  assert.ok("binaries" in data);
  assert.ok("pythonPackages" in data);
  assert.ok(Array.isArray(data.missing));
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
