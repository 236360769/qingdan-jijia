import { existsSync, readFileSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import path from "node:path";

const target = (process.env.QINGDAN_TARGET_ARCH || "").trim();
if (target !== "arm64" || process.arch === "arm64") {
  process.exit(0);
}

const standalone = path.join(process.cwd(), ".next", "standalone");
const img = path.join(standalone, "node_modules", "@img");
if (!existsSync(img)) {
  process.exit(0);
}

function versionOf(name) {
  const file = path.join(process.cwd(), "node_modules", "@img", name, "package.json");
  if (!existsSync(file)) return "";
  return JSON.parse(readFileSync(file, "utf8")).version || "";
}

const sharpVersion = versionOf("sharp-linux-x64") || versionOf("sharp-darwin-x64") || "0.35.6";
const vipsVersion = versionOf("sharp-libvips-linux-x64") || versionOf("sharp-libvips-darwin-x64");
const packages = [`@img/sharp-darwin-arm64@${sharpVersion}`];
if (vipsVersion) packages.push(`@img/sharp-libvips-darwin-arm64@${vipsVersion}`);

const install = spawnSync("npm", [
  "install",
  "--prefix", standalone,
  "--no-save",
  "--omit=dev",
  ...packages,
], { stdio: "inherit" });
if (install.status !== 0) {
  throw new Error("没有装上 Apple 芯片的图像组件");
}
for (const name of ["sharp-darwin-x64", "sharp-libvips-darwin-x64"]) {
  rmSync(path.join(img, name), { recursive: true, force: true });
}
if (!existsSync(path.join(img, "sharp-darwin-arm64"))) {
  throw new Error("独立运行目录缺少 Apple 芯片图像组件");
}
