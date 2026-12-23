import { readFile } from "node:fs/promises";
import path from "node:path";
import { refuseDesktop, runEngine, sessionDir, withSessionCookie } from "@/lib/engine";

export async function GET() {
  const blocked = await refuseDesktop();
  if (blocked) return blocked;
  const { id, dir } = await sessionDir();
  const dest = path.join(dir, "library-template.xlsx");
  const result = await runEngine(["library-template", "--session", dir, "--out", dest]);
  if (!result.data.ok) {
    return withSessionCookie(Response.json(result.data, { status: 400 }), id);
  }
  const bytes = await readFile(dest);
  return withSessionCookie(new Response(bytes, {
    headers: {
      "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "Content-Disposition": "attachment; filename=\"library-template.xlsx\"",
    },
  }), id);
}
