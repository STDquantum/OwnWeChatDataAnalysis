const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const repoRoot = path.resolve(__dirname, "..", "..");
const entry = path.join(repoRoot, "src", "wechat_decrypt_tool", "backend_entry.py");

const distDir = path.join(repoRoot, "desktop", "resources", "backend");
const workDir = path.join(repoRoot, "desktop", "build", "pyinstaller");
const specDir = path.join(repoRoot, "desktop", "build", "pyinstaller-spec");
const nativeDir = path.join(repoRoot, "src", "wechat_decrypt_tool", "native");
const runtimeNativeDir = path.join(repoRoot, "desktop", "build", "native-runtime");

// Legacy native-core broker/client and the old WCDB sidecar ABI are not part
// of the clean-room backend. Keep the runtime-native helper tree (SNS WASM
// keystream, image helper, bundled VC++ runtime) but never stage those.
const LEGACY_RUNTIME_FILE_NAMES = new Set([
  "wechatdb_client.dll",
  "wechatdb_broker.exe",
  "libwechatdb_client.dylib",
  "wechatdb_broker",
  "wechatdb_native_build.json",
  "wcdb_api.dll",
  "WCDB.dll",
  "libwcdb_api.dylib",
  "libWCDB.dylib",
]);

function prepareRuntimeNativeDir(sourceDir, destinationDir) {
  fs.rmSync(destinationDir, { recursive: true, force: true });
  fs.mkdirSync(destinationDir, { recursive: true });
  fs.cpSync(sourceDir, destinationDir, {
    recursive: true,
    force: true,
    filter(sourcePath) {
      const relative = path.relative(sourceDir, sourcePath);
      if (!relative) return true;
      const normalizedRelative = relative.split(path.sep).join("/");
      if (normalizedRelative === "macos/db-key" || normalizedRelative.startsWith("macos/db-key/")) {
        return false;
      }
      const name = path.basename(relative);
      const pathSegments = normalizedRelative.split("/");
      if (pathSegments.includes("__pycache__") || name.endsWith(".pyc")) {
        return false;
      }
      return !LEGACY_RUNTIME_FILE_NAMES.has(name);
    },
  });
}

function validateRuntimeNativeHelpers(destinationDir) {
  for (const name of [
    "weflow_wasm_keystream.js",
    "wasm_video_decode.js",
    "wasm_video_decode.wasm",
    "sns_image_fixture.json",
  ]) {
    const resource = path.join(destinationDir, "weflow_wasm", name);
    if (!fs.existsSync(resource) || !fs.statSync(resource).isFile()) {
      throw new Error(`Missing SNS WASM runtime resource: ${resource}`);
    }
  }
}

function runPackagedOpenccSmoke(packagedBackend, env = process.env) {
  const smokeDir = fs.mkdtempSync(path.join(os.tmpdir(), "wda-opencc-smoke-"));
  try {
    const smokeEnv = { ...env, PYTHONPATH: "" };
    delete smokeEnv.PYTHONHOME;
    const smoke = spawnSync(packagedBackend, ["--smoke-opencc"], {
      cwd: smokeDir,
      env: smokeEnv,
      encoding: "utf8",
      windowsHide: true,
    });
    if ((smoke.status ?? 1) !== 0) {
      throw new Error(smoke.stderr || smoke.stdout || "Packaged OpenCC smoke test failed.");
    }
    const outputLines = String(smoke.stdout || "").trim().split(/\r?\n/).filter(Boolean);
    let payload;
    try {
      payload = JSON.parse(outputLines.at(-1) || "");
    } catch {
      throw new Error(`Packaged OpenCC smoke test returned invalid JSON: ${smoke.stdout || "<empty>"}`);
    }
    const expected = {
      "繁體中文": "繁体中文",
      "軟體與資料庫": "软体与资料库",
    };
    if (!payload.frozen || JSON.stringify(payload.results) !== JSON.stringify(expected)) {
      throw new Error(`Packaged OpenCC smoke test returned an unexpected result: ${JSON.stringify(payload)}`);
    }
    console.log(`Packaged OpenCC smoke test passed: ${JSON.stringify(payload)}`);
  } finally {
    fs.rmSync(smokeDir, { recursive: true, force: true });
  }
}

