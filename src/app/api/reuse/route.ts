import { writeFile } from "node:fs/promises";
import path from "node:path";
import { MAX_GBQ7_BYTES, readUploadForm, refuseCrossSite, refuseDesktop, runEngine, sessionDir, uploadTooLarge, withSessionCookie } from "@/lib/engine";

export async function POST(request: Request) {
  const blocked = refuseCrossSite(request) || await refuseDesktop();
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const form = await readUploadForm(request);
  if (!form) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择已组价的工程文件" }, { status: 400 }), id);
  }
  const file = form.get("file");
  if (!(file instanceof File)) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择已组价的工程文件" }, { status: 400 }), id);
  }
  if (uploadTooLarge(request, file, MAX_GBQ7_BYTES)) {
    return withSessionCookie(Response.json({ ok: false, error: "工程文件超过 80 MB" }, { status: 413 }), id);
  }
  const lower = file.name.toLowerCase();
  const ext = lower.endsWith(".gbq6") ? "GBQ6" : lower.endsWith(".gbq7") ? "GBQ7" : "";
  if (!ext) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择 .GBQ6 或 .GBQ7 文件" }, { status: 400 }), id);
  }
  const dest = path.resolve(dir, `reuse.${ext}`);
  if (!dest.startsWith(dir + path.sep)) {
    return withSessionCookie(Response.json({ ok: false, error: "上传路径无效" }, { status: 400 }), id);
  }
  await writeFile(dest, Buffer.from(await file.arrayBuffer()));
  const result = await runEngine(["reuse-file", "--session", dir, "--file", dest]);
  return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
}
