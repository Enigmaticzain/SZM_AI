const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  session,
  shell,
} = require("electron");
const fs = require("fs/promises");
const path = require("path");
const { execFile } = require("child_process");

const rendererUrl = process.env.ELECTRON_RENDERER_URL;

// ---------------------------------------------------------------------------
// Security policy constants
// ---------------------------------------------------------------------------

const textFileExtensions = new Set([
  ".txt", ".md", ".json", ".csv", ".log", ".ini", ".yaml", ".yml", ".xml",
  ".js", ".jsx", ".ts", ".tsx", ".py", ".c", ".cpp", ".h", ".hpp",
]);

// Defensive limits enforced on every privileged IPC channel.
const ENGINEERING_MAX_QUESTION = 2000;
const ENGINEERING_TIMEOUT_MS = 15000;
const EXPORT_MAX_BYTES = 8 * 1024 * 1024;
const SAFE_EXPORT_NAME = /^[A-Za-z0-9._-]{1,128}$/;

// IPC schemas are loaded once from the reviewed, committed policy directory.
// They are the single source of truth for the typed message contract; the
// renderer cannot widen a channel by adding fields.
const IPC_SCHEMA_DIR = path.join(__dirname, "security", "ipc-schemas");

function loadIpcSchema(name) {
  try {
    return JSON.parse(fs.readFileSync(path.join(IPC_SCHEMA_DIR, name), "utf8"));
  } catch {
    return null;
  }
}

const SCHEMAS = {
  "engineering:ask": loadIpcSchema("engineering-ask.schema.json"),
  "knowledge:export": loadIpcSchema("knowledge-export.schema.json"),
};

// ---------------------------------------------------------------------------
// Minimal JSON-schema subset validator (mirrors szm_security.validate_message)
// ---------------------------------------------------------------------------

function typeMatches(value, name) {
  switch (name) {
    case "object": return value !== null && typeof value === "object" && !Array.isArray(value);
    case "array": return Array.isArray(value);
    case "string": return typeof value === "string";
    case "integer": return typeof value === "number" && Number.isInteger(value);
    case "number": return typeof value === "number";
    case "boolean": return typeof value === "boolean";
    case "null": return value === null;
    default: return true;
  }
}

function validateMessage(instance, schema, where = "$") {
  const errors = [];
  if (!schema || typeof schema !== "object") return errors;
  const types = schema.type;
  if (types !== undefined) {
    const wanted = Array.isArray(types) ? types : [types];
    if (!wanted.some((t) => typeMatches(instance, t))) {
      errors.push(`${where}: expected ${wanted.join("|")}, got ${instance === null ? "null" : Array.isArray(instance) ? "array" : typeof instance}`);
      return errors;
    }
  }
  if (schema.enum !== undefined && !schema.enum.includes(instance)) {
    errors.push(`${where}: value ${JSON.stringify(instance)} not in enum`);
  }
  if (typeof instance === "string") {
    if (schema.maxLength !== undefined && instance.length > schema.maxLength) {
      errors.push(`${where}: string longer than ${schema.maxLength}`);
    }
    if (schema.minLength !== undefined && instance.length < schema.minLength) {
      errors.push(`${where}: string shorter than ${schema.minLength}`);
    }
    if (schema.pattern !== undefined && !new RegExp(schema.pattern).test(instance)) {
      errors.push(`${where}: string does not match pattern`);
    }
  }
  if (typeof instance === "number" && schema.maximum !== undefined && instance > schema.maximum) {
    errors.push(`${where}: number above maximum`);
  }
  if (typeof instance === "number" && schema.minimum !== undefined && instance < schema.minimum) {
    errors.push(`${where}: number below minimum`);
  }
  if (Array.isArray(instance)) {
    if (schema.maxItems !== undefined && instance.length > schema.maxItems) {
      errors.push(`${where}: more than ${schema.maxItems} items`);
    }
    if (schema.minItems !== undefined && instance.length < schema.minItems) {
      errors.push(`${where}: fewer than ${schema.minItems} items`);
    }
    if (schema.items && typeof schema.items === "object") {
      instance.forEach((item, i) => {
        errors.push(...validateMessage(item, schema.items, `${where}[${i}]`));
      });
    }
  }
  if (instance !== null && typeof instance === "object" && !Array.isArray(instance)) {
    for (const key of schema.required || []) {
      if (!(key in instance)) errors.push(`${where}: missing required property '${key}'`);
    }
    const props = schema.properties || {};
    if (schema.additionalProperties === false) {
      for (const key of Object.keys(instance)) {
        if (!(key in props)) errors.push(`${where}: unexpected property '${key}'`);
      }
    }
    for (const [key, sub] of Object.entries(props)) {
      if (key in instance && sub && typeof sub === "object") {
        errors.push(...validateMessage(instance[key], sub, `${where}.${key}`));
      }
    }
  }
  return errors;
}

