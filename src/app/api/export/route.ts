import { readFile } from "node:fs/promises";
import path from "node:path";
import { refuseCrossSite, refuseDesktop, runEngine, sessionDir, withSessionCookie } from "@/lib/engine";

export async function POST(request: Request) {
  const blocked = refuseCrossSite(request) || await refuseDesktop();
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const body = (await request.json()) as { kind?: string };
  if (body.kind === "gbq7") {
    const dest = path.join(dir, "saved.GBQ7");
    const result = await runEngine(["save", "--session", dir, "--out", dest]);
    if (!result.data.ok) {
      return withSessionCookie(Response.json(result.data, { status: 400 }), id);
    }
    const bytes = await readFile(dest);
    let ext = "GBQ7";
    try {
      const project = JSON.parse(await readFile(path.join(dir, "project.json"), "utf8")) as { format?: string };
      if (project.format === "GBQ6") ext = "GBQ6";
    } catch {
      ext = "GBQ7";
    }
    return withSessionCookie(new Response(bytes, {
      headers: {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": `attachment; filename="project.${ext}"`,
      },
    }), id);
  }
  const out = path.resolve(dir, "export");
  if (!out.startsWith(dir + path.sep)) {
    return withSessionCookie(Response.json({ ok: false, error: "导出目录无效" }, { status: 400 }), id);
  }
  const result = await runEngine(["export", "--session", dir, "--out", out]);
  if (!result.data.ok) {
    return withSessionCookie(Response.json(result.data, { status: 400 }), id);
  }
  const filePath = path.resolve(out, body.kind === "data" ? "data.xlsx" : "report.xlsx");
  if (!filePath.startsWith(out + path.sep)) {
    return withSessionCookie(Response.json({ ok: false, error: "导出文件无效" }, { status: 400 }), id);
  }
  const bytes = await readFile(filePath);
  const filename = body.kind === "data" ? "boq-data.xlsx" : "boq-report.xlsx";
  return withSessionCookie(new Response(bytes, {
    headers: {
      "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "Content-Disposition": `attachment; filename="${filename}"`,
    },
  }), id);
}
