const test = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const { once } = require("node:events");
const { resolveBackend } = require("../scripts/dev.cjs");

test("桌面脚本仅复用健康的本项目后端", async (t) => {
  let service = "other";
  const server = http.createServer((req, res) => {
    res.statusCode = req.url === "/api/health" ? 200 : 404;
    res.end(JSON.stringify({ service, status: "healthy" }));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const { port } = server.address();
  await assert.rejects(resolveBackend(port, true), /未检测到可复用/);
  service = "微信解密工具";
  assert.deepEqual(await resolveBackend(port, true), { port, reuse: true });
  await assert.rejects(resolveBackend(port, false), /已被占用/);
  server.close();
  await once(server, "close");
  assert.deepEqual(await resolveBackend(port, true), { port, reuse: false });
});
