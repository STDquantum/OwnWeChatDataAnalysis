const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const { pathToFileURL } = require("url");

const desktopRoot = path.resolve(__dirname, "..");
const repoRoot = path.resolve(desktopRoot, "..");
const packageJson = JSON.parse(fs.readFileSync(path.join(desktopRoot, "package.json"), "utf8"));

test("desktop package excludes the retired Koffi/WCDB sidecar runtime and updater", () => {
  assert.equal(packageJson.dependencies.koffi, undefined);
  assert.equal(packageJson.dependencies["electron-updater"], undefined);
  const nodeModulesRule = packageJson.build.files.find(
    (item) => item && typeof item === "object" && item.from === "node_modules"
  );
  assert.equal(nodeModulesRule, undefined);
  assert.equal(packageJson.build.asarUnpack, undefined);
  assert.equal(fs.existsSync(path.join(desktopRoot, "src", "wcdb-sidecar.cjs")), false);
});

test("desktop package keeps Electron run-as-node enabled for the SNS WASM helper", () => {
  assert.equal(packageJson.build.electronFuses?.runAsNode, true);
});

test("development launcher owns the Electron process tree directly", () => {
  const source = fs.readFileSync(path.join(desktopRoot, "scripts", "dev.cjs"), "utf8");
  assert.match(source, /const electronCommand = require\("electron"\);/);
  assert.match(source, /shell: options\.shell \?\? \(process\.platform === "win32"\)/);
  assert.match(source, /windowsHide: false/);
  assert.doesNotMatch(source, /detached: true/);
  assert.doesNotMatch(source, /const electronCommand = "electron";/);
});

test("desktop package ships the platform ffmpeg binary and license", () => {
  const resource = packageJson.build.extraResources.find(
    (item) => item && item.from === "node_modules/ffmpeg-static"
  );
  assert.ok(resource);
  assert.equal(resource.to, "ffmpeg");
  assert.ok(resource.filter.includes("ffmpeg"));
  assert.ok(resource.filter.includes("ffmpeg.exe"));
  assert.ok(resource.filter.includes("LICENSE"));
});

test("macOS image scanning sources and bundled helper are present", () => {
  const nativeRoot = path.join(repoRoot, "src", "wechat_decrypt_tool", "native", "macos");
  const required = [
    path.join(nativeRoot, "universal", "libwx_key.dylib"),
    path.join(nativeRoot, "universal", "image_scan_helper"),
    path.join(nativeRoot, "source", "image_scan_helper.c"),
    path.join(nativeRoot, "source", "image_scan_entitlements.plist"),
    path.join(nativeRoot, "WEFLOW_LICENSE.txt"),
  ];
  for (const resource of required) assert.ok(fs.existsSync(resource), resource);
  for (const retiredResource of [
    path.join(nativeRoot, "arm64", "libwcdb_api.dylib"),
    path.join(nativeRoot, "universal", "libWCDB.dylib"),
  ]) {
    assert.equal(fs.existsSync(retiredResource), false, retiredResource);
  }
  fs.accessSync(path.join(nativeRoot, "universal", "image_scan_helper"), fs.constants.X_OK);
});

test("macOS image helper manifest locks source inputs and the tracked artifact", () => {
  const manifest = JSON.parse(
    fs.readFileSync(path.join(desktopRoot, "scripts", "macos-image-helper-manifest.json"), "utf8")
  );
  const digest = (filePath, { normalizeText = false } = {}) => {
    const raw = fs.readFileSync(filePath);
    const content = normalizeText
      ? Buffer.from(raw.toString("utf8").replace(/\r\n/g, "\n"), "utf8")
      : raw;
    return crypto.createHash("sha256").update(content).digest("hex");
  };

  assert.equal(manifest.schemaVersion, 1);
  assert.equal(manifest.deploymentTarget, "15.0");
  assert.deepEqual(manifest.architectures, ["arm64", "x86_64"]);
  for (const entry of manifest.inputs) {
    const filePath = path.join(repoRoot, entry.path);
    assert.ok(fs.existsSync(filePath), filePath);
    assert.equal(digest(filePath, { normalizeText: true }), entry.sha256, entry.path);
  }
  const artifactPath = path.join(repoRoot, manifest.artifact.path);
  assert.ok(fs.existsSync(artifactPath), artifactPath);
  assert.equal(digest(artifactPath), manifest.artifact.sha256, manifest.artifact.path);
});

test("package config does not reference retired signing or private-PKI tooling", () => {
  assert.equal(packageJson.build.beforePack, undefined);
  assert.equal(packageJson.build.afterPack, undefined);
  assert.equal(packageJson.build.afterSign, undefined);
  assert.equal(packageJson.build.win?.forceCodeSigning, undefined);
  assert.equal(packageJson.build.win?.signtoolOptions, undefined);
  assert.equal(packageJson.build.win?.signExts, undefined);
  assert.equal(packageJson.build.mac?.hardenedRuntime, undefined);
  assert.equal(packageJson.build.mac?.entitlements, undefined);
  assert.equal(packageJson.build.mac?.sign, undefined);
  assert.equal(packageJson.build.publish, undefined);
  const signingResource = packageJson.build.extraResources.find(
    (item) => item && item.from === "resources/signing"
  );
  assert.equal(signingResource, undefined);
  for (const retiredScript of [
    "windows-private-pki-sign.cjs",
    "sign-macos.cjs",
    "after-pack.cjs",
    "after-sign.cjs",
    "native-core-before-pack.cjs",
  ]) {
    assert.equal(fs.existsSync(path.join(desktopRoot, "scripts", retiredScript)), false);
  }
});

test("macOS native window controls reserve the sidebar title-bar area", () => {
  const preload = fs.readFileSync(path.join(desktopRoot, "src", "preload.cjs"), "utf8");
  const main = fs.readFileSync(path.join(desktopRoot, "src", "main.cjs"), "utf8");
  const sidebar = fs.readFileSync(path.join(repoRoot, "frontend", "components", "SidebarRail.vue"), "utf8");

  assert.match(preload, /platform:\s*process\.platform/);
  assert.match(main, /titleBarStyle:\s*"hiddenInset"/);
  assert.match(main, /trafficLightPosition/);
  assert.match(sidebar, /isMacosDesktop/);
  assert.match(sidebar, /macos-sidebar-titlebar-spacer/);
  assert.match(sidebar, /--desktop-titlebar-height/);
});

test("frontend joins copied output paths using the native path style", async () => {
  const modulePath = path.join(repoRoot, "frontend", "lib", "native-path.js");
  const { joinNativePath } = await import(pathToFileURL(modulePath).href);

  assert.equal(joinNativePath("/Users/demo/output/", "wxid_demo"), "/Users/demo/output/wxid_demo");
  assert.equal(joinNativePath("D:\\wechat\\output\\", "wxid_demo"), "D:\\wechat\\output\\wxid_demo");
  assert.equal(joinNativePath("\\\\server\\share\\output", "wxid_demo"), "\\\\server\\share\\output\\wxid_demo");
});
