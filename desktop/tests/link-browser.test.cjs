const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { installLinkBrowser } = require("../src/link-browser.cjs");

test("switching browsers takes effect immediately and only delegates web URLs", () => {
  const webContents = new EventEmitter();
  let handle;
  webContents.setWindowOpenHandler = (fn) => { handle = fn; };
  let browser = "internal";
  const opened = [];
  let menu;
  installLinkBrowser({ webContents }, {
    getBrowser: () => browser,
    openExternal: async (url) => opened.push(url),
    Menu: { buildFromTemplate: ([item]) => ({ popup: () => { menu = item; } }) },
    onError: assert.fail,
  });
  const url = "https://example.org/share?id=123#video";
  assert.equal(handle({ url }).action, "allow");
  const child = { webContents: new EventEmitter(), setMenu() {}, isDestroyed: () => false };
  child.webContents.getURL = () => "https://example.org/video";
  webContents.emit("did-create-window", child, { url });
  child.webContents.emit("context-menu");
  menu.click();
  assert.deepEqual(opened, ["https://example.org/video"]);
  assert.equal(handle({ url }).action, "allow");
  browser = "system";
  assert.equal(handle({ url }).action, "deny");
  for (const value of ["file:///tmp/test", "javascript:void(0)", "about:blank", "invalid"]) {
    handle({ url: value });
  }
  browser = "internal";
  assert.equal(handle({ url }).action, "allow");
  assert.deepEqual(opened, ["https://example.org/video", url]);
});
