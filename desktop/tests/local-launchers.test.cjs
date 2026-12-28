const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

test("普通入口复用静态页面，热更新入口单独开启 Nuxt", { skip: process.platform !== "win32" }, (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "desktop launch "));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const normal = "启动桌面版.bat";
  const hot = "启动桌面版（热更新）.bat";
  for (const file of [normal, hot]) {
    fs.copyFileSync(path.resolve(__dirname, "../..", file), path.join(root, file));
  }
  function write(file, content = "") {
    const target = path.join(root, file);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, content);
  }
  write(".venv/Scripts/python.exe");
  write("frontend/.output/public/index.html");
  write("frontend/.output/public/_nuxt/app.js");
  write("desktop/scripts/dev.cjs", 'console.log("mode=" + process.env.WECHAT_TOOL_STATIC_UI)');
  function run(file, args = "") {
    const result = spawnSync("cmd.exe", ["/d", "/c", file, ...args ? [args] : []],
      { cwd: root, encoding: "utf8", windowsHide: true });
    assert.equal(result.status, 0, result.stdout + result.stderr);
    return result.stdout;
  }
  assert.match(run(normal), /mode=1/);
  write("frontend/node_modules/@nuxt/cli/bin/nuxi.mjs", 'console.log("build=" + process.argv[2])');
  assert.match(run(hot), /mode=0/);
  assert.doesNotMatch(run(normal), /build=/);
  assert.match(run(normal, "--build"), /build=generate/);
  fs.unlinkSync(path.join(root, "frontend/.output/public/index.html"));
  assert.match(run(normal), /build=generate/);
});
