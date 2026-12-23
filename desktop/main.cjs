const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

let serverProcess = null;
let mainWindow = null;

function resourcePath(...parts) {
  if (app.isPackaged) return path.join(process.resourcesPath, ...parts);
  return path.join(__dirname, "..", ...parts);
}

function engineBinary() {
  const name = process.platform === "win32" ? "qingdan-engine.exe" : "qingdan-engine";
  const candidates = [
    resourcePath("engine", name),
    path.join(__dirname, "..", "dist-engine", "qingdan-engine", name),
  ];
  return candidates.find((candidate) => fs.existsSync(candidate)) || "";
}

function standaloneDir() {
  if (app.isPackaged) return resourcePath("standalone");
  return path.join(__dirname, "..", ".next", "standalone");
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
    server.on("error", reject);
  });
}

function waitFor(url) {
  return new Promise((resolve, reject) => {
    const attempt = (left) => {
      const request = http.get(url, (response) => {
        response.resume();
        if (response.statusCode && response.statusCode < 500) resolve();
        else if (left <= 0) reject(new Error("计价服务没有启动"));
        else setTimeout(() => attempt(left - 1), 250);
      });
      request.on("error", () => {
        if (left <= 0) reject(new Error("计价服务没有启动"));
        else setTimeout(() => attempt(left - 1), 250);
      });
    };
    attempt(80);
  });
}

async function startServer() {
  const standalone = standaloneDir();
  const serverJs = path.join(standalone, "server.js");
  if (!fs.existsSync(serverJs)) {
    throw new Error("缺少计价服务文件");
  }
  const port = await freePort();
  const engine = engineBinary();
  const dataDir = path.join(app.getPath("userData"), "sessions");
  fs.mkdirSync(dataDir, { recursive: true });
  serverProcess = spawn(process.execPath, [serverJs], {
    cwd: standalone,
    env: {
      ...process.env,
      ELECTRON_RUN_AS_NODE: "1",
      PORT: String(port),
      HOSTNAME: "127.0.0.1",
      QINGDAN_DATA_DIR: dataDir,
      ...(engine ? { QINGDAN_ENGINE: engine } : {}),
    },
    stdio: "ignore",
    windowsHide: true,
  });
  serverProcess.on("exit", (code) => {
    if (code && mainWindow) {
      dialog.showErrorBox("清单计价", "计价服务已退出");
    }
  });
  const url = `http://127.0.0.1:${port}`;
  await waitFor(url);
  return url;
}

async function createWindow() {
  const url = await startServer();
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    title: "清单计价",
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow.webContents.session.on("will-download", (_event, item) => {
    item.setSaveDialogOptions({
      defaultPath: path.join(app.getPath("downloads"), item.getFilename()),
    });
  });
  await mainWindow.loadURL(url);
}

function stopServer() {
  if (serverProcess && !serverProcess.killed) {
    serverProcess.kill();
  }
  serverProcess = null;
}

const locked = app.requestSingleInstanceLock();
if (!locked) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
  app.whenReady().then(createWindow).catch((error) => {
    dialog.showErrorBox("清单计价", error instanceof Error ? error.message : "启动失败");
    app.quit();
  });
  app.on("window-all-closed", () => {
    stopServer();
    app.quit();
  });
  app.on("before-quit", stopServer);
}