function runPackagedWatchfilesSmoke(packagedBackend, env = process.env) {
  const smokeDir = fs.mkdtempSync(path.join(os.tmpdir(), "wda-watchfiles-smoke-"));
  try {
    const smokeEnv = { ...env, PYTHONPATH: "" };
    delete smokeEnv.PYTHONHOME;
    const smoke = spawnSync(packagedBackend, ["--smoke-watchfiles"], {
      cwd: smokeDir,
      env: smokeEnv,
      encoding: "utf8",
      windowsHide: true,
    });
    if ((smoke.status ?? 1) !== 0) {
      throw new Error(smoke.stderr || smoke.stdout || "Packaged watchfiles smoke test failed.");
    }
    const outputLines = String(smoke.stdout || "").trim().split(/\r?\n/).filter(Boolean);
    let payload;
    try {
      payload = JSON.parse(outputLines.at(-1) || "");
    } catch {
      throw new Error(`Packaged watchfiles smoke test returned invalid JSON: ${smoke.stdout || "<empty>"}`);
    }
    if (!payload.frozen || !payload.version || !payload.nativeModule) {
      throw new Error(
        `Packaged watchfiles smoke test returned an unexpected result: ${JSON.stringify(payload)}`
      );
    }
    console.log(`Packaged watchfiles smoke test passed: ${JSON.stringify(payload)}`);
  } finally {
    fs.rmSync(smokeDir, { recursive: true, force: true });
  }
}

function parseVersionTuple(rawVersion) {
  const nums = String(rawVersion || "")
    .split(/[^\d]+/)
    .map((x) => Number.parseInt(x, 10))
    .filter((n) => Number.isInteger(n) && n >= 0);
  while (nums.length < 4) nums.push(0);
  return nums.slice(0, 4);
}

function buildVersionInfoText(versionTuple, versionDot) {
  const [a, b, c, d] = versionTuple;
  return `# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(${a}, ${b}, ${c}, ${d}),
    prodvers=(${a}, ${b}, ${c}, ${d}),
    mask=0x3f,
    flags=0x0,
    OS=0x4,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
    ),
  kids=[
    StringFileInfo([
      StringTable(
        '080404B0',
        [StringStruct('CompanyName', 'LifeArchiveProject'),
        StringStruct('FileDescription', 'WeChatDataAnalysis Backend'),
        StringStruct('FileVersion', '${versionDot}'),
        StringStruct('InternalName', 'wechat-backend'),
        StringStruct('LegalCopyright', 'LifeArchiveProject'),
        StringStruct('OriginalFilename', 'wechat-backend.exe'),
        StringStruct('ProductName', 'WeChatDataAnalysis'),
        StringStruct('ProductVersion', '${versionDot}')])
      ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
`;
}

function pyInstallerAddData(sourcePath, targetPath) {
  return `${sourcePath}${path.delimiter}${targetPath}`;
}

