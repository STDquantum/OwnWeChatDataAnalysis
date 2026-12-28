const path = require("node:path");
const { WebContentsView } = require("electron");

// Keep the local view across navigations, including Nuxt's early dev-server page.
function attachStartupView(win, log) {
  const view = new WebContentsView({ webPreferences: { sandbox: true, contextIsolation: true } });
  const contents = view.webContents;
  const page = win.webContents;
  // Keep the underlying chat page painting while the loading view covers it.
  page.setBackgroundThrottling(false);
  view.setBackgroundColor("#f4f9f7");
  win.contentView.addChildView(view);
  const resize = () => {
    const [width, height] = win.getContentSize();
    view.setBounds({ x: 0, y: 0, width, height });
  };
  resize();
  win.on("resize", resize);

  let closed = false;
  let loaded = false;
  let label = "正在启动本地服务…";
  let percent = 3;
  let ceiling = 29;
  let timer;
  let finishing = false;
  let timeout;
  function detach() {
    if (closed) return;
    closed = true;
    clearTimeout(timeout);
    clearInterval(timer);
    win.off("resize", resize);
    win.off("closed", detach);
    if (!page.isDestroyed()) {
      page.ipc.off("startup:stage", onStage);
      page.setBackgroundThrottling(true);
    }
    if (!win.isDestroyed()) {
      win.contentView.removeChildView(view);
      if (win.isFocused()) page.focus();
    }
    if (!contents.isDestroyed()) contents.close();
    log("[startup] loading view removed");
  }
  function render() {
    if (!loaded || closed) return;
    contents.executeJavaScript(`
      document.querySelector("p").textContent = ${JSON.stringify(label)};
      document.querySelector("strong").textContent = "${percent}%";
      document.querySelector(".track").setAttribute("aria-valuenow", "${percent}");
      document.querySelector(".fill").style.transform = "scaleX(${percent / 100})";
    `).catch(() => {});
  }
  // Estimated progress. Only the renderer can confirm completion.
  function advance(message, minimum, maximum) {
    if (closed || finishing || maximum < ceiling) return;
    label = message;
    ceiling = maximum;
    percent = Math.max(percent, minimum);
    render();
  }
  function finish() {
    if (closed || finishing) return;
    advance("加载完成", 100, 100);
    finishing = true;
    clearInterval(timer);
    clearTimeout(timeout);
    timeout = setTimeout(detach, 220);
  }
  function onStage(event, stage) {
    if (event.senderFrame !== page.mainFrame) return;
    if (stage === "accounts") advance("正在读取本地账号…", 82, 91);
    if (stage === "sessions") advance("正在加载聊天列表…", 92, 99);
    if (stage === "ready") finish();
  }
  page.ipc.on("startup:stage", onStage);
  win.once("closed", detach);
  contents.loadFile(path.join(__dirname, "startup.html")).then(() => {
    if (closed) return;
    loaded = true;
    render();
    timer = setInterval(() => {
      if (percent >= ceiling) return;
      percent += Math.max(1, Math.ceil((ceiling - percent) / 14));
      render();
    }, 140);
    log("[startup] loading view ready");
    if (!win.isVisible()) win.show();
  }).catch((err) => {
    log("[startup] loading view failed: " + err.message);
    detach();
  });
  return {
    backendReady: () => advance("正在加载应用界面…", 30, 81),
    pageLoaded() {
      // Never cover a development error or an older renderer indefinitely.
      if (!closed && !finishing) timeout = setTimeout(detach, 20000);
    },
  };
}

module.exports = { attachStartupView };
