import { writeFile } from "node:fs/promises";
import path from "node:path";
import { refuseCrossSite, runEngine, sessionDir, withSessionCookie } from "@/lib/engine";

export async function POST(request: Request) {
  const blocked = refuseCrossSite(request);
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const form = await request.formData();
  const file = form.get("file");
  if (!(file instanceof File)) {
    return withSessionCookie(Response.json({ ok: false, error: "请选择清单定额库 Excel" }, { status: 400 }), id);
  }
  const dest = path.join(dir, "library.xlsx");
  await writeFile(dest, Buffer.from(await file.arrayBuffer()));
  const result = await runEngine(["import-library", "--session", dir, "--file", dest]);
  return withSessionCookie(Response.json(result.data, { status: result.data.ok ? 200 : 400 }), id);
}
