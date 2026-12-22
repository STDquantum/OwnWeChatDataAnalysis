"use strict";

const fs = require("node:fs");
const path = require("node:path");

const repoRoot = path.resolve(__dirname, "..");
const stableVersionPattern = /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$/;
const projectFiles = {
  pyproject: path.join(repoRoot, "pyproject.toml"),
  pythonPackage: path.join(repoRoot, "src", "wechat_decrypt_tool", "__init__.py"),
  uvLock: path.join(repoRoot, "uv.lock"),
};

function validateVersion(version) {
  if (typeof version !== "string" || !stableVersionPattern.test(version)) {
    throw new Error(`Expected a stable semantic version without a leading "v", got: ${version}`);
  }
}

function replaceOnce(source, pattern, replacement, label) {
  const matches = [...source.matchAll(pattern)];
  if (matches.length !== 1) {
    throw new Error(`${label}: expected exactly one version field, found ${matches.length}`);
  }
  return source.replace(pattern, replacement);
}

function updatePyproject(source, version) {
  const lines = source.split(/(?<=\n)/);
  const projectStart = lines.findIndex((line) => /^\[project\][ \t]*\r?\n?$/.test(line));
  if (projectStart === -1) throw new Error("pyproject.toml: [project] table not found");
  let versionLine = -1;
  for (let i = projectStart + 1; i < lines.length; i += 1) {
    if (/^\s*\[/.test(lines[i])) break;
    if (/^version[ \t]*=/.test(lines[i])) {
      if (versionLine !== -1) throw new Error("pyproject.toml: multiple [project].version fields");
      versionLine = i;
    }
  }
  if (versionLine === -1) throw new Error("pyproject.toml: [project].version field not found");
  lines[versionLine] = replaceOnce(
    lines[versionLine],
    /^version([ \t]*=[ \t]*)"[^"\r\n]*"/g,
    (_, separator) => `version${separator}"${version}"`,
    "pyproject.toml: [project].version"
  );
  return lines.join("");
}

function updateUvLock(source, version) {
  const blocks = source.split(/(?=^\[\[package\]\][ \t]*\r?$)/m);
  const projectBlocks = blocks.filter((block) => /^name = "wechat-decrypt-tool"[ \t]*\r?$/m.test(block));
  if (projectBlocks.length !== 1) {
    throw new Error(`uv.lock: expected one wechat-decrypt-tool package block, found ${projectBlocks.length}`);
  }
  const current = projectBlocks[0];
  const updated = replaceOnce(
    current,
    /^version = "[^"\r\n]*"([ \t]*\r?)$/gm,
    (_, ending) => `version = "${version}"${ending}`,
    "uv.lock: wechat-decrypt-tool package version"
  );
  return blocks.map((block) => (block === current ? updated : block)).join("");
}

function updatePythonPackage(source, version) {
  return replaceOnce(
    source,
    /^__version__ = "[^"\r\n]*"([ \t]*\r?)$/gm,
    (_, ending) => `__version__ = "${version}"${ending}`,
    "src/wechat_decrypt_tool/__init__.py: __version__"
  );
}

function renderVersionUpdates(files, version) {
  validateVersion(version);
  return {
    pyproject: updatePyproject(files.pyproject, version),
    pythonPackage: updatePythonPackage(files.pythonPackage, version),
    uvLock: updateUvLock(files.uvLock, version),
  };
}

function main() {
  const version = process.argv[2];
  validateVersion(version);
  const originals = Object.fromEntries(
    Object.entries(projectFiles).map(([key, file]) => [key, fs.readFileSync(file, "utf8")])
  );
  const updated = renderVersionUpdates(originals, version);
  for (const [key, file] of Object.entries(projectFiles)) {
    if (updated[key] !== originals[key]) fs.writeFileSync(file, updated[key], "utf8");
  }
  console.log(`Python project version: ${version}`);
}

if (require.main === module) {
  try {
    main();
  } catch (error) {
    console.error(error.message ?? error);
    process.exitCode = 1;
  }
}

module.exports = { renderVersionUpdates, validateVersion };
