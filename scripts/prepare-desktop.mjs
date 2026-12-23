import { cpSync, existsSync } from "node:fs";
import path from "node:path";

const root = process.cwd();
const standalone = path.join(root, ".next", "standalone");
const server = path.join(standalone, "server.js");
const nextModule = path.join(standalone, "node_modules", "next", "package.json");
if (!existsSync(server)) {
  throw new Error("没有找到独立运行的计价服务，请先执行 npm run build");
}
if (!existsSync(nextModule)) {
  throw new Error("独立运行目录缺少 Next.js，请重新执行 npm run build");
}
const publicDir = path.join(root, "public");
if (existsSync(publicDir)) {
  cpSync(publicDir, path.join(standalone, "public"), { recursive: true });
}
cpSync(path.join(root, ".next", "static"), path.join(standalone, ".next", "static"), { recursive: true });
