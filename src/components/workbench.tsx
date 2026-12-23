"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Resource = { code: string; name: string; spec?: string; unit?: string; price: number; kind?: string; qty?: number; amount?: number };
type Norm = { id: string; code: string; name: string; unit?: string; qty: number; rate: number; amount: number; conversion?: string; resources: { code: string; usage: number }[] };
type Item = {
  id: string; code: string; name: string; spec: string; unit: string; qty: number; rate: number; amount: number; norms: Norm[];
  labor?: number; material?: number; machine?: number; overhead?: number; profit?: number;
};
type Chapter = { id: string; name: string; amount?: number; items: Item[] };
type Measure = { id: string; kind: string; code: string; name: string; style: string; ratio: number; qty: number; rate: number; amount: number };
type Other = { id: string; name: string; amount: number; remark?: string };
type Unit = {
  id: string; name: string; vatRatio: number; overheadRatio?: number; profitRatio?: number;
  chapters: Chapter[]; measures: Measure[]; others: Other[]; resources: Resource[]; fees: Record<string, number>;
};
type Check = { unitId: string; unitName: string; itemId: string; code: string; name: string; chapter: string; kind: string; detail: string };
type Project = {
  name: string; code: string; total: number; priced: boolean; libraryName: string; format?: string;
  units: Unit[]; checks?: Check[]; resources?: Resource[];
};
type Library = { name: string; demo: boolean; bills: { code: string; name: string; unit: string; spec: string; chapter: string }[]; norms: { code: string; name: string; unit: string; chapter: string }[]; resources?: Resource[] };
type UpdateInfo = { updateAvailable?: boolean; downloadUrl?: string; pageUrl?: string; latest?: { version?: string; builtAt?: string } | null; checked?: boolean };

const tabs = ["分部分项", "措施项目", "其他项目", "人材机汇总", "费用汇总", "项目人材机", "编制检查"] as const;