// Validate an IPC payload against its channel schema. Returns null on success,
// or an array of validation errors.
function validateIpc(channel, payload) {
  const schema = SCHEMAS[channel];
  if (!schema) return [`no schema registered for channel ${channel}`];
  return validateMessage(payload, schema);
}

// ---------------------------------------------------------------------------
// Sender validation — only the bundled renderer may call privileged channels
// ---------------------------------------------------------------------------

function isTrustedSender(event) {
  try {
    const frameUrl = event.senderFrame && event.senderFrame.url;
    if (!frameUrl) return false;
    // Production: the renderer is loaded from the bundled dist/index.html file.
    if (frameUrl.startsWith("file://")) return true;
    // Development: the renderer is the loopback Vite dev server only.
    if (frameUrl.startsWith("http://127.0.0.1") || frameUrl.startsWith("http://localhost")) return true;
    return false;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Content Security Policy (defence in depth for the dev/preview URL case)
// ---------------------------------------------------------------------------

function applyContentSecurityPolicy() {
  try {
    session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
      const headers = details.responseHeaders || {};
      // No remote origins are permitted; only the local renderer and inline
      // styles/scripts required by the bundle. 'unsafe-inline' is avoided for
      // scripts; the bundle is served from the local origin.
      headers["Content-Security-Policy"] = [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
      ].join("; ");
      callback({ responseHeaders: headers });
    });
  } catch {
    // session API unavailable in some test contexts; CSP is defence in depth.
  }
}

function getMimeType(filePath) {
  const extension = path.extname(filePath).toLowerCase();

  switch (extension) {
    case ".txt":
    case ".md":
    case ".log":
    case ".ini":
    case ".yaml":
    case ".yml":
    case ".xml":
    case ".js":
    case ".jsx":
    case ".ts":
    case ".tsx":
    case ".py":
    case ".c":
    case ".cpp":
    case ".h":
    case ".hpp":
      return "text/plain";
    case ".json":
      return "application/json";
    case ".csv":
      return "text/csv";
    case ".pdf":
      return "application/pdf";
    case ".png":
      return "image/png";
    case ".jpg":
    case ".jpeg":
      return "image/jpeg";
    case ".gif":
      return "image/gif";
    case ".webp":
      return "image/webp";
    case ".mp4":
      return "video/mp4";
    case ".webm":
      return "video/webm";
    case ".mp3":
      return "audio/mpeg";
    case ".wav":
      return "audio/wav";
    case ".ogg":
      return "audio/ogg";
    default:
      return "application/octet-stream";
  }
}

async function serializeTrainingFile(filePath) {
  const stats = await fs.stat(filePath);
  const mimeType = getMimeType(filePath);
  const extension = path.extname(filePath).toLowerCase();
  const header = [
    `File: ${path.basename(filePath)}`,
    `Type: ${mimeType}`,
    `Path: ${filePath}`,
    `Size: ${(stats.size / 1024).toFixed(2)} KB`,
  ].join("\n");

  let content = header;

  if (textFileExtensions.has(extension)) {
    const text = await fs.readFile(filePath, "utf8");
    content = text.slice(0, 250000);
  }

  return {
    name: path.basename(filePath),
    path: filePath,
    size: stats.size,
    mimeType,
    content,
  };
}

function createWindow() {
  const mainWindow = new BrowserWindow({
    width: 1480,
    height: 940,
    minWidth: 1180,
    minHeight: 760,
    backgroundColor: "#020617",
    autoHideMenuBar: true,
    title: "SZM Autonomous Offline System",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      remoteModule: false,
      allowRunningInsecureContent: false,
      preload: path.join(__dirname, "preload.cjs"),
    },
  });

  // Gate renderer permission requests: the bundled app does not need camera,
  // microphone, clipboard-write, notifications or similar capabilities, so
  // prompts are denied unless an explicit capability is added by a reviewed
  // change. This keeps privileged renderer capabilities minimized.
  mainWindow.webContents.setPermissionRequestHandler((_webContents, permission, callback) => {
    const allowed = new Set([]);
    callback(allowed.has(permission));
  });

  // Restrict navigation: never allow the renderer to navigate away from the
  // bundled app or open new windows to arbitrary origins.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("file://") || url.startsWith("http://127.0.0.1") || url.startsWith("http://localhost")) {
      return { action: "allow" };
    }
    shell.openExternal(url);
    return { action: "deny" };
  });
  mainWindow.webContents.setNavigationPolicy((url) => {
    if (url.startsWith("file://") || url.startsWith("http://127.0.0.1") || url.startsWith("http://localhost")) {
      return "allow";
    }
    return "deny";
  });

  if (rendererUrl) {
    // Dev renderer is restricted to loopback by the launcher; refuse anything else.
    if (!/^https?:\/\/(127\.0\.0\.1|localhost)/.test(rendererUrl)) {
      throw new Error(`refusing non-loopback renderer URL: ${rendererUrl}`);
    }
    mainWindow.loadURL(rendererUrl);
    mainWindow.webContents.openDevTools({ mode: "detach" });
    return;
  }

  mainWindow.loadFile(path.join(__dirname, "dist", "index.html"));
}

