import { spawn } from "node:child_process";
import { mkdir } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { cookies } from "next/headers";

const SESSION_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const ENGINE_TIMEOUT_MS = 120000;

export const MAX_GBQ7_BYTES = 80 * 1024 * 1024;
export const MAX_LIBRARY_BYTES = 20 * 1024 * 1024;

function sessionRoot() {
  const configured = process.env.QINGDAN_DATA_DIR;
  if (configured) return path.resolve(configured);
  return path.resolve(os.tmpdir(), "gbq7-sessions");
}

function engineRoot() {
  return process.env.QINGDAN_ENGINE_DIR || path.join(process.cwd(), "engine");
}

function pythonCommand() {
  if (process.env.QINGDAN_PYTHON) return process.env.QINGDAN_PYTHON;
  return process.platform === "win32" ? "python" : "python3";
}

export function uploadTooLarge(request: Request, file: File, limit: number) {
  const declared = Number(request.headers.get("content-length") || 0);
  if (file.size > limit || (declared > 0 && declared > limit + 1024 * 1024)) {
    return true;
  }
  return false;
}

export async function readUploadForm(request: Request) {
  try {
    return await request.formData();
  } catch {
    return null;
  }
}

export function refuseCrossSite(request: Request) {
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "same-origin" && site !== "none") {
    return Response.json({ ok: false, error: "拒绝跨站写入" }, { status: 403 });
  }
  return null;
}

export async function sessionDir() {
  const jar = await cookies();
  const raw = jar.get("gbq_session")?.value || "";
  const id = SESSION_ID.test(raw) ? raw : crypto.randomUUID();
  const root = sessionRoot();
  const dir = path.resolve(root, id);
  if (dir !== path.join(root, id) || !dir.startsWith(root + path.sep)) {
    throw new Error("会话目录无效");
  }
  await mkdir(dir, { recursive: true });
  return { id, dir };
}

export function runEngine(args: string[]) {
  return new Promise<{ code: number; data: Record<string, unknown> }>((resolve, reject) => {
    const frozen = process.env.QINGDAN_ENGINE;
    const root = engineRoot();
    const command = frozen || pythonCommand();
    const commandArgs = frozen ? args : [path.join(root, "cli.py"), ...args];
    const child = spawn(/* turbopackIgnore: true */ command, commandArgs, {
      cwd: frozen ? path.dirname(frozen) : root,
      env: { ...process.env, PYTHONPATH: root, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
      windowsHide: true,
    });
    let out = "";
    let err = "";
    const timer = setTimeout(() => {
      child.kill();
      reject(new Error("计价引擎超时"));
    }, ENGINE_TIMEOUT_MS);
    // Decode as a stream. chunk.toString() breaks a Chinese character when its UTF-8 bytes span two chunks.
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    child.stdout.on("data", (chunk) => {
      out += chunk;
    });
    child.stderr.on("data", (chunk) => {
      err += chunk;
    });
    child.on("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      try {
        const data = JSON.parse(out || "{}") as Record<string, unknown>;
        resolve({ code: code ?? 1, data });
      } catch {
        reject(new Error(err || out || "计价引擎没有返回结果"));
      }
    });
  });
}

export function withSessionCookie(response: Response, id: string) {
  response.headers.append(
    "Set-Cookie",
    `gbq_session=${id}; Path=/; HttpOnly; SameSite=Lax`,
  );
  return response;
}