function money(n: number | undefined) {
  return (n || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function safeDownload(url?: string) {
  const fallback = "https://github.com/236360769/qingdan-jijia/releases/tag/desktop-latest";
  if (!url) return fallback;
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" && parsed.hostname === "github.com" && parsed.pathname.startsWith("/236360769/qingdan-jijia/releases")) return url;
  } catch {
    return fallback;
  }
  return fallback;
}

export function Workbench() {
  const [project, setProject] = useState<Project | null>(null);
  const [library, setLibrary] = useState<Library | null>(null);
  const [unitId, setUnitId] = useState("");
  const [tab, setTab] = useState<(typeof tabs)[number]>("分部分项");
  const [itemId, setItemId] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [newName, setNewName] = useState("示范住宅工程");
  const [canUndo, setCanUndo] = useState(false);
  const [canRedo, setCanRedo] = useState(false);
  const [factor, setFactor] = useState("1");
  const [priceKind, setPriceKind] = useState("全部");
  const [libraryOpen, setLibraryOpen] = useState(true);
  const [editEpoch, setEditEpoch] = useState(0);
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [updateHidden, setUpdateHidden] = useState(false);
  const applyRef = useRef<(data: { ok?: boolean; error?: string; project?: Project | null; library?: Library; canUndo?: boolean; canRedo?: boolean; reuseCount?: number }) => Promise<void>>(async () => {});

  const unit = project?.units.find((u) => u.id === unitId) || project?.units[0];
  const item = useMemo(() => {
    if (!unit) return null;
    for (const chapter of unit.chapters) {
      const found = chapter.items.find((row) => row.id === itemId);
      if (found) return found;
    }
    return null;
  }, [unit, itemId]);

  async function apply(data: { ok?: boolean; error?: string; project?: Project | null; library?: Library; canUndo?: boolean; canRedo?: boolean; reuseCount?: number }) {
    if (!data.ok) {
      setError(data.error || "操作失败");
      setEditEpoch((value) => value + 1);
      return;
    }
    setError("");
    if (data.project !== undefined) {
      setProject(data.project);
      if (data.project?.name) setNewName(data.project.name);
      const ids = new Set((data.project?.units || []).flatMap((u) => u.chapters.flatMap((c) => c.items.map((row) => row.id))));
      const replaced = !project || data.project?.name !== project.name || data.project?.units.length !== project.units.length;
      if (replaced || (itemId && !ids.has(itemId))) setItemId("");
    }
    if (data.library) setLibrary(data.library);
    if (typeof data.canUndo === "boolean") setCanUndo(data.canUndo);
    if (typeof data.canRedo === "boolean") setCanRedo(data.canRedo);
    if (data.reuseCount) setNotice(`已复用 ${data.reuseCount} 条清单的组价`);
    if (data.project?.units[0] && !data.project.units.some((u) => u.id === unitId)) {
      setUnitId(data.project.units[0].id);
    }
  }

  useEffect(() => {
    applyRef.current = apply;
  });

  useEffect(() => {
    fetch("/api/project").then((r) => r.json()).then((data) => {
      if (!data.ok) {
        setError(data.error || "操作失败");
        return;
      }
      setProject(data.project ?? null);
      if (data.library) setLibrary(data.library);
      setCanUndo(Boolean(data.canUndo));
      setCanRedo(Boolean(data.canRedo));
      if (data.project?.name) setNewName(data.project.name);
      if (data.project?.units?.[0]) setUnitId(data.project.units[0].id);
    }).catch(() => setError("无法连接计价引擎"));
  }, []);

  useEffect(() => {
    let stop = false;
    async function look(fresh = false) {
      try {
        const res = await fetch(fresh ? "/api/update?fresh=1" : "/api/update");
        const data = await res.json() as UpdateInfo & { ok?: boolean };
        if (stop || !data.ok) return;
        setUpdate(data);
        if (data.updateAvailable) {
          const stamp = data.latest?.builtAt || data.latest?.version || "1";
          setUpdateHidden(sessionStorage.getItem("qingdan-update-hidden") === stamp);
        }
      } catch {
        if (fresh && !stop) setError("暂时无法检查更新");
      }
    }
    void look();
    const timer = window.setInterval(() => { void look(true); }, 6 * 60 * 60 * 1000);
    return () => {
      stop = true;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) return;
      if ((event.ctrlKey || event.metaKey) && (event.key.toLowerCase() === "z" || event.key.toLowerCase() === "y")) {
        event.preventDefault();
        const action = event.key.toLowerCase() === "y" || event.shiftKey ? "redo" : "undo";
        void fetch("/api/project", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }) })
          .then((res) => res.json())
          .then((data) => { void applyRef.current(data); })
          .catch(() => setError("请求失败"));
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function post(body: unknown) {
    setBusy(true);
    setNotice("");
    try {
      const res = await fetch("/api/project", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      await apply(await res.json());
    } catch {
      setError("请求失败");
    } finally {
      setBusy(false);
    }
  }

  async function upload(url: string, file: File) {
    setBusy(true);
    setNotice("");
    const form = new FormData();
    form.set("file", file);
    try {
      const res = await fetch(url, { method: "POST", body: form });
      const data = await res.json();
      await apply(data);
      if (data.ok && url === "/api/library" && data.library?.name) {
        setNotice(`已导入定额库 ${data.library.name}`);
      }
    } catch {
      setError("上传失败");
    } finally {
      setBusy(false);
    }
  }

  async function download(kind: string, filename: string) {
    setBusy(true);
    try {
      const res = await fetch("/api/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind }) });
      if (!res.ok) {
        const data = await res.json();
        setError(data.error || "导出失败");
        return;
      }
      const blob = await res.blob();
      const href = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = href;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(href);
    } finally {
      setBusy(false);
    }
  }

  function locate(check: Check) {
    setUnitId(check.unitId);
    setItemId(check.itemId);
    setTab("分部分项");
  }

  async function checkUpdate() {
    setBusy(true);
    setNotice("");
    try {
      const res = await fetch("/api/update?fresh=1");
      const data = await res.json() as UpdateInfo & { ok?: boolean; error?: string };
      if (!data.ok) {
        setError(data.error || "暂时无法检查更新");
        return;
      }
      setUpdate(data);
      setUpdateHidden(false);
      if (data.updateAvailable) setNotice("发现新版本，请下载安装。");
      else if (data.checked) setNotice("当前已是最新版本。");
      else setNotice("暂时无法检查更新，请稍后重试。");
    } catch {
      setError("暂时无法检查更新");
    } finally {
      setBusy(false);
    }
  }

  function hideUpdate() {
    const stamp = update?.latest?.builtAt || update?.latest?.version || "1";
    sessionStorage.setItem("qingdan-update-hidden", stamp);
    setUpdateHidden(true);
  }

  const bills = (library?.bills || []).filter((b) => !query || b.code.includes(query) || b.name.includes(query));
  const norms = (library?.norms || []).filter((n) => !query || n.code.includes(query) || n.name.includes(query));
  const checks = project?.checks || [];

  return (
    <div className="flex h-dvh max-w-full flex-col overflow-x-hidden bg-[#e7edf3] text-[12px] text-slate-800">
      <header className="flex min-h-11 flex-wrap items-center gap-3 bg-[#1a4f86] px-3 py-2 text-white">
        <div className="text-[15px] font-semibold tracking-wide">清单计价</div>
        <div className="hidden h-4 w-px bg-white/30 sm:block" />
        <div className="min-w-0 flex-1 truncate text-[13px] text-white/90">{project ? project.name : "未打开工程"}</div>
        {update?.updateAvailable && (
          <button className="rounded bg-[#f2c14e] px-2 py-0.5 text-[12px] font-medium text-[#1a4f86]" onClick={() => setUpdateHidden(false)}>有新版本</button>
        )}
        <div className="shrink-0 text-[13px]">工程造价 <span className="ml-1 text-[15px] font-semibold">{money(project?.total)}</span> 元</div>
      </header>

      <div className="flex flex-wrap items-stretch gap-2 border-b border-[#c5d0dc] bg-[#f4f7fa] px-2 py-1.5">
        <Ribbon title="文件">
          <Input value={newName} onChange={(e) => setNewName(e.target.value)} className="h-7 w-36 bg-white" />
          <Tool disabled={busy} onClick={() => post({ action: "new", name: newName, code: project?.code || "GC-001" })}>新建</Tool>
          <FileTool label="打开" accept=".GBQ6,.gbq6,.GBQ7,.gbq7" disabled={busy} onFile={(file) => upload("/api/project", file)} />
          <FileTool label="导入清单" accept=".xlsx" disabled={busy} onFile={(file) => upload("/api/bills", file)} />
          <Tool disabled={!project || busy} onClick={() => download("gbq7", `${project?.name || "工程"}.${project?.format === "GBQ6" ? "GBQ6" : "GBQ7"}`)}>保存</Tool>
          <Tool disabled={!project || busy} onClick={() => download("report", "报表式.xlsx")}>报表</Tool>
          <Tool disabled={!project || busy} onClick={() => download("data", "数据簿.xlsx")}>数据</Tool>
          <Tool disabled={busy} onClick={() => void checkUpdate()}>检查更新</Tool>
        </Ribbon>
        <Ribbon title="编制">
          <Tool disabled={!canUndo || busy} onClick={() => post({ action: "undo" })}>撤销</Tool>
          <Tool disabled={!canRedo || busy} onClick={() => post({ action: "redo" })}>重做</Tool>
          <Tool disabled={!item || busy} onClick={() => item && unit && post({ action: "mutate", mutate: { type: "delete_item", unitId: unit.id, itemId: item.id } })}>删除清单</Tool>
        </Ribbon>
        <Ribbon title="组价">
          <Tool disabled={!item || busy} onClick={() => item && unit && post({ action: "mutate", mutate: { type: "reuse_item", unitId: unit.id, itemId: item.id } })}>复用到相同编码</Tool>
          <FileTool label="从工程复用" accept=".GBQ6,.gbq6,.GBQ7,.gbq7" disabled={!project || busy} onFile={(file) => upload("/api/reuse", file)} />
        </Ribbon>
        <Ribbon title="库">
          <FileTool label="导入定额库" accept=".xlsx" disabled={busy} onFile={(file) => upload("/api/library", file)} />
          <a className="inline-flex h-7 items-center rounded border border-[#c5d0dc] bg-white px-2 text-slate-700" href="/api/library-template">库模板</a>
          <Tool onClick={() => setLibraryOpen((v) => !v)}>{libraryOpen ? "收起查询" : "打开查询"}</Tool>
        </Ribbon>
      </div>

      {update?.updateAvailable && !updateHidden && (
        <div className="flex flex-wrap items-center gap-2 border-b border-amber-200 bg-amber-50 px-3 py-1.5 text-amber-950">
          <span>发现新版本{update.latest?.version && update.latest.version !== "0.0.0" ? ` ${update.latest.version}` : ""}，请下载安装后再打开软件。</span>
          <a className="inline-flex h-7 items-center rounded border border-[#1a4f86] bg-[#1a4f86] px-2 text-white" href={safeDownload(update.downloadUrl || update.pageUrl)} target="_blank" rel="noreferrer">下载更新</a>
          <button className="h-7 rounded border border-amber-300 bg-white px-2" onClick={hideUpdate}>稍后</button>
        </div>
      )}
      {error && <div className="border-b border-red-200 bg-red-50 px-3 py-1.5 text-red-700">{error}</div>}
      {notice && <div className="border-b border-emerald-200 bg-emerald-50 px-3 py-1.5 text-emerald-800">{notice}</div>}

      {!project ? (
        <div className="m-auto w-[min(520px,92vw)] rounded border border-[#c5d0dc] bg-white p-6 shadow-sm">
          <h1 className="text-base font-semibold">打开、导入或新建计价工程</h1>
          <p className="mt-2 leading-6 text-slate-600">可打开广联达 .GBQ6 / .GBQ7，也可导入招标清单 Excel，再套定额组价。当前库：{library?.name || "演示库"}{library?.demo ? "（演示）" : ""}。</p>
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[210px_minmax(0,1fr)]">
          <aside className="overflow-auto border-r border-[#c5d0dc] bg-white">
            <div className="border-b border-[#e4ebf2] px-3 py-2">
              <div className="text-[11px] text-slate-500">项目结构</div>
              <div className="mt-1 font-medium leading-5">{project.name}</div>
              <div className="text-[11px] text-slate-500">{project.code || "无编号"}</div>
            </div>
            {project.units.map((u) => (
              <button key={u.id} className={`block w-full border-b border-[#f0f3f6] px-3 py-2 text-left ${unit?.id === u.id ? "bg-[#d9e8f6]" : "hover:bg-[#f6f9fc]"}`} onClick={() => { setUnitId(u.id); setItemId(""); }}>
                <div className="leading-5">{u.name}</div>
                <div className="text-[11px] text-slate-500">{money(u.fees?.total)} 元</div>
              </button>
            ))}
            <div className="p-2">
              <Button size="sm" variant="outline" className="h-7 w-full" onClick={() => post({ action: "mutate", mutate: { type: "add_unit", name: `单位工程${project.units.length + 1}` } })}>新建单位工程</Button>
            </div>
          </aside>

          <main className="flex min-h-0 flex-col">
            <div className="flex flex-wrap items-center gap-1 border-b border-[#c5d0dc] bg-white px-2">
              {tabs.map((name) => (
                <button key={name} className={`border-b-2 px-3 py-2 ${tab === name ? "border-[#1a4f86] font-medium text-[#1a4f86]" : "border-transparent text-slate-600 hover:text-slate-900"}`} onClick={() => setTab(name)}>
                  {name}{name === "编制检查" && checks.length ? ` ${checks.length}` : ""}
                </button>
              ))}
              <span className="ml-auto py-2 text-[11px] text-slate-500">{library?.demo ? "演示库" : library?.name}</span>
            </div>

            <div className={`grid min-h-0 flex-1 ${tab === "分部分项" && libraryOpen ? "lg:grid-cols-[minmax(0,1fr)_250px]" : ""}`}>
              <div className="min-h-0 overflow-auto p-2">
                {tab === "分部分项" && unit && (
                  <div className="overflow-x-auto rounded border border-[#c5d0dc] bg-white">
                    <table className="w-full min-w-[760px] border-collapse">
                      <thead className="bg-[#e7eef5] text-left">
                        <tr>{["编码", "名称", "项目特征", "单位", "工程量", "综合单价", "合价"].map((h) => <th key={h} className="whitespace-nowrap border border-[#d5dee8] px-2 py-1.5 font-medium">{h}</th>)}</tr>
                      </thead>
                      <tbody>
                        {unit.chapters.filter((chapter) => chapter.items.length > 0).map((chapter) => (
                          <FragmentChapter key={`${chapter.id}-${editEpoch}`} chapter={chapter} itemId={itemId} editEpoch={editEpoch} onSelect={setItemId} onEdit={(id, patch) => post({ action: "mutate", mutate: { type: "update_item", unitId: unit.id, itemId: id, ...patch } })} />
                        ))}
                      </tbody>
                    </table>
                    {unit.chapters.every((c) => c.items.length === 0) && <p className="p-4 text-slate-500">还没有清单。打开右侧查询库，双击插入后再套定额。</p>}
                  </div>
                )}

                {tab === "措施项目" && unit && (
                  <table className="w-full border-collapse rounded border border-[#c5d0dc] bg-white">
                    <thead className="bg-[#e7eef5]"><tr>{["编码", "名称", "费率%", "工程量", "单价", "金额"].map((h) => <th key={h} className="border border-[#d5dee8] px-2 py-1.5 text-left">{h}</th>)}</tr></thead>
                    <tbody>
                      {unit.measures.map((row) => (
                        <tr key={row.id} className={row.kind === "title" ? "bg-[#f4f7fa] font-medium" : ""}>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.code}</td>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.name}</td>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.kind !== "title" && row.style === "rate" ? <input key={`${row.id}-ratio-${row.ratio}-${editEpoch}`} className="h-6 w-16 border border-[#d5dee8] px-1" defaultValue={row.ratio} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_measure", unitId: unit.id, id: row.id, ratio: Number(e.target.value) } })} /> : ""}</td>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.kind !== "title" && row.style === "qty" ? <input key={`${row.id}-qty-${row.qty}-${editEpoch}`} className="h-6 w-16 border border-[#d5dee8] px-1" defaultValue={row.qty} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_measure", unitId: unit.id, id: row.id, qty: Number(e.target.value) } })} /> : ""}</td>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.kind !== "title" && row.style === "qty" ? <input key={`${row.id}-rate-${row.rate}-${editEpoch}`} className="h-6 w-20 border border-[#d5dee8] px-1" defaultValue={row.rate} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_measure", unitId: unit.id, id: row.id, rate: Number(e.target.value) } })} /> : ""}</td>
                          <td className="border border-[#e4ebf2] px-2 py-1 text-right">{money(row.amount)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {tab === "其他项目" && unit && (
                  <table className="w-full border-collapse bg-white">
                    <thead className="bg-[#e7eef5]"><tr>{["名称", "金额", "备注"].map((h) => <th key={h} className="border border-[#d5dee8] px-2 py-1.5 text-left">{h}</th>)}</tr></thead>
                    <tbody>
                      {unit.others.map((row) => (
                        <tr key={row.id}>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.name}</td>
                          <td className="border border-[#e4ebf2] px-2 py-1"><input key={`${row.id}-${row.amount}-${editEpoch}`} className="h-6 w-28 border border-[#d5dee8] px-1" defaultValue={row.amount} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_other", unitId: unit.id, id: row.id, amount: Number(e.target.value) } })} /></td>
                          <td className="border border-[#e4ebf2] px-2 py-1">{row.remark}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {tab === "人材机汇总" && unit && <ResourceTable key={editEpoch} rows={unit.resources} editEpoch={editEpoch} onPrice={(code, price) => post({ action: "mutate", mutate: { type: "update_resource", unitId: unit.id, code, price } })} />}

                {tab === "费用汇总" && unit && (
                  <div className="max-w-xl rounded border border-[#c5d0dc] bg-white">
                    <table className="w-full border-collapse">
                      <tbody>
                        {[
                          ["分部分项工程费", unit.fees?.section],
                          ["措施项目费", unit.fees?.measure],
                          ["其中安全文明施工", unit.fees?.safe],
                          ["其他项目费", unit.fees?.other],
                          ["税前工程造价", unit.fees?.pretax],
                          ["增值税", unit.fees?.vat],
                          ["单位工程造价", unit.fees?.total],
                        ].map(([label, value]) => (
                          <tr key={String(label)}><td className="border border-[#e4ebf2] px-3 py-2">{label}</td><td className="border border-[#e4ebf2] px-3 py-2 text-right">{money(Number(value))}</td></tr>
                        ))}
                      </tbody>
                    </table>
                    <div className="grid gap-2 border-t border-[#e4ebf2] p-3 sm:grid-cols-3">
                      <RateField label="管理费率 %" value={unit.overheadRatio || 0} editEpoch={editEpoch} onSave={(value) => post({ action: "mutate", mutate: { type: "update_fees", unitId: unit.id, overheadRatio: value } })} />
                      <RateField label="利润率 %" value={unit.profitRatio || 0} editEpoch={editEpoch} onSave={(value) => post({ action: "mutate", mutate: { type: "update_fees", unitId: unit.id, profitRatio: value } })} />
                      <RateField label="增值税率 %" value={unit.vatRatio} editEpoch={editEpoch} onSave={(value) => post({ action: "mutate", mutate: { type: "update_fees", unitId: unit.id, vatRatio: value } })} />
                    </div>
                    <p className="px-3 pb-3 text-[11px] leading-5 text-slate-500">管理费和利润按人工费与机械费之和乘以费率，只计入已按人材机重算的清单。</p>
                  </div>
                )}

                {tab === "项目人材机" && (
                  <div>
                    <div className="mb-2 flex flex-wrap items-center gap-2 rounded border border-[#c5d0dc] bg-white p-2">
                      <span>统一调价</span>
                      <select className="h-7 rounded border border-[#c5d0dc] bg-white px-2" value={priceKind} onChange={(e) => setPriceKind(e.target.value)}>
                        {["全部", "人工", "材料", "机械"].map((name) => <option key={name}>{name}</option>)}
                      </select>
                      <Input value={factor} onChange={(e) => setFactor(e.target.value)} className="h-7 w-20 bg-white" />
                      <Tool disabled={busy} onClick={() => post({ action: "mutate", mutate: { type: "adjust_prices", kind: priceKind, factor: Number(factor) } })}>按系数调整</Tool>
                      <span className="text-slate-500">改市场价会同步到各单位工程并重算。</span>
                    </div>
                    <ResourceTable key={editEpoch} rows={project.resources || []} editEpoch={editEpoch} onPrice={(code, price) => post({ action: "mutate", mutate: { type: "update_project_resource", code, price } })} />
                  </div>
                )}

                {tab === "编制检查" && (
                  <div className="overflow-hidden rounded border border-[#c5d0dc] bg-white">
                    {checks.length === 0 ? <p className="p-4 text-slate-500">没有发现未组价、工程量为零、单价为零或编码重复的清单。</p> : (
                      <table className="w-full border-collapse">
                        <thead className="bg-[#e7eef5]"><tr>{["问题", "单位工程", "编码", "名称", "说明"].map((h) => <th key={h} className="border border-[#d5dee8] px-2 py-1.5 text-left">{h}</th>)}</tr></thead>
                        <tbody>
                          {checks.map((row, index) => (
                            <tr key={`${row.itemId}-${row.kind}-${index}`} className="cursor-pointer hover:bg-[#fff7e6]" onClick={() => locate(row)}>
                              <td className="border border-[#e4ebf2] px-2 py-1">{row.kind}</td>
                              <td className="border border-[#e4ebf2] px-2 py-1">{row.unitName}</td>
                              <td className="border border-[#e4ebf2] px-2 py-1">{row.code}</td>
                              <td className="border border-[#e4ebf2] px-2 py-1">{row.name}</td>
                              <td className="border border-[#e4ebf2] px-2 py-1">{row.detail}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                )}
              </div>

              {tab === "分部分项" && libraryOpen && (
                <aside className="min-h-0 overflow-auto border-l border-[#c5d0dc] bg-white p-2">
                  <div className="mb-2 text-[11px] font-medium text-slate-500">查询窗口</div>
                  <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="编码或名称" className="mb-2 h-7 bg-white" />
                  <div className="mb-1 text-[11px] text-slate-500">清单库 · 双击插入</div>
                  <div className="mb-3 max-h-48 overflow-auto rounded border border-[#e4ebf2]">
                    {bills.map((bill) => (
                      <button key={bill.code} className="block w-full border-b border-[#f0f3f6] px-2 py-1 text-left hover:bg-[#eef4fa]" onDoubleClick={() => unit && post({ action: "mutate", mutate: { type: "add_item", unitId: unit.id, bill, qty: 1 } })}>
                        <span className="text-slate-500">{bill.code}</span> {bill.name}
                      </button>
                    ))}
                  </div>
                  <div className="mb-1 text-[11px] text-slate-500">定额库 · 先选清单再双击</div>
                  <div className="max-h-48 overflow-auto rounded border border-[#e4ebf2]">
                    {norms.map((norm) => (
                      <button key={norm.code} className="block w-full border-b border-[#f0f3f6] px-2 py-1 text-left hover:bg-[#eef4fa] disabled:text-slate-400" disabled={!item} onDoubleClick={() => item && unit && post({ action: "mutate", mutate: { type: "apply_norm", unitId: unit.id, itemId: item.id, normCode: norm.code } })}>
                        <span className="text-slate-500">{norm.code}</span> {norm.name}
                      </button>
                    ))}
                  </div>
                </aside>
              )}
            </div>

            {tab === "分部分项" && item && unit && (
              <div className="max-h-56 overflow-auto border-t border-[#c5d0dc] bg-white px-2 py-1.5">
                <div className="mb-1 font-medium">单价构成 · {item.code} {item.name}</div>
                <div className="mb-1 flex flex-wrap gap-3 text-slate-600">
                  <span>人工 {money(item.labor)}</span>
                  <span>材料 {money(item.material)}</span>
                  <span>机械 {money(item.machine)}</span>
                  <span>管理费 {money(item.overhead)}</span>
                  <span>利润 {money(item.profit)}</span>
                  <span>综合单价 {money(item.rate)}</span>
                </div>
                {item.norms.length === 0 ? <div className="text-slate-500">尚未套定额。综合单价 {money(item.rate)}，合价 {money(item.amount)}。</div> : (
                  <div className="space-y-2">
                    {item.norms.map((norm) => (
                      <NormEditor key={`${norm.id}-${norm.conversion || ""}-${norm.resources.map((row) => `${row.code}:${row.usage}`).join(",")}`} norm={norm} resources={[...(unit.resources || []), ...(library?.resources || [])]} busy={busy} onDelete={() => post({ action: "mutate", mutate: { type: "delete_norm", unitId: unit.id, itemId: item.id, normId: norm.id } })} onConvert={(factors) => post({ action: "mutate", mutate: { type: "convert_norm", unitId: unit.id, itemId: item.id, normId: norm.id, ...factors } })} onReplace={(fromCode, toCode) => post({ action: "mutate", mutate: { type: "replace_norm_resource", unitId: unit.id, itemId: item.id, normId: norm.id, fromCode, toCode } })} />
                    ))}
                  </div>
                )}
              </div>
            )}
          </main>
        </div>
      )}

      <footer className="flex h-7 items-center gap-4 border-t border-[#c5d0dc] bg-[#f4f7fa] px-3 text-[11px] text-slate-600">
        <span>{unit ? unit.name : "未选择单位工程"}</span>
        <span>清单 {unit ? unit.chapters.reduce((n, c) => n + c.items.length, 0) : 0} 条</span>
        <span>检查 {checks.length} 项</span>
        <span className="ml-auto">{busy ? "正在处理" : "就绪"}</span>
      </footer>
    </div>
  );
}

function Ribbon({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex w-full max-w-full flex-wrap items-center gap-1 rounded border border-[#d5dee8] bg-white px-1.5 py-1 sm:w-auto">
      <span className="mr-1 text-[11px] text-slate-400">{title}</span>
      {children}
    </div>
  );
}

function Tool({ children, onClick, disabled }: { children: ReactNode; onClick: () => void; disabled?: boolean }) {
  return <button className="h-7 rounded border border-[#c5d0dc] bg-[#f8fafc] px-2 text-slate-700 hover:bg-[#eef4fa] disabled:opacity-40" disabled={disabled} onClick={onClick}>{children}</button>;
}

function FileTool({ label, accept, disabled, onFile }: { label: string; accept: string; disabled?: boolean; onFile: (file: File) => void }) {
  return (
    <label className={`inline-flex h-7 items-center rounded border border-[#c5d0dc] bg-[#f8fafc] px-2 text-slate-700 ${disabled ? "opacity-40" : "cursor-pointer hover:bg-[#eef4fa]"}`}>
      {label}
      <input type="file" accept={accept} className="hidden" disabled={disabled} onChange={(e) => { const file = e.target.files?.[0]; if (file) onFile(file); e.target.value = ""; }} />
    </label>
  );
}

function RateField({ label, value, editEpoch, onSave }: { label: string; value: number; editEpoch: number; onSave: (value: number) => void }) {
  return (
    <label className="block text-slate-600">
      {label}
      <input key={`${value}-${editEpoch}`} className="mt-1 h-7 w-full rounded border border-[#c5d0dc] px-2" defaultValue={value} onBlur={(e) => onSave(Number(e.target.value))} />
    </label>
  );
}

function NormEditor({ norm, resources, busy, onDelete, onConvert, onReplace }: {
  norm: Norm; resources: Resource[]; busy: boolean;
  onDelete: () => void;
  onConvert: (factors: { laborFactor: number; materialFactor: number; machineFactor: number }) => void;
  onReplace: (fromCode: string, toCode: string) => void;
}) {
  const [labor, setLabor] = useState("1");
  const [material, setMaterial] = useState("1");
  const [machine, setMachine] = useState("1");
  const [fromCode, setFromCode] = useState(norm.resources[0]?.code || "");
  const [toCode, setToCode] = useState("");
  const [factorError, setFactorError] = useState("");
  const choices = Array.from(new Map(resources.filter((row) => row.code).map((row) => [row.code, row])).values());
  const selectedCode = norm.resources.some((row) => row.code === fromCode) ? fromCode : (norm.resources[0]?.code || "");
  function convert() {
    const factors = [labor, material, machine].map((value) => Number(value));
    if (factors.some((value) => !Number.isFinite(value))) {
      setFactorError("换算系数必须是数字");
      return;
    }
    setFactorError("");
    onConvert({ laborFactor: factors[0], materialFactor: factors[1], machineFactor: factors[2] });
  }
  return (
    <div className="rounded border border-[#e4ebf2] p-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{norm.code} {norm.name}</span>
        <span>工程量 {norm.qty}</span>
        <span>单价 {money(norm.rate)}</span>
        <span>合价 {money(norm.amount)}</span>
        <button className="h-6 rounded border border-[#c5d0dc] px-2" disabled={busy} onClick={onDelete}>删除定额</button>
      </div>
      {norm.conversion && <div className="mt-1 text-[11px] text-[#1a4f86]">换算：{norm.conversion}</div>}
      <div className="mt-1 text-slate-600">{norm.resources.map((row) => `${row.code}×${row.usage}`).join("，")}</div>
      <div className="mt-2 flex flex-wrap items-center gap-1">
        <span>系数</span>
        <label>人工 <input className="h-6 w-14 border border-[#d5dee8] px-1" value={labor} onChange={(e) => setLabor(e.target.value)} /></label>
        <label>材料 <input className="h-6 w-14 border border-[#d5dee8] px-1" value={material} onChange={(e) => setMaterial(e.target.value)} /></label>
        <label>机械 <input className="h-6 w-14 border border-[#d5dee8] px-1" value={machine} onChange={(e) => setMachine(e.target.value)} /></label>
        <button className="h-6 rounded border border-[#c5d0dc] px-2" disabled={busy} onClick={convert}>换算</button>
        {factorError && <span className="text-red-700">{factorError}</span>}
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1">
        <span>替换</span>
        <select className="h-6 rounded border border-[#d5dee8] bg-white" value={selectedCode} onChange={(e) => setFromCode(e.target.value)}>
          {norm.resources.map((row) => <option key={row.code} value={row.code}>{row.code}</option>)}
        </select>
        <span>为</span>
        <select className="h-6 max-w-48 rounded border border-[#d5dee8] bg-white" value={toCode} onChange={(e) => setToCode(e.target.value)}>
          <option value="">选择人材机</option>
          {choices.map((row) => <option key={row.code} value={row.code}>{row.code} {row.name}</option>)}
        </select>
        <button className="h-6 rounded border border-[#c5d0dc] px-2" disabled={busy || !toCode || !selectedCode} onClick={() => onReplace(selectedCode, toCode)}>替换</button>
      </div>
    </div>
  );
}

function ResourceTable({ rows, editEpoch, onPrice }: { rows: Resource[]; editEpoch: number; onPrice: (code: string, price: number) => void }) {
  return (
    <table className="w-full border-collapse bg-white">
      <thead className="bg-[#e7eef5]"><tr>{["编码", "名称", "规格", "单位", "类别", "数量", "市场价", "合价"].map((h) => <th key={h} className="border border-[#d5dee8] px-2 py-1.5 text-left">{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.code}>
            <td className="border border-[#e4ebf2] px-2 py-1">{row.code}</td>
            <td className="border border-[#e4ebf2] px-2 py-1">{row.name}</td>
            <td className="border border-[#e4ebf2] px-2 py-1">{row.spec}</td>
            <td className="border border-[#e4ebf2] px-2 py-1">{row.unit}</td>
            <td className="border border-[#e4ebf2] px-2 py-1">{row.kind}</td>
            <td className="border border-[#e4ebf2] px-2 py-1 text-right">{row.qty || 0}</td>
            <td className="border border-[#e4ebf2] px-2 py-1"><input key={`${row.code}-${row.price}-${editEpoch}`} className="h-6 w-24 border border-[#d5dee8] px-1" defaultValue={row.price} onBlur={(e) => onPrice(row.code, Number(e.target.value))} /></td>
            <td className="border border-[#e4ebf2] px-2 py-1 text-right">{money(row.amount)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function FragmentChapter({ chapter, itemId, editEpoch, onSelect, onEdit }: {
  chapter: Chapter; itemId: string; editEpoch: number; onSelect: (id: string) => void;
  onEdit: (id: string, patch: Record<string, string | number>) => void;
}) {
  return (
    <>
      <tr className="bg-[#f3f7fb] font-medium"><td className="border border-[#e4ebf2] px-2 py-1" colSpan={7}>{chapter.name}<span className="ml-2 font-normal text-slate-500">{money(chapter.amount)}</span></td></tr>
      {chapter.items.map((row) => (
        <tr key={row.id} className={itemId === row.id ? "bg-[#fff4d6]" : "hover:bg-[#f8fbfe]"} onClick={() => onSelect(row.id)}>
          <td className="border border-[#e4ebf2] px-1 py-0.5"><input key={`${row.id}-code-${row.code}-${editEpoch}`} className="h-6 w-28 bg-transparent px-1" defaultValue={row.code} onBlur={(e) => onEdit(row.id, { code: e.target.value })} /></td>
          <td className="border border-[#e4ebf2] px-1 py-0.5"><input key={`${row.id}-name-${row.name}-${editEpoch}`} className="h-6 w-32 bg-transparent px-1" defaultValue={row.name} onBlur={(e) => onEdit(row.id, { name: e.target.value })} /></td>
          <td className="border border-[#e4ebf2] px-1 py-0.5"><input key={`${row.id}-spec-${row.spec}-${editEpoch}`} className="h-6 w-56 bg-transparent px-1" title={row.spec} defaultValue={row.spec} onBlur={(e) => onEdit(row.id, { spec: e.target.value })} /></td>
          <td className="border border-[#e4ebf2] px-1 py-0.5"><input key={`${row.id}-unit-${row.unit}-${editEpoch}`} className="h-6 w-12 bg-transparent px-1" defaultValue={row.unit} onBlur={(e) => onEdit(row.id, { unit: e.target.value })} /></td>
          <td className="border border-[#e4ebf2] px-1 py-0.5"><input key={`${row.id}-qty-${row.qty}-${editEpoch}`} className="h-6 w-16 bg-transparent px-1" defaultValue={row.qty} onBlur={(e) => onEdit(row.id, { qty: Number(e.target.value) })} /></td>
          <td className="border border-[#e4ebf2] px-2 py-1 text-right">{money(row.rate)}</td>
          <td className="border border-[#e4ebf2] px-2 py-1 text-right">{money(row.amount)}</td>
        </tr>
      ))}
    </>
  );
}