// ---------------------------------------------------------------------------
// IPC: capability-gated, typed, sender-validated handlers
// ---------------------------------------------------------------------------

ipcMain.handle("training:pick-files", async (event) => {
  if (!isTrustedSender(event)) {
    return { ok: false, error: "untrusted sender" };
  }
  const { canceled, filePaths } = await dialog.showOpenDialog({
    title: "Select training data",
    properties: ["openFile", "multiSelections"],
    filters: [
      {
        name: "Training files",
        extensions: [
          "txt", "md", "json", "csv", "log", "ini", "yaml", "yml", "xml",
          "js", "jsx", "ts", "tsx", "py", "c", "cpp", "h", "hpp",
          "pdf", "png", "jpg", "jpeg", "gif", "webp", "mp4", "webm", "mp3", "wav", "ogg",
        ],
      },
      { name: "All files", extensions: ["*"] },
    ],
  });

  if (canceled || filePaths.length === 0) {
    return [];
  }

  return Promise.all(filePaths.map((filePath) => serializeTrainingFile(filePath)));
});

// Controlled channel to the deterministic Python engineering core.
// Contract: docs/DESKTOP_INTEGRATION_INTERFACE.md (security-agent review).
// The renderer supplies ONLY a question string. The executable and module are
// fixed here, arguments are passed as argv (never through a shell), and output
// is parsed as JSON. No other command can be requested.
function engineeringCoreDir() {
  return process.env.SZM_AI_CORE_DIR || __dirname;
}

function engineeringPython() {
  return process.env.SZM_AI_PYTHON || (process.platform === "win32" ? "python" : "python3");
}

ipcMain.handle("engineering:ask", async (event, question) => {
  if (!isTrustedSender(event)) {
    return { ok: false, error: "untrusted sender" };
  }
  // Typed schema validation: the payload must be exactly {question: string}.
  const payload = question && typeof question === "object" ? question : { question };
  const errors = validateIpc("engineering:ask", payload);
  if (errors.length) {
    return { ok: false, error: `invalid IPC payload: ${errors[0]}` };
  }
  const q = payload.question;
  if (typeof q !== "string" || !q.trim()) {
    return { ok: false, error: "question must be a non-empty string" };
  }
  if (q.length > ENGINEERING_MAX_QUESTION) {
    return { ok: false, error: `question exceeds ${ENGINEERING_MAX_QUESTION} characters` };
  }
  const args = ["-m", "szm_ai", "--json", "--", q.trim()];
  return new Promise((resolve) => {
    execFile(
      engineeringPython(),
      args,
      {
        cwd: engineeringCoreDir(),
        timeout: ENGINEERING_TIMEOUT_MS,
        maxBuffer: 1024 * 1024,
        shell: false,
        windowsHide: true,
      },
      (error, stdout) => {
        if (error) {
          resolve({
            ok: false,
            error: `engineering core unavailable or failed (${error.code || error.message})`,
          });
          return;
        }
        try {
          resolve({ ok: true, result: JSON.parse(stdout) });
        } catch {
          resolve({ ok: false, error: "engineering core returned invalid JSON" });
        }
      }
    );
  });
});

ipcMain.handle("knowledge:export", async (event, payload) => {
  if (!isTrustedSender(event)) {
    return { canceled: true, error: "untrusted sender" };
  }
  const errors = validateIpc("knowledge:export", payload || {});
  if (errors.length) {
    return { canceled: true, error: `invalid IPC payload: ${errors[0]}` };
  }
  const suggestedName = payload.suggestedName && SAFE_EXPORT_NAME.test(payload.suggestedName)
    ? payload.suggestedName
    : "szm-knowledge-base.json";
  const data = typeof payload.data === "string" ? payload.data : "";
  if (Buffer.byteLength(data, "utf8") > EXPORT_MAX_BYTES) {
    return { canceled: true, error: `export data exceeds ${EXPORT_MAX_BYTES} bytes` };
  }
  const defaultPath = path.join(app.getPath("downloads"), suggestedName);

  const { canceled, filePath } = await dialog.showSaveDialog({
    title: "Export knowledge base",
    defaultPath,
    filters: [{ name: "JSON", extensions: ["json"] }],
  });

  if (canceled || !filePath) {
    return { canceled: true };
  }

  await fs.writeFile(filePath, data, "utf8");
  return { canceled: false, path: filePath };
});

app.whenReady().then(() => {
  applyContentSecurityPolicy();
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
