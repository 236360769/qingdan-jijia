import { execSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

const root = process.cwd();
const pkg = JSON.parse(readFileSync(path.join(root, "package.json"), "utf8"));
let commit = String(process.env.GITHUB_SHA || process.env.QINGDAN_COMMIT || "").trim();
if (!commit) {
  try {
    commit = execSync("git rev-parse HEAD", { encoding: "utf8" }).trim();
  } catch {
    commit = "";
  }
}
const info = {
  version: String(pkg.version || "0.0.0"),
  commit,
  builtAt: new Date().toISOString(),
};
writeFileSync(path.join(root, "build-info.json"), `${JSON.stringify(info, null, 2)}\n`);
