import assert from "node:assert/strict";
import {
  allowedReleaseUrl,
  downloadUrlFor,
  feedUrl,
  isNewerBuild,
  parseBuildInfo,
} from "../src/lib/update.ts";

const local = { version: "0.2.0", commit: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", builtAt: "2026-12-23T00:00:00.000Z" };
const same = { ...local };
const newer = { version: "0.2.1", commit: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", builtAt: "2026-12-24T00:00:00.000Z" };

assert.equal(isNewerBuild(local, same), false);
assert.equal(isNewerBuild(local, newer), true);
assert.equal(isNewerBuild(newer, local), false);
assert.equal(isNewerBuild({ version: "0.2.0", commit: "", builtAt: "" }, { version: "0.2.1", commit: "", builtAt: "" }), true);
assert.equal(parseBuildInfo({ version: "0.2.0", commit: "not-a-commit" }), null);
assert.equal(parseBuildInfo({ version: "0.2.0", commit: newer.commit })?.commit, newer.commit);
assert.equal(downloadUrlFor("win32", "x64").endsWith("qingdan-jijia-windows-x64.exe"), true);
assert.equal(downloadUrlFor("darwin", "arm64").endsWith("qingdan-jijia-macOS-arm64.zip"), true);
assert.equal(downloadUrlFor("darwin", "x64").endsWith("qingdan-jijia-macOS-x64.zip"), true);
assert.equal(allowedReleaseUrl("https://github.com/236360769/qingdan-jijia/releases/download/desktop-latest/qingdan-jijia-macOS-arm64.zip"), true);
assert.equal(allowedReleaseUrl("https://evil.example/236360769/qingdan-jijia/releases"), false);
assert.equal(allowedReleaseUrl("javascript:alert(1)"), false);

const previous = process.env.QINGDAN_UPDATE_FEED;
process.env.QINGDAN_UPDATE_FEED = "https://evil.example/latest.json";
assert.equal(feedUrl().includes("github.com/236360769/qingdan-jijia"), true);
process.env.QINGDAN_UPDATE_FEED = "http://127.0.0.1:9/latest.json";
assert.equal(feedUrl(), "http://127.0.0.1:9/latest.json");
if (previous === undefined) delete process.env.QINGDAN_UPDATE_FEED;
else process.env.QINGDAN_UPDATE_FEED = previous;

console.log("update checks passed");
