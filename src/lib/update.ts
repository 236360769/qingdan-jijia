import { readFile } from "node:fs/promises";
import path from "node:path";

export const RELEASE_PAGE = "https://github.com/236360769/qingdan-jijia/releases/tag/desktop-latest";
export const OFFICIAL_FEED = "https://github.com/236360769/qingdan-jijia/releases/download/desktop-latest/latest.json";
const RELEASE_DOWNLOAD = "https://github.com/236360769/qingdan-jijia/releases/download/desktop-latest";
const CHECK_TIMEOUT_MS = 8000;
const CACHE_MS = 10 * 60 * 1000;

export type BuildInfo = {
  version: string;
  commit: string;
  builtAt: string;
};

export type UpdateStatus = {
  ok: true;
  updateAvailable: boolean;
  current: BuildInfo;
  latest: BuildInfo | null;
  downloadUrl: string;
  pageUrl: string;
  checked: boolean;
};

type Cache = { at: number; status: UpdateStatus };

let cache: Cache | null = null;

function text(value: unknown, limit: number) {
  return typeof value === "string" ? value.trim().slice(0, limit) : "";
}

export function parseBuildInfo(value: unknown): BuildInfo | null {
  if (!value || typeof value !== "object") return null;
  const data = value as Record<string, unknown>;
  const version = text(data.version, 32);
  const commit = text(data.commit, 64).toLowerCase();
  const builtAt = text(data.builtAt || data.publishedAt, 40);
  if (!version && !commit) return null;
  if (commit && !/^[0-9a-f]{7,64}$/.test(commit)) return null;
  return { version: version || "0.0.0", commit, builtAt };
}

export function isNewerBuild(local: BuildInfo, remote: BuildInfo) {
  if (local.builtAt && remote.builtAt && remote.builtAt < local.builtAt) return false;
  if (local.commit && remote.commit) return local.commit !== remote.commit;
  if (local.version && remote.version) return local.version !== remote.version;
  return false;
}

export function downloadUrlFor(platform = process.platform, arch = process.arch) {
  if (platform === "win32") return `${RELEASE_DOWNLOAD}/qingdan-jijia-windows-x64.exe`;
  if (platform === "darwin" && arch === "arm64") return `${RELEASE_DOWNLOAD}/qingdan-jijia-macOS-arm64.zip`;
  if (platform === "darwin") return `${RELEASE_DOWNLOAD}/qingdan-jijia-macOS-x64.zip`;
  return RELEASE_PAGE;
}

export function allowedReleaseUrl(value: string) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.hostname === "github.com" && url.pathname.startsWith("/236360769/qingdan-jijia/releases");
  } catch {
    return false;
  }
}

export function feedUrl() {
  const override = process.env.QINGDAN_UPDATE_FEED || "";
  if (!override) return OFFICIAL_FEED;
  try {
    const url = new URL(override);
    if ((url.protocol === "http:" || url.protocol === "https:") && (url.hostname === "127.0.0.1" || url.hostname === "localhost")) {
      return override;
    }
  } catch {
    return OFFICIAL_FEED;
  }
  return OFFICIAL_FEED;
}

async function readJson(file: string) {
  try {
    return JSON.parse(await readFile(file, "utf8")) as unknown;
  } catch {
    return null;
  }
}

export async function localBuildInfo(): Promise<BuildInfo> {
  const candidates = [
    process.env.QINGDAN_BUILD_INFO || "",
    path.join(process.cwd(), "build-info.json"),
    path.join(process.cwd(), "..", "build-info.json"),
  ].filter(Boolean);
  for (const file of candidates) {
    const parsed = parseBuildInfo(await readJson(file));
    if (parsed) return parsed;
  }
  const pkg = parseBuildInfo(await readJson(path.join(process.cwd(), "package.json")));
  return pkg || { version: "0.0.0", commit: "", builtAt: "" };
}

async function readResponseJson(response: Response) {
  const length = Number(response.headers.get("content-length") || 0);
  if (length > 16_384) return null;
  const raw = await response.text();
  if (raw.length > 16_384) return null;
  return JSON.parse(raw) as unknown;
}

async function fetchRemoteBuild(): Promise<BuildInfo | null> {
  const response = await fetch(feedUrl(), {
    redirect: "follow",
    signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    headers: { Accept: "application/json", "User-Agent": "qingdan-jijia" },
    cache: "no-store",
  });
  if (response.ok) return parseBuildInfo(await readResponseJson(response));
  if (feedUrl() !== OFFICIAL_FEED) return null;
  const ref = await fetch("https://api.github.com/repos/236360769/qingdan-jijia/git/ref/tags/desktop-latest", {
    signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    headers: { Accept: "application/vnd.github+json", "User-Agent": "qingdan-jijia" },
    cache: "no-store",
  });
  if (!ref.ok) return null;
  const data = await readResponseJson(ref) as { object?: { sha?: string; type?: string; url?: string } } | null;
  let commit = data?.object?.type === "commit" ? data.object.sha || "" : "";
  if (!commit && data?.object?.type === "tag" && typeof data.object.url === "string" && data.object.url.startsWith("https://api.github.com/repos/236360769/qingdan-jijia/git/tags/")) {
    const tag = await fetch(data.object.url, {
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
      headers: { Accept: "application/vnd.github+json", "User-Agent": "qingdan-jijia" },
      cache: "no-store",
    });
    if (tag.ok) {
      const tagged = await readResponseJson(tag) as { object?: { sha?: string } } | null;
      commit = tagged?.object?.sha || "";
    }
  }
  return parseBuildInfo({ version: "", commit });
}

export async function checkForUpdate(fresh = false): Promise<UpdateStatus> {
  const current = await localBuildInfo();
  const downloadUrl = downloadUrlFor();
  const base: UpdateStatus = {
    ok: true,
    updateAvailable: false,
    current,
    latest: null,
    downloadUrl,
    pageUrl: RELEASE_PAGE,
    checked: false,
  };
  const packaged = process.env.QINGDAN_PACKAGED === "1";
  if (!packaged && !process.env.QINGDAN_UPDATE_FEED) return base;
  if (!fresh && cache && Date.now() - cache.at < CACHE_MS) return cache.status;
  try {
    const latest = await fetchRemoteBuild();
    const status: UpdateStatus = {
      ...base,
      latest,
      checked: Boolean(latest),
      updateAvailable: Boolean(latest && isNewerBuild(current, latest)),
    };
    cache = { at: Date.now(), status };
    return status;
  } catch {
    return base;
  }
}
