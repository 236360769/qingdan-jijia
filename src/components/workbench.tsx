"use client";

import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

type Resource = { code: string; name: string; spec?: string; unit?: string; price: number; kind?: string };
type Norm = { id: string; code: string; name: string; unit?: string; qty: number; rate: number; amount: number; resources: { code: string; usage: number }[] };
type Item = { id: string; code: string; name: string; spec: string; unit: string; qty: number; rate: number; amount: number; norms: Norm[] };
type Chapter = { id: string; name: string; amount?: number; items: Item[] };
type Measure = { id: string; kind: string; code: string; name: string; style: string; ratio: number; qty: number; rate: number; amount: number };
type Other = { id: string; name: string; amount: number; remark?: string };
type Unit = {
  id: string; name: string; vatRatio: number; chapters: Chapter[]; measures: Measure[]; others: Other[];
  resources: Resource[]; fees: Record<string, number>;
};
type Project = { name: string; code: string; total: number; priced: boolean; libraryName: string; format?: string; units: Unit[] };
type Library = { name: string; demo: boolean; bills: { code: string; name: string; unit: string; spec: string; chapter: string }[]; norms: { code: string; name: string; unit: string; chapter: string }[] };

const tabs = ["工程概况", "分部分项", "措施项目", "其他项目", "人材机汇总", "费用汇总"] as const;

