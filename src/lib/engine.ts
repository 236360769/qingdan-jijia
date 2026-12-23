import { spawn } from "node:child_process";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { cookies } from "next/headers";

const ROOT = path.join(process.cwd(), "engine");
const SESSION_ROOT = path.resolve("/tmp", "gbq7-sessions");
const SESSION_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export const MAX_GBQ7_BYTES = 80 * 1024 * 1024;
export const MAX_LIBRARY_BYTES = 20 * 1024 * 1024;

export function uploadTooLarge(request: Request, file: File, limit: number) {
  const declared = Number(request.headers.get("content-length") || 0);
  if (file.size > limit || (declared > 0 && declared > limit + 1024 * 1024)) {
    return true;
  }
  return false;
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
  const dir = path.resolve(SESSION_ROOT, id);
  if (dir !== path.join(SESSION_ROOT, id) || !dir.startsWith(SESSION_ROOT + path.sep)) {
    throw new Error("会话目录无效");
  }
  await mkdir(dir, { recursive: true });
  return { id, dir };
}

export function runEngine(args: string[]) {
  return new Promise<{ code: number; data: Record<string, unknown> }>((resolve, reject) => {
    const child = spawn("python3", [path.join(ROOT, "cli.py"), ...args], {
      cwd: ROOT,
      env: { ...process.env, PYTHONPATH: ROOT },
    });
    let out = "";
    let err = "";
    child.stdout.on("data", (chunk) => {
      out += chunk.toString();
    });
    child.stderr.on("data", (chunk) => {
      err += chunk.toString();
    });
    child.on("error", reject);
    child.on("close", (code) => {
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
