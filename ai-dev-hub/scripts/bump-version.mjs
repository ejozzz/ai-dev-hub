#!/usr/bin/env node
/**
 * One-command version bump for AI Dev Hub.
 *
 * Keeps the version in package.json and src-tauri/tauri.conf.json in sync (the
 * installer filename is derived from the version, so the two MUST match), then
 * updates CHANGELOG.md, commits, and creates a git tag.
 *
 * Usage:
 *   node scripts/bump-version.mjs <patch|minor|major|x.y.z> [-m "notes"]
 *
 * Prefer the npm aliases:
 *   npm run release:patch
 *   npm run release:minor
 *   npm run release:major
 *
 * After it finishes, build the installer with:  npm run tauri:build
 * The installer lands at src-tauri/target/release/bundle/nsis/AI Dev Hub_<ver>_x64-setup.exe
 *
 * Flags:
 *   -m, --message   One-line summary added under the new changelog heading.
 *   --no-git        Edit files + changelog only; skip commit and tag.
 */

import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execSync } from "node:child_process";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const PKG = join(ROOT, "package.json");
const TAURI = join(ROOT, "src-tauri", "tauri.conf.json");
const CHANGELOG = join(ROOT, "CHANGELOG.md");

function fail(msg) {
  console.error(`\x1b[31merror:\x1b[0m ${msg}`);
  process.exit(1);
}

// ---- parse args ----
const argv = process.argv.slice(2);
let bump = null;
let message = "";
let doGit = true;
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === "-m" || a === "--message") {
    message = argv[++i] ?? "";
  } else if (a === "--no-git") {
    doGit = false;
  } else if (!bump) {
    bump = a;
  }
}
if (!bump) {
  fail("missing bump argument. Use: patch | minor | major | an explicit x.y.z");
}

// ---- read + validate current version ----
const pkg = JSON.parse(readFileSync(PKG, "utf8"));
const tauri = JSON.parse(readFileSync(TAURI, "utf8"));
const current = pkg.version;

const SEMVER = /^(\d+)\.(\d+)\.(\d+)$/;
if (!SEMVER.test(current)) fail(`package.json version "${current}" is not x.y.z`);
if (pkg.version !== tauri.version) {
  fail(
    `version drift: package.json=${pkg.version} but tauri.conf.json=${tauri.version}. ` +
      `Fix them to match before bumping.`
  );
}

// ---- compute next version ----
let next;
if (SEMVER.test(bump)) {
  next = bump; // explicit version
} else {
  const [, maj, min, pat] = current.match(SEMVER).map(Number);
  if (bump === "major") next = `${maj + 1}.0.0`;
  else if (bump === "minor") next = `${maj}.${min + 1}.0`;
  else if (bump === "patch") next = `${maj}.${min}.${pat + 1}`;
  else fail(`unknown bump "${bump}". Use patch | minor | major | x.y.z`);
}
if (next === current) fail(`target version ${next} equals current version`);

// ---- write both version files (preserve formatting: 2-space indent + trailing nl) ----
pkg.version = next;
tauri.version = next;
writeFileSync(PKG, JSON.stringify(pkg, null, 2) + "\n");
writeFileSync(TAURI, JSON.stringify(tauri, null, 2) + "\n");

// ---- prepend changelog entry ----
const today = new Date().toISOString().slice(0, 10);
const header = `## [${next}] - ${today}`;
const body = message.trim() ? `\n${message.trim()}\n` : "\n_No notes provided._\n";
const entry = `${header}\n${body}`;

if (existsSync(CHANGELOG)) {
  const existing = readFileSync(CHANGELOG, "utf8");
  // insert the new entry just after the top title block (first blank line after "# ")
  const marker = existing.indexOf("\n## ");
  if (marker === -1) {
    writeFileSync(CHANGELOG, existing.trimEnd() + "\n\n" + entry + "\n");
  } else {
    writeFileSync(
      CHANGELOG,
      existing.slice(0, marker + 1) + "\n" + entry + "\n" + existing.slice(marker + 1)
    );
  }
} else {
  writeFileSync(
    CHANGELOG,
    `# Changelog\n\nAll notable changes to AI Dev Hub are documented here.\n\n${entry}\n`
  );
}

console.log(`\x1b[32mbumped\x1b[0m ${current} -> ${next}`);
console.log(`  package.json       : ${next}`);
console.log(`  tauri.conf.json    : ${next}`);
console.log(`  CHANGELOG.md       : added "${header}"`);

// ---- git commit + tag ----
if (doGit) {
  try {
    const run = (cmd) => execSync(cmd, { cwd: ROOT, stdio: "pipe" }).toString().trim();
    run(`git add package.json src-tauri/tauri.conf.json CHANGELOG.md`);
    run(`git commit -m "chore(release): v${next}"`);
    run(`git tag -a v${next} -m "v${next}"`);
    console.log(`\x1b[32mcommitted\x1b[0m and tagged v${next} (local only, not pushed)`);
  } catch (e) {
    console.error(
      `\x1b[33mwarning:\x1b[0m files were bumped but git commit/tag failed:\n` +
        (e.stderr?.toString() || e.message)
    );
    console.error(`Resolve manually, or re-run with --no-git and commit yourself.`);
    process.exit(1);
  }
}

console.log(`\nNext: npm run tauri:build  ->  "AI Dev Hub_${next}_x64-setup.exe"`);
