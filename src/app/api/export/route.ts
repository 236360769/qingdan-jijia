import { readFile } from "node:fs/promises";
import path from "node:path";
import { refuseCrossSite, runEngine, sessionDir, withSessionCookie } from "@/lib/engine";

export async function POST(request: Request) {
  const blocked = refuseCrossSite(request);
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
    return withSessionCookie(new Response(bytes, {
      headers: {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": "attachment; filename=\"project.GBQ7\"",
      },
    }), id);
  }
  const out = path.join(dir, "export");
  const result = await runEngine(["export", "--session", dir, "--out", out]);
  if (!result.data.ok) {
    return withSessionCookie(Response.json(result.data, { status: 400 }), id);
  }
  const filePath = body.kind === "data" ? String(result.data.data) : String(result.data.report);
  const bytes = await readFile(filePath);
  const filename = body.kind === "data" ? "boq-data.xlsx" : "boq-report.xlsx";
  return withSessionCookie(new Response(bytes, {
    headers: {
      "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "Content-Disposition": `attachment; filename="${filename}"`,
    },
  }), id);
}
