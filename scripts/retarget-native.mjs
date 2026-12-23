import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import os from "node:os";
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

function folderOf(spec) {
  return spec.slice("@img/".length).split("@")[0];
}

function installPacked(spec) {
  const tmp = mkdtempSync(path.join(os.tmpdir(), "qingdan-native-"));
  try {
    const packed = spawnSync("npm", ["pack", spec, "--pack-destination", tmp], { encoding: "utf8" });
    if (packed.status !== 0) {
      throw new Error(`没有下载 ${spec}`);
    }
    const filename = packed.stdout.trim().split(/\r?\n/).filter(Boolean).pop();
    if (!filename) throw new Error(`没有下载 ${spec}`);
    const extracted = spawnSync("tar", ["-xzf", path.join(tmp, filename), "-C", tmp], { stdio: "inherit" });
    if (extracted.status !== 0) throw new Error(`没有解开 ${spec}`);
    const dest = path.join(img, folderOf(spec));
    rmSync(dest, { recursive: true, force: true });
    cpSync(path.join(tmp, "package"), dest, { recursive: true });
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
}

const sharpVersion = versionOf("sharp-linux-x64") || versionOf("sharp-darwin-x64") || "0.35.6";
const vipsVersion = versionOf("sharp-libvips-linux-x64") || versionOf("sharp-libvips-darwin-x64");
installPacked(`@img/sharp-darwin-arm64@${sharpVersion}`);
if (vipsVersion) installPacked(`@img/sharp-libvips-darwin-arm64@${vipsVersion}`);

for (const name of ["sharp-darwin-x64", "sharp-libvips-darwin-x64", "sharp-linux-x64", "sharp-libvips-linux-x64", "sharp-linuxmusl-x64", "sharp-libvips-linuxmusl-x64"]) {
  rmSync(path.join(img, name), { recursive: true, force: true });
}
if (!existsSync(path.join(img, "sharp-darwin-arm64"))) {
  throw new Error("独立运行目录缺少 Apple 芯片图像组件");
}
