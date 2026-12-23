import { refuseDesktop } from "@/lib/engine";
import { checkForUpdate } from "@/lib/update";

export async function GET(request: Request) {
  const blocked = await refuseDesktop();
  if (blocked) return blocked;
  const fresh = new URL(request.url).searchParams.get("fresh") === "1";
  return Response.json(await checkForUpdate(fresh));
}
