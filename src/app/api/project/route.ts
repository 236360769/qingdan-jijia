import { writeFile } from "node:fs/promises";
import path from "node:path";
import { MAX_GBQ7_BYTES, MAX_MUTATE_CHARS, readUploadForm, refuseCrossSite, refuseDesktop, runEngine, sessionDir, uploadTooLarge, withSessionCookie } from "@/lib/engine";

export async function GET() {
  const blocked = await refuseDesktop();
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const result = await runEngine(["get", "--session", dir]);
  return withSessionCookie(Response.json(result.data, { status: result.code ? 400 : 200 }), id);
}

export async function POST(request: Request) {
  const blocked = refuseCrossSite(request) || await refuseDesktop();
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const contentType = request.headers.get("content-type") || "";
  if (contentType.includes("multipart/form-data")) {
    const form = await readUploadForm(request);
    if (!form) {
      return withSessionCookie(Response.json({ ok: false, error: "请选择 .GBQ6 或 .GBQ7 文件" }, { status: 400 }), id);
    }
    const file = form.get("file");
    if (!(file instanceof File)) {
      return withSessionCookie(Response.json({ ok: false, error: "请选择 .GBQ6 或 .GBQ7 文件" }, { status: 400 }), id);
    }
    if (uploadTooLarge(request, file, MAX_GBQ7_BYTES)) {
      return withSessionCookie(Response.json({ ok: false, error: "工程文件超过 80 MB" }, { status: 413 }), id);
    }
    const lower = file.name.toLowerCase();
    const ext = lower.endsWith(".gbq6") ? "GBQ6" : lower.endsWith(".gbq7") ? "GBQ7" : "";
    if (!ext) {
      return withSessionCookie(Response.json({ ok: false, error: "请选择 .GBQ6 或 .GBQ7 文件" }, { status: 400 }), id);
    }
    const dest = path.resolve(dir, `upload.${ext}`);
    if (!dest.startsWith(dir + path.sep)) {
      return withSessionCookie(Response.json({ ok: false, error: "上传路径无效" }, { status: 400 }), id);
    }
    await writeFile(dest, Buffer.from(await file.arrayBuffer()));
    const result = await runEngine(["open", "--session", dir, "--file", dest]);
    return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
  }
  const body = (await request.json()) as { action?: string; name?: string; code?: string; mutate?: unknown };
  if (body.action === "new") {
    const result = await runEngine([
      "new", "--session", dir, "--name", body.name || "新建工程", "--code", body.code || "GC-001",
    ]);
    return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
  }
  if (body.action === "mutate") {
    const encoded = JSON.stringify(body.mutate ?? {});
    if (encoded.length > MAX_MUTATE_CHARS) {
      return withSessionCookie(Response.json({ ok: false, error: "修改内容过长" }, { status: 413 }), id);
    }
    const actionFile = path.join(dir, "action.json");
    await writeFile(actionFile, encoded);
    const result = await runEngine([
      "mutate", "--session", dir, "--action-file", actionFile,
    ]);
    return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
  }
  if (body.action === "undo" || body.action === "redo") {
    const result = await runEngine([body.action, "--session", dir]);
    return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
  }
  return withSessionCookie(Response.json({ ok: false, error: "未知操作" }, { status: 400 }), id);
}
