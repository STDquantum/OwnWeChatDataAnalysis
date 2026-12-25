function webUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : "";
  } catch {
    return "";
  }
}

function installLinkBrowser(win, { getBrowser, openExternal, Menu, onError }) {
  const open = (url) => openExternal(url).catch(onError);
  win.webContents.setWindowOpenHandler(({ url }) => {
    const href = webUrl(url);
    if (href && getBrowser() === "system") {
      void open(href);
      return { action: "deny" };
    }
    return { action: "allow" };
  });

  win.webContents.on("did-create-window", (child, { url }) => {
    const original = webUrl(url);
    if (!original) return;
    const buildMenu = () => Menu.buildFromTemplate([{
      label: "使用系统默认浏览器打开",
      click: () => {
        if (!child.isDestroyed()) void open(webUrl(child.webContents.getURL()) || original);
      },
    }]);
    if (process.platform !== "darwin") child.setMenu(buildMenu());
    child.webContents.on("context-menu", () => buildMenu().popup({ window: child }));
  });
}

module.exports = { installLinkBrowser };