function main() {
  fs.mkdirSync(distDir, { recursive: true });
  fs.mkdirSync(workDir, { recursive: true });
  fs.mkdirSync(specDir, { recursive: true });

  prepareRuntimeNativeDir(nativeDir, runtimeNativeDir);
  validateRuntimeNativeHelpers(runtimeNativeDir);

  const desktopPackageJsonPath = path.join(repoRoot, "desktop", "package.json");
  let desktopVersion = "1.3.0";
  try {
    const pkg = JSON.parse(fs.readFileSync(desktopPackageJsonPath, { encoding: "utf8" }));
    const v = String(pkg?.version || "").trim();
    if (v) desktopVersion = v;
  } catch {}
  const versionTuple = parseVersionTuple(desktopVersion);
  const versionDot = versionTuple.join(".");
  const versionFilePath = path.join(workDir, "wechat-data-analysis-version.txt");
  if (process.platform === "win32") {
    fs.writeFileSync(versionFilePath, buildVersionInfoText(versionTuple, versionDot), { encoding: "utf8" });
  }

  const resourcesDir = path.join(repoRoot, "src", "wechat_decrypt_tool", "resources");
  const args = [
    "run",
    "pyinstaller",
    "--noconfirm",
    "--clean",
    "--name",
    "wechat-backend",
    "--onefile",
    "--distpath",
    distDir,
    "--workpath",
    workDir,
    "--specpath",
    specDir,
    "--add-data",
    pyInstallerAddData(runtimeNativeDir, "wechat_decrypt_tool/native"),
    "--collect-all",
    "faster_whisper",
    "--collect-all",
    "ctranslate2",
    "--collect-all",
    "av",
    "--collect-all",
    "opencc",
    "--collect-all",
    "sherpa_onnx",
    "--add-data",
    pyInstallerAddData(path.join(resourcesDir, "chat.css"), "wechat_decrypt_tool/resources"),
    "--add-data",
    pyInstallerAddData(path.join(resourcesDir, "sns.css"), "wechat_decrypt_tool/resources"),
    "--add-data",
    pyInstallerAddData(path.join(resourcesDir, "voice_models.json"), "wechat_decrypt_tool/resources"),
    "--add-data",
    pyInstallerAddData(path.join(resourcesDir, "qwen_gpu_runtime.json"), "wechat_decrypt_tool/resources"),
    "--collect-all",
    "watchfiles",
    entry,
  ];

  // CUDA/PyTorch 体积较大，仅在明确构建 Qwen GPU 版本时收集。
  if (process.argv.includes("--qwen-gpu")) {
    args.splice(args.length - 1, 0, "--collect-all", "torch", "--collect-all", "transformers");
  } else {
    args.splice(args.length - 1, 0, "--exclude-module", "torch", "--exclude-module", "transformers");
  }
  // 下载后的推理库会动态导入标准库，冻结分析无法从排除的 Torch 源码推导这些依赖。
  if (process.platform === "win32") {
    const stdlib = spawnSync("uv", ["run", "--no-sync", "python", path.join(repoRoot, "tools/qwen_runtime_stdlib.py")], { cwd: repoRoot, encoding: "utf8", windowsHide: true });
    if (stdlib.status !== 0) throw new Error(`Qwen runtime standard library discovery failed: ${stdlib.stderr}`);
    for (const moduleName of JSON.parse(stdlib.stdout)) args.splice(args.length - 1, 0, "--hidden-import", moduleName);
  }

  if (process.platform === "win32") {
    args.splice(
      args.length - 1,
      0,
      "--version-file",
      versionFilePath,
      "--hidden-import",
      "wechat_decrypt_tool.key_v4",
      "--hidden-import",
      "yara"
    );
  }

  const result = spawnSync("uv", args, { cwd: repoRoot, stdio: "inherit" });
  if ((result.status ?? 1) !== 0) {
    process.exit(result.status ?? 1);
  }

  const packagedBackend = path.join(
    distDir,
    process.platform === "win32" ? "wechat-backend.exe" : "wechat-backend"
  );
  runPackagedOpenccSmoke(packagedBackend);
  runPackagedWatchfilesSmoke(packagedBackend);

  // Keep native helpers outside the onefile extraction directory so they have
  // stable paths at runtime (image helper DLL, bundled VC++ runtime, WASM).
  const packagedNativeDir = path.join(distDir, "native");
  fs.rmSync(packagedNativeDir, { recursive: true, force: true });
  fs.cpSync(runtimeNativeDir, packagedNativeDir, { recursive: true, force: true });

  // Drop stale copies that let the packaged backend write into a signed bundle.
  fs.rmSync(path.join(distDir, "pyproject.toml"), { force: true });
}

module.exports = {
  prepareRuntimeNativeDir,
  validateRuntimeNativeHelpers,
  runPackagedOpenccSmoke,
  runPackagedWatchfilesSmoke,
};

if (require.main === module) {
  try {
    main();
  } catch (error) {
    console.error(error?.message || error);
    process.exit(1);
  }
}
