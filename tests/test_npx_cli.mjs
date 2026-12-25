import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";

const CLI = path.resolve("bin/motion-studio.mjs");

test("motion-studio CLI list --json returns 5 skills and 120 presets", () => {
  const out = execFileSync(process.execPath, [CLI, "list", "--json"], { encoding: "utf-8" });
  const data = JSON.parse(out);
  assert.equal(data.name, "motion-studio");
  assert.equal(data.skills.length, 5);
  assert.ok(data.presets.total >= 120);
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
    assert.equal(dry.installed_skills.length, 5);
    assert.equal(fs.readdirSync(tmp).length, 0);

    const realOut = execFileSync(
      process.execPath,
      [CLI, "install", "--target", "custom", "--dir", tmp, "--skills", "motion-director,motion-craft", "--yes", "--json"],
      { encoding: "utf-8" }
    );
    const real = JSON.parse(realOut);
    assert.equal(real.status, "OK");
    assert.equal(real.installed_skills.length, 2);
    assert.ok(fs.existsSync(path.join(tmp, "motion-director", "SKILL.md")));
    assert.ok(fs.existsSync(path.join(tmp, "motion-director", "references", "field-lessons.md")));
    assert.ok(fs.existsSync(path.join(tmp, "motion-craft", "SKILL.md")));
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