function money(n: number | undefined) {
  return (n || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function Workbench() {
  const [project, setProject] = useState<Project | null>(null);
  const [library, setLibrary] = useState<Library | null>(null);
  const [unitId, setUnitId] = useState("");
  const [tab, setTab] = useState<(typeof tabs)[number]>("分部分项");
  const [itemId, setItemId] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [newName, setNewName] = useState("示范住宅工程");

  const unit = project?.units.find((u) => u.id === unitId) || project?.units[0];
  const item = useMemo(() => {
    if (!unit) return null;
    for (const chapter of unit.chapters) {
      const found = chapter.items.find((row) => row.id === itemId);
      if (found) return found;
    }
    return null;
  }, [unit, itemId]);

  async function apply(data: { ok?: boolean; error?: string; project?: Project | null; library?: Library }) {
    if (!data.ok) {
      setError(data.error || "操作失败");
      return;
    }
    setError("");
    if (data.project !== undefined) setProject(data.project);
    if (data.library) setLibrary(data.library);
    if (data.project?.units[0] && !data.project.units.some((u) => u.id === unitId)) {
      setUnitId(data.project.units[0].id);
    }
  }

  useEffect(() => {
    fetch("/api/project").then((r) => r.json()).then((data) => {
      if (!data.ok) {
        setError(data.error || "操作失败");
        return;
      }
      setProject(data.project ?? null);
      if (data.library) setLibrary(data.library);
      if (data.project?.units?.[0]) setUnitId(data.project.units[0].id);
    }).catch(() => setError("无法连接计价引擎"));
  }, []);

  async function post(body: unknown) {
    setBusy(true);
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
    const form = new FormData();
    form.set("file", file);
    try {
      const res = await fetch(url, { method: "POST", body: form });
      await apply(await res.json());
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

  const bills = (library?.bills || []).filter((b) => !query || b.code.includes(query) || b.name.includes(query));
  const norms = (library?.norms || []).filter((n) => !query || n.code.includes(query) || n.name.includes(query));

  return (
    <div className="flex h-dvh flex-col bg-[#e8edf2] text-[13px] text-slate-800">
      <header className="flex flex-wrap items-center gap-2 border-b border-[#c5d0dc] bg-[#1f4e79] px-3 py-2 text-white">
        <div className="mr-3 font-semibold tracking-wide">清单计价</div>
        <Input value={newName} onChange={(e) => setNewName(e.target.value)} className="h-8 w-40 bg-white text-slate-800" />
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => post({ action: "new", name: newName, code: "GC-001" })}>新建</Button>
        <label className="inline-flex h-8 cursor-pointer items-center rounded-md bg-white px-3 text-slate-800">
          打开 GBQ6 / GBQ7
          <input type="file" accept=".GBQ6,.gbq6,.GBQ7,.gbq7" className="hidden" onChange={(e) => e.target.files?.[0] && upload("/api/project", e.target.files[0])} />
        </label>
        <Button size="sm" variant="secondary" disabled={!project || busy} onClick={() => download("gbq7", `${project?.name || "工程"}.${project?.format === "GBQ6" ? "GBQ6" : "GBQ7"}`)}>保存 {project?.format === "GBQ6" ? "GBQ6" : "GBQ7"}</Button>
        <Button size="sm" variant="secondary" disabled={!project || busy} onClick={() => download("report", "报表式.xlsx")}>导出报表</Button>
        <Button size="sm" variant="secondary" disabled={!project || busy} onClick={() => download("data", "数据簿.xlsx")}>导出数据</Button>
        <label className="inline-flex h-8 cursor-pointer items-center rounded-md bg-white px-3 text-slate-800">
          导入清单定额库
          <input type="file" accept=".xlsx" className="hidden" onChange={(e) => e.target.files?.[0] && upload("/api/library", e.target.files[0])} />
        </label>
        <a className="text-xs underline" href="/api/library-template">下载库模板</a>
        <div className="ml-auto text-sm">造价 {money(project?.total)} 元</div>
      </header>

      {error && <div className="border-b border-red-200 bg-red-50 px-3 py-2 text-red-700">{error}</div>}

      {!project ? (
        <div className="m-auto max-w-lg rounded-lg border bg-white p-6 shadow-sm">
          <h1 className="text-lg font-semibold">打开或新建计价工程</h1>
          <p className="mt-2 text-slate-600">可打开广联达 .GBQ6 或 .GBQ7，也可以新建工程后从清单库、定额库编制。当前库：{library?.name || "演示库"}{library?.demo ? "（演示）" : ""}。</p>
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[220px_1fr]">
          <aside className="overflow-auto border-r border-[#c5d0dc] bg-white p-2">
            <div className="px-2 py-1 font-medium">{project.name}</div>
            <div className="px-2 pb-2 text-xs text-slate-500">{project.code}</div>
            {project.units.map((u) => (
              <button key={u.id} className={`mb-1 block w-full rounded px-2 py-1.5 text-left ${unit?.id === u.id ? "bg-[#d6e6f5]" : "hover:bg-slate-50"}`} onClick={() => { setUnitId(u.id); setItemId(""); }}>
                {u.name}
                <div className="text-xs text-slate-500">{money(u.fees?.total)} 元</div>
              </button>
            ))}
            <Button size="sm" variant="outline" className="mt-2 w-full" onClick={() => post({ action: "mutate", mutate: { type: "add_unit", name: `单位工程${project.units.length + 1}` } })}>新建单位工程</Button>
          </aside>

          <main className="flex min-h-0 flex-col">
            <div className="flex flex-wrap gap-1 border-b border-[#c5d0dc] bg-[#f7f9fb] px-2 py-1">
              {tabs.map((name) => (
                <button key={name} className={`rounded px-3 py-1 ${tab === name ? "bg-[#1f4e79] text-white" : "hover:bg-white"}`} onClick={() => setTab(name)}>{name}</button>
              ))}
              <Badge variant="secondary" className="ml-auto">{library?.demo ? "演示库" : library?.name}</Badge>
            </div>

            <div className="min-h-0 flex-1 overflow-auto p-2">
              {tab === "工程概况" && unit && (
                <div className="rounded border bg-white p-4">
                  <div>单位工程：{unit.name}</div>
                  <div className="mt-2">增值税率：{unit.vatRatio}%</div>
                  <div className="mt-2">单位工程造价：{money(unit.fees?.total)} 元</div>
                  <p className="mt-3 text-slate-500">无价清单打开后保持原工程量。套用定额或修改市场价后，费用按人材机含量重算。</p>
                </div>
              )}

              {tab === "分部分项" && unit && (
                <div className="grid gap-2 lg:grid-cols-[1fr_280px]">
                    <div className="overflow-x-auto rounded border bg-white">
                    <table className="w-full min-w-[760px] border-collapse">
                      <thead className="bg-[#eef3f8] text-left">
                        <tr>{["编码", "名称", "项目特征", "单位", "工程量", "综合单价", "合价"].map((h) => <th key={h} className="whitespace-nowrap border px-2 py-1 font-medium">{h}</th>)}</tr>
                      </thead>
                      <tbody>
                        {unit.chapters.map((chapter) => (
                          <FragmentChapter key={chapter.id} chapter={chapter} itemId={itemId} onSelect={setItemId} onEdit={(id, patch) => post({ action: "mutate", mutate: { type: "update_item", unitId: unit.id, itemId: id, ...patch } })} />
                        ))}
                      </tbody>
                    </table>
                    {unit.chapters.every((c) => c.items.length === 0) && <p className="p-4 text-slate-500">还没有清单。从右侧查询库，插入清单后再套定额。</p>}
                  </div>
                  <div className="rounded border bg-white p-2">
                    <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="查询清单或定额" className="mb-2 h-8" />
                    <div className="mb-1 text-xs font-medium text-slate-500">清单库</div>
                    <div className="mb-2 max-h-40 overflow-auto">
                      {bills.map((bill) => (
                        <button key={bill.code} className="block w-full rounded px-1 py-1 text-left hover:bg-[#eef3f8]" onDoubleClick={() => post({ action: "mutate", mutate: { type: "add_item", unitId: unit.id, bill, qty: 1 } })}>
                          {bill.code} {bill.name}
                        </button>
                      ))}
                    </div>
                    <div className="mb-1 text-xs font-medium text-slate-500">定额库（先选中清单，再双击套用）</div>
                    <div className="max-h-40 overflow-auto">
                      {norms.map((norm) => (
                        <button key={norm.code} className="block w-full rounded px-1 py-1 text-left hover:bg-[#eef3f8]" disabled={!item} onDoubleClick={() => item && post({ action: "mutate", mutate: { type: "apply_norm", unitId: unit.id, itemId: item.id, normCode: norm.code } })}>
                          {norm.code} {norm.name}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {tab === "措施项目" && unit && (
                <table className="w-full border-collapse rounded border bg-white">
                  <thead className="bg-[#eef3f8]"><tr>{["编码", "名称", "费率%", "工程量", "单价", "金额"].map((h) => <th key={h} className="border px-2 py-1 text-left">{h}</th>)}</tr></thead>
                  <tbody>
                    {unit.measures.map((row) => (
                      <tr key={row.id} className={row.kind === "title" ? "bg-slate-50 font-medium" : ""}>
                        <td className="border px-2 py-1">{row.code}</td>
                        <td className="border px-2 py-1">{row.name}</td>
                        <td className="border px-2 py-1">{row.style === "rate" ? <input className="w-16" defaultValue={row.ratio} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_measure", unitId: unit.id, id: row.id, ratio: Number(e.target.value) } })} /> : ""}</td>
                        <td className="border px-2 py-1">{row.style === "qty" ? <input className="w-16" defaultValue={row.qty} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_measure", unitId: unit.id, id: row.id, qty: Number(e.target.value) } })} /> : ""}</td>
                        <td className="border px-2 py-1">{row.style === "qty" ? <input className="w-20" defaultValue={row.rate} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_measure", unitId: unit.id, id: row.id, rate: Number(e.target.value) } })} /> : ""}</td>
                        <td className="border px-2 py-1 text-right">{money(row.amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === "其他项目" && unit && (
                <table className="w-full border-collapse bg-white">
                  <thead className="bg-[#eef3f8]"><tr>{["名称", "金额", "备注"].map((h) => <th key={h} className="border px-2 py-1 text-left">{h}</th>)}</tr></thead>
                  <tbody>
                    {unit.others.map((row) => (
                      <tr key={row.id}>
                        <td className="border px-2 py-1">{row.name}</td>
                        <td className="border px-2 py-1"><input className="w-28" defaultValue={row.amount} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_other", unitId: unit.id, id: row.id, amount: Number(e.target.value) } })} /></td>
                        <td className="border px-2 py-1">{row.remark}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === "人材机汇总" && unit && (
                <table className="w-full border-collapse bg-white">
                  <thead className="bg-[#eef3f8]"><tr>{["编码", "名称", "规格", "单位", "类别", "市场价"].map((h) => <th key={h} className="border px-2 py-1 text-left">{h}</th>)}</tr></thead>
                  <tbody>
                    {unit.resources.map((row) => (
                      <tr key={row.code}>
                        <td className="border px-2 py-1">{row.code}</td>
                        <td className="border px-2 py-1">{row.name}</td>
                        <td className="border px-2 py-1">{row.spec}</td>
                        <td className="border px-2 py-1">{row.unit}</td>
                        <td className="border px-2 py-1">{row.kind}</td>
                        <td className="border px-2 py-1"><input className="w-24" defaultValue={row.price} onBlur={(e) => post({ action: "mutate", mutate: { type: "update_resource", unitId: unit.id, code: row.code, price: Number(e.target.value) } })} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === "费用汇总" && unit && (
                <table className="w-full max-w-xl border-collapse bg-white">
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
                      <tr key={String(label)}><td className="border px-3 py-2">{label}</td><td className="border px-3 py-2 text-right">{money(Number(value))}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            {tab === "分部分项" && item && unit && (
              <div className="max-h-40 overflow-auto border-t border-[#c5d0dc] bg-white p-2">
                <div className="mb-1 font-medium">工料机与单价构成 · {item.code} {item.name}</div>
                {item.norms.length === 0 ? <div className="text-slate-500">尚未套定额。综合单价 {money(item.rate)}，合价 {money(item.amount)}。</div> : (
                  <table className="w-full border-collapse">
                    <thead><tr>{["定额", "含量人材机", "工程量", "单价", "合价"].map((h) => <th key={h} className="border px-2 py-1 text-left">{h}</th>)}</tr></thead>
                    <tbody>
                      {item.norms.map((norm) => (
                        <tr key={norm.id}>
                          <td className="border px-2 py-1">{norm.code} {norm.name}</td>
                          <td className="border px-2 py-1">{norm.resources.map((r) => `${r.code}×${r.usage}`).join("，")}</td>
                          <td className="border px-2 py-1">{norm.qty}</td>
                          <td className="border px-2 py-1 text-right">{money(norm.rate)}</td>
                          <td className="border px-2 py-1 text-right">{money(norm.amount)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                <div className="mt-1 flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => post({ action: "mutate", mutate: { type: "delete_item", unitId: unit.id, itemId: item.id } })}>删除清单</Button>
                </div>
              </div>
            )}
          </main>
        </div>
      )}
    </div>
  );
}

function FragmentChapter({ chapter, itemId, onSelect, onEdit }: {
  chapter: Chapter; itemId: string; onSelect: (id: string) => void;
  onEdit: (id: string, patch: Record<string, string | number>) => void;
}) {
  return (
    <>
      <tr className="bg-[#f4f7fa] font-medium"><td className="border px-2 py-1" colSpan={7}>{chapter.name}</td></tr>
      {chapter.items.map((row) => (
        <tr key={row.id} className={itemId === row.id ? "bg-[#fff7e6]" : ""} onClick={() => onSelect(row.id)}>
          <td className="border px-1 py-1"><input className="w-24 bg-transparent" defaultValue={row.code} onBlur={(e) => onEdit(row.id, { code: e.target.value })} /></td>
          <td className="border px-1 py-1"><input className="w-28 bg-transparent" defaultValue={row.name} onBlur={(e) => onEdit(row.id, { name: e.target.value })} /></td>
          <td className="border px-1 py-1"><input className="w-56 bg-transparent" title={row.spec} defaultValue={row.spec} onBlur={(e) => onEdit(row.id, { spec: e.target.value })} /></td>
          <td className="border px-1 py-1"><input className="w-12 bg-transparent" defaultValue={row.unit} onBlur={(e) => onEdit(row.id, { unit: e.target.value })} /></td>
          <td className="border px-1 py-1"><input className="w-16 bg-transparent" defaultValue={row.qty} onBlur={(e) => onEdit(row.id, { qty: Number(e.target.value) })} /></td>
          <td className="border px-2 py-1 text-right">{money(row.rate)}</td>
          <td className="border px-2 py-1 text-right">{money(row.amount)}</td>
        </tr>
      ))}
    </>
  );
}
