import { writeFile } from "node:fs/promises";
import path from "node:path";
import { MAX_LIBRARY_BYTES, readUploadForm, refuseCrossSite, refuseDesktop, runEngine, sessionDir, uploadTooLarge, withSessionCookie } from "@/lib/engine";

export async function POST(request: Request) {
  const blocked = refuseCrossSite(request) || await refuseDesktop();
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const form = await readUploadForm(request);
  if (!form) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择清单 Excel" }, { status: 400 }), id);
  }
  const file = form.get("file");
  if (!(file instanceof File)) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择清单 Excel" }, { status: 400 }), id);
  }
  if (!file.name.toLowerCase().endsWith(".xlsx")) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择 .xlsx 清单文件" }, { status: 400 }), id);
  }
  if (uploadTooLarge(request, file, MAX_LIBRARY_BYTES)) {
    return withSessionCookie(Response.json({ ok: false, error: "清单文件超过 20 MB" }, { status: 413 }), id);
  }
  const dest = path.resolve(dir, "bills.xlsx");
  if (!dest.startsWith(dir + path.sep)) {
    return withSessionCookie(Response.json({ ok: false, error: "上传路径无效" }, { status: 400 }), id);
  }
  await writeFile(dest, Buffer.from(await file.arrayBuffer()));
  const result = await runEngine(["import-bills", "--session", dir, "--file", dest]);
  return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
}
