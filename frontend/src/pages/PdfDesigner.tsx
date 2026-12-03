import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Copy, Eye, Image, Minus, Plus, RotateCcw, Save, Square, Star, Table2, Trash2, Type, Undo2 } from "lucide-react";
import { api, openFile } from "../api";
import { useSession } from "../session";
import { Alert, Card, Field, Loading, NumInput, PageHead, Select, Seg, confirmBox, useLoad, useRun } from "../components/ui";

type El = Record<string, any> & { id: string; type: "text" | "image" | "line" | "rect" | "table"; x: number; y: number };
type Tpl = { id?: number; name: string; doc_type: string; page: Record<string, any>; elements: El[]; is_default?: boolean };

const MAX_SCALE = 3.4; // px / mm (sayfa alana sigdirilir)
const PAGE_W = 210, PAGE_H = 297;
const PT = 0.3528; // 1pt = 0.3528 mm

const SAMPLE: Record<string, string> = {
  "doc.number": "NRP-126", "doc.date": "03.12.2026", "doc.currency": "EUR", "doc.payment_term": "CAD", "doc.notes": "", "doc.status": "Taslak",
  "seller.name": "Naropel Materials", "seller.address": "Burgas, Bulgaria", "seller.vat_no": "BG000000000", "seller.phone": "+90 531 000 00 00", "seller.email": "info@naropel.com",
  "customer.company": "Örnek Müşteri GmbH", "customer.address": "Musterstraße 1", "customer.city": "Berlin", "customer.country": "Germany", "customer.vat_no": "DE123456789",
  "shipment.delivery_term": "EXW - Gebze", "shipment.place_of_loading": "Gebze", "shipment.origin": "Türkiye", "shipment.vat_note": "VAT not charged - export.",
  "shipment.validity_note": "Offer valid for 3 days.", "totals.subtotal": "25,110.66", "totals.vat": "0.00", "totals.grand": "25,110.66", "totals.weight": "2,000",
  "bank.bank_name": "Örnek Banka", "bank.iban": "BG00 XXXX 0000 0000 0000 00", "bank.swift": "XXXXBGSF",
};
const fill = (t: string, sample: boolean) => (sample ? (t || "").replace(/\{([A-Za-z0-9_.]+)\}/g, (_, k) => SAMPLE[k] ?? "") : t || "");
const uid = () => Math.random().toString(36).slice(2, 9);
const r1 = (v: number) => Math.round(v * 2) / 2; // 0,5 mm izgara

export default function PdfDesigner() {
  const { settings, can } = useSession();
  const run = useRun();
  const meta = useLoad<any>(() => api.get("/pdf/meta"), []);
  const list = useLoad<Tpl[]>(() => api.get("/pdf/templates"), []);
  const [tpl, setTpl] = useState<Tpl | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [sample, setSample] = useState(true);
  const [dirty, setDirty] = useState(false);
  const undo = useRef<El[][]>([]);
  const writable = can("settings", true);
  const [scale, setScale] = useState(2.6);
  const wrapObs = useRef<ResizeObserver | null>(null);
  const wrapRef = useCallback((node: HTMLDivElement | null) => {
    wrapObs.current?.disconnect();
    if (!node) return;
    const fit = () => setScale(Math.max(1.6, Math.min(MAX_SCALE, (node.clientWidth - 40) / PAGE_W)));
    wrapObs.current = new ResizeObserver(fit);
    wrapObs.current.observe(node);
    fit();
  }, []);

  useEffect(() => { if (!tpl && list.data?.length) setTpl(structuredClone(list.data[0])); }, [list.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const update = useCallback((fn: (els: El[]) => El[], record = true) => {
    setTpl((t) => {
      if (!t) return t;
      if (record) undo.current = [...undo.current.slice(-49), t.elements];
      return { ...t, elements: fn(t.elements) };
    });
    setDirty(true);
  }, []);
  const patchEl = useCallback((id: string, p: Partial<El>, record = true) => update((els) => els.map((e) => (e.id === id ? { ...e, ...p } : e)), record), [update]);
  const selected = tpl?.elements.find((e) => e.id === sel) || null;

  // klavye: ok tuslari, sil, kopyala, geri al
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return;
      if ((e.ctrlKey || e.metaKey) && e.key === "z") { e.preventDefault(); doUndo(); return; }
      if (!selected) return;
      const step = e.shiftKey ? 5 : 0.5;
      const mv: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
      if (mv[e.key]) {
        e.preventDefault();
        const [dx, dy] = mv[e.key];
        patchEl(selected.id, { x: selected.x + dx, y: selected.y + dy, ...(selected.type === "line" ? { x2: selected.x2 + dx, y2: selected.y2 + dy } : {}) });
      } else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); remove(); }
      else if ((e.ctrlKey || e.metaKey) && e.key === "d") { e.preventDefault(); duplicate(); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  if (!list.data || !meta.data) return <Loading />;
  if (!tpl) return <Loading />;

  const doUndo = () => { const prev = undo.current.pop(); if (prev) { setTpl({ ...tpl, elements: prev }); setDirty(true); } };
  const add = (type: El["type"]) => {
    const base: Record<string, Partial<El>> = {
      text: { w: 70, h: 8, text: "Yeni metin", size: 10, color: "#111827", align: "left" },
      image: { w: 40, h: 20, source: "logo" },
      line: { x2: 120, y2: 60, width: 0.8, color: "#1f4e79" },
      rect: { w: 60, h: 20, fill: "#eaf1fa", stroke: "#1f4e79", width: 0.5, radius: 2 },
      table: { w: 180, h: 50, size: 9, header_fill: "#1f4e79", header_color: "#ffffff", zebra: "#f3f6fa",
        columns: [{ key: "no", label: "#", width: 10, align: "center" }, { key: "description", label: "Description", width: 90 },
          { key: "quantity", label: "Quantity", width: 30, align: "right", format: "qty" }, { key: "line_total", label: "Amount", width: 40, align: "right", format: "money" }] },
    };
    if (type === "table" && tpl.elements.some((e) => e.type === "table")) return run(() => Promise.reject(new Error("Şablonda zaten bir kalem tablosu var")));
    const el = { id: uid(), type, x: 20, y: 60, ...base[type] } as El;
    update((els) => [...els, el]);
    setSel(el.id);
  };
  const remove = () => { if (selected) { update((els) => els.filter((e) => e.id !== selected.id)); setSel(null); } };
  const duplicate = () => {
    if (!selected || selected.type === "table") return;
    const el = { ...structuredClone(selected), id: uid(), x: selected.x + 5, y: selected.y + 5, ...(selected.type === "line" ? { x2: selected.x2 + 5, y2: selected.y2 + 5 } : {}) };
    update((els) => [...els, el]);
    setSel(el.id);
  };
  const insertPh = (ph: string) => {
    if (selected?.type === "text") patchEl(selected.id, { text: (selected.text || "") + `{${ph}}` });
    else navigator.clipboard?.writeText(`{${ph}}`);
  };
  const save = async () => {
    const r = await run(() => (tpl.id ? api.put(`/pdf/templates/${tpl.id}`, tpl) : api.post("/pdf/templates", tpl)), "Şablon kaydedildi");
    if (r) { setTpl(r); setDirty(false); list.reload(); }
  };
  const preview = () => run(() => openFile("/pdf/preview", undefined, undefined, "POST", { template: tpl }));
  const choose = async (id: string) => {
    if (dirty && !(await confirmBox("Kaydedilmemiş değişiklikler var. Yine de başka şablona geçilsin mi?"))) return;
    const t = list.data!.find((x) => String(x.id) === id);
    if (t) { setTpl(structuredClone(t)); setSel(null); setDirty(false); undo.current = []; }
  };
  const copyTpl = () => { setTpl({ ...structuredClone(tpl), id: undefined, name: tpl.name + " (kopya)", is_default: false }); setDirty(true); };
  const makeDefault = async () => { const r = await run(() => api.put(`/pdf/templates/${tpl.id}`, { ...tpl, is_default: true }), "Varsayılan şablon yapıldı"); if (r) { setTpl(r); list.reload(); } };
  const reset = async () => {
    if (!(await confirmBox("Şablon fabrika ayarına döndürülsün mü? Yaptığınız düzenlemeler silinir."))) return;
    const r = await run(() => api.post(`/pdf/templates/${tpl.id}/reset`), "Varsayılana döndü");
    if (r) { setTpl(r); setDirty(false); list.reload(); }
  };
  const delTpl = async () => {
    if (!(await confirmBox(`"${tpl.name}" şablonu silinsin mi?`))) return;
    if (await run(() => api.del(`/pdf/templates/${tpl.id}`), "Şablon silindi")) { setTpl(null); list.reload(); }
  };

  return (
    <>
      <PageHead title="PDF Tasarımı" sub="Öğeleri sürükleyerek taşıyın, köşesinden boyutlandırın. Ok tuşları 0,5 mm (Shift ile 5 mm) kaydırır; Ctrl+Z geri alır, Ctrl+D kopyalar, Delete siler."
        actions={<>
          <Select allowEmpty={false} value={String(tpl.id ?? "")} onChange={choose}
            options={[...(tpl.id ? [] : [{ value: "", label: tpl.name }]), ...list.data.map((t) => ({ value: String(t.id), label: `${t.name}${t.is_default ? " ★" : ""} · ${meta.data.doc_types[t.doc_type]}` }))]} />
          <button className="btn" onClick={preview}><Eye /> PDF önizle</button>
          {writable && <button className="btn primary" onClick={save}><Save /> {dirty ? "Kaydet *" : "Kaydet"}</button>}
        </>} />
      <div className="designer">
        {/* sol: ogeler ve alanlar */}
        <div className="panel stack">
          <Card title="Öğe ekle">
            <div className="palette">
              <button className="btn" onClick={() => add("text")}><Type /> Metin</button>
              <button className="btn" onClick={() => add("image")}><Image /> Görsel / logo</button>
              <button className="btn" onClick={() => add("line")}><Minus /> Çizgi</button>
              <button className="btn" onClick={() => add("rect")}><Square /> Kutu</button>
              <button className="btn" onClick={() => add("table")}><Table2 /> Kalem tablosu</button>
            </div>
          </Card>
          <Card title="Alanlar" sub={selected?.type === "text" ? "Tıklayınca seçili metne eklenir" : "Önce bir metin seçin"}>
            <div className="stack" style={{ gap: 14 }}>
              {Object.entries(meta.data.placeholders as Record<string, string[]>).map(([g, items]) => (
                <div key={g}>
                  <div className="muted small" style={{ marginBottom: 6, fontWeight: 600 }}>{g}</div>
                  <div className="ph-list">{items.map((p) => <button key={p} onClick={() => insertPh(p)} title={`{${p}}`}>{p.split(".")[1]}</button>)}</div>
                </div>
              ))}
            </div>
          </Card>
        </div>

        {/* orta: sayfa */}
        <div className="stack" style={{ gap: 12 }}>
          <div className="row between">
            <Seg value={sample ? "s" : "r"} onChange={(v) => setSample(v === "s")} items={[["s", "Örnek veriyle"], ["r", "Alan adlarıyla"]]} />
            <div className="row">
              <button className="btn sm" onClick={doUndo} disabled={!undo.current.length}><Undo2 size={15} /> Geri al</button>
              {selected && <button className="btn sm" onClick={duplicate}><Copy size={15} /> Kopyala</button>}
              {selected && <button className="btn sm danger" onClick={remove}><Trash2 size={15} /> Sil</button>}
            </div>
          </div>
          <div className="canvas-wrap" ref={wrapRef} onMouseDown={(e) => e.target === e.currentTarget && setSel(null)}>
            <Page scale={scale} tpl={tpl} sel={sel} setSel={setSel} sample={sample} logoId={settings.company?.logo_file_id} patchEl={patchEl} update={update} />
          </div>
        </div>

        {/* sag: ozellikler */}
        <div className="panel stack">
          <Card title="Şablon">
            <div className="stack" style={{ gap: 14 }}>
              <Field label="Ad"><input className="input" value={tpl.name} onChange={(e) => { setTpl({ ...tpl, name: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Belge türü"><Select allowEmpty={false} value={tpl.doc_type} onChange={(v) => { setTpl({ ...tpl, doc_type: v }); setDirty(true); }}
                options={Object.entries(meta.data.doc_types).map(([value, label]) => ({ value, label: label as string }))} /></Field>
              <Field label="Sayı biçimi"><Seg value={tpl.page?.number_style || "en"} onChange={(v) => { setTpl({ ...tpl, page: { ...tpl.page, number_style: v } }); setDirty(true); }}
                items={[["en", "1,234.56"], ["tr", "1.234,56"]]} /></Field>
              {writable && (
                <div className="row">
                  <button className="btn sm" onClick={copyTpl}><Plus size={14} /> Kopyasını oluştur</button>
                  {tpl.id && !tpl.is_default && <button className="btn sm" onClick={makeDefault}><Star size={14} /> Varsayılan yap</button>}
                  {tpl.id && <button className="btn sm" onClick={reset}><RotateCcw size={14} /> Sıfırla</button>}
                  {tpl.id && !tpl.is_default && <button className="btn sm danger" onClick={delTpl}><Trash2 size={14} /> Sil</button>}
                </div>
              )}
            </div>
          </Card>
          {selected ? <Props el={selected} patch={(p) => patchEl(selected.id, p)} columns={meta.data.table_columns} /> : (
            <Alert>Düzenlemek için sayfadaki bir öğeye tıklayın.</Alert>
          )}
        </div>
      </div>
    </>
  );
}

function Page({ scale: SCALE, tpl, sel, setSel, sample, logoId, patchEl, update }: {
  scale: number; tpl: Tpl; sel: string | null; setSel: (id: string | null) => void; sample: boolean; logoId?: number;
  patchEl: (id: string, p: Partial<El>, record?: boolean) => void; update: (fn: (els: El[]) => El[], record?: boolean) => void;
}) {
  const drag = useRef<{ id: string; mode: "move" | "resize"; sx: number; sy: number; start: El } | null>(null);
  useEffect(() => {
    const move = (e: MouseEvent) => {
      const d = drag.current;
      if (!d) return;
      const dx = (e.clientX - d.sx) / SCALE, dy = (e.clientY - d.sy) / SCALE;
      const s = d.start;
      if (d.mode === "move") {
        const p: Partial<El> = { x: r1(s.x + dx), y: r1(s.y + dy) };
        if (s.type === "line") Object.assign(p, { x2: r1(s.x2 + dx), y2: r1(s.y2 + dy) });
        patchEl(d.id, p, false);
      } else if (s.type === "line") patchEl(d.id, { x2: r1(s.x2 + dx), y2: r1(s.y2 + dy) }, false);
      else patchEl(d.id, { w: Math.max(3, r1(s.w + dx)), h: Math.max(3, r1(s.h + dy)) }, false);
    };
    const up = () => { drag.current = null; };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
    return () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); };
  }, [patchEl, SCALE]);
  const start = (e: React.MouseEvent, el: El, mode: "move" | "resize") => {
    e.stopPropagation();
    e.preventDefault();
    setSel(el.id);
    update((els) => els, true); // geri alma noktasi
    drag.current = { id: el.id, mode, sx: e.clientX, sy: e.clientY, start: structuredClone(el) };
  };
  const table = tpl.elements.find((e) => e.type === "table");
  const bg = useMemo(() => ({ backgroundSize: `${SCALE * 10}px ${SCALE * 10}px` }), [SCALE]);
  return (
    <div className="page-canvas" style={{ width: PAGE_W * SCALE, height: PAGE_H * SCALE, ...bg }} onMouseDown={() => setSel(null)}>
      {tpl.elements.map((el) => {
        const isSel = el.id === sel;
        if (el.type === "line") {
          const x = Math.min(el.x, el.x2), y = Math.min(el.y, el.y2);
          const w = Math.max(Math.abs(el.x2 - el.x), 0.5), h = Math.max(Math.abs(el.y2 - el.y), 0.5);
          return (
            <div key={el.id} className={`el ${isSel ? "sel" : ""} ${el.flow ? "flow" : ""}`} onMouseDown={(e) => start(e, el, "move")}
              style={{ left: x * SCALE - 3, top: y * SCALE - 3, width: w * SCALE + 6, height: h * SCALE + 6 }}>
              <svg width="100%" height="100%" style={{ overflow: "visible" }}>
                <line x1={(el.x - x) * SCALE + 3} y1={(el.y - y) * SCALE + 3} x2={(el.x2 - x) * SCALE + 3} y2={(el.y2 - y) * SCALE + 3}
                  stroke={el.color || "#111"} strokeWidth={Math.max(1, (el.width || 0.5) * 1.3)} />
              </svg>
              {isSel && <div className="handle" style={{ left: (el.x2 - x) * SCALE - 3, top: (el.y2 - y) * SCALE - 3, right: "auto", bottom: "auto" }} onMouseDown={(e) => start(e, el, "resize")} />}
            </div>
          );
        }
        const style: React.CSSProperties = { left: el.x * SCALE, top: el.y * SCALE, width: (el.w || 10) * SCALE, height: (el.h || 10) * SCALE };
        let inner: React.ReactNode = null;
        let cls = "";
        if (el.type === "text") {
          Object.assign(style, { fontSize: (el.size || 10) * PT * SCALE, fontWeight: el.bold ? 700 : 400, color: el.color || "#111827",
            textAlign: el.align || "left", whiteSpace: "pre-wrap", lineHeight: el.line_height || 1.3, fontFamily: "DejaVu Sans, Verdana, sans-serif" });
          inner = fill(el.text, sample) || <span style={{ color: "#aab4c3" }}>(boş metin)</span>;
        } else if (el.type === "image") {
          cls = "img";
          const src = el.source === "logo" ? (logoId ? `/api/files/${logoId}` : "") : el.file_id ? `/api/files/${el.file_id}` : "";
          inner = src ? <img src={src} draggable={false} /> : <span>{el.source === "logo" ? "Firma logosu (Ayarlar > Firma)" : "Görsel seçin"}</span>;
        } else if (el.type === "rect") {
          Object.assign(style, { background: el.fill || "transparent", border: el.stroke ? `${Math.max(1, (el.width || 0.5) * 1.3)}px solid ${el.stroke}` : undefined, borderRadius: (el.radius || 0) * SCALE });
        } else if (el.type === "table") {
          cls = "table";
          const cols = el.columns || [];
          const tw = cols.reduce((s: number, c: any) => s + (c.width || 20), 0) || 1;
          const fs = (el.size || 9) * PT * SCALE;
          inner = (
            <>
              <div className="th" style={{ background: el.header_fill || "#1f4e79", color: el.header_color || "#fff", fontSize: fs }}>
                {cols.map((c: any, i: number) => <div key={i} style={{ width: `${((c.width || 20) / tw) * 100}%`, textAlign: c.align || "left" }}>{c.label}</div>)}
              </div>
              {[1, 2, 3].map((r) => (
                <div key={r} style={{ display: "flex", fontSize: fs, background: r % 2 === 0 ? el.zebra || "transparent" : "transparent", color: "#475467" }}>
                  {cols.map((c: any, i: number) => <div key={i} style={{ width: `${((c.width || 20) / tw) * 100}%`, textAlign: c.align || "left", padding: "2px 4px" }}>{sample ? (c.key === "no" ? r : c.format ? "1,000.00" : "…") : c.key}</div>)}
                </div>
              ))}
              <div style={{ position: "absolute", bottom: 2, left: 6, fontSize: 10, color: "#2f6fc0" }}>Kalem tablosu · satır sayısına göre uzar</div>
            </>
          );
        }
        const flowHint = el.flow && table ? "flow" : "";
        return (
          <div key={el.id} className={`el ${cls} ${isSel ? "sel" : ""} ${flowHint}`} style={style} onMouseDown={(e) => start(e, el, "move")}>
            {inner}
            {isSel && <div className="handle" onMouseDown={(e) => start(e, el, "resize")} />}
          </div>
        );
      })}
    </div>
  );
}

function Props({ el, patch, columns }: { el: El; patch: (p: Partial<El>) => void; columns: { key: string; label: string }[] }) {
  const run = useRun();
  const fileRef = useRef<HTMLInputElement>(null);
  const files = useLoad<any[]>(() => (el.type === "image" ? api.get("/files") : Promise.resolve([])), [el.type]);
  const N = (k: string, label: string, dec = 1) => <Field label={label}><NumInput className="sm" dec={dec} value={el[k]} onChange={(v) => patch({ [k]: v ?? 0 })} /></Field>;
  const C = (k: string, label: string) => (
    <Field label={label}>
      <div className="row" style={{ flexWrap: "nowrap", gap: 6 }}>
        <input type="color" value={el[k] || "#000000"} onChange={(e) => patch({ [k]: e.target.value })} style={{ width: 40, height: 34, border: "none", background: "none" }} />
        <input className="input sm" value={el[k] || ""} placeholder="yok" onChange={(e) => patch({ [k]: e.target.value })} />
      </div>
    </Field>
  );
  const upload = async (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    const r = await run(() => api.post("/files", fd), "Görsel yüklendi");
    if (r) { patch({ source: undefined, file_id: r.id }); files.reload(); }
  };
  const TITLE: Record<string, string> = { text: "Metin", image: "Görsel", line: "Çizgi", rect: "Kutu", table: "Kalem tablosu" };
  const cols: any[] = el.columns || [];
  const setCol = (i: number, p: any) => patch({ columns: cols.map((c, j) => (j === i ? { ...c, ...p } : c)) });
  return (
    <Card title={TITLE[el.type]}>
      <div className="stack" style={{ gap: 14 }}>
        {el.type === "text" && (
          <>
            <Field label="İçerik" hint="{alan} yer tutucuları belge verisiyle doldurulur"><textarea className="input" rows={5} value={el.text || ""} onChange={(e) => patch({ text: e.target.value })} /></Field>
            <div className="form-grid">
              {N("size", "Yazı boyutu (pt)")}
              <Field label="Hizalama"><Select allowEmpty={false} className="sm" value={el.align || "left"} onChange={(v) => patch({ align: v })}
                options={[{ value: "left", label: "Sol" }, { value: "center", label: "Orta" }, { value: "right", label: "Sağ" }]} /></Field>
              {C("color", "Renk")}
              <Field label="Kalın"><label className="check"><input type="checkbox" checked={!!el.bold} onChange={(e) => patch({ bold: e.target.checked })} /> Kalın yazı</label></Field>
            </div>
          </>
        )}
        {el.type === "image" && (
          <>
            <Field label="Kaynak"><Select allowEmpty={false} className="sm" value={el.source === "logo" ? "logo" : String(el.file_id || "")}
              onChange={(v) => patch(v === "logo" ? { source: "logo", file_id: undefined } : { source: undefined, file_id: Number(v) })}
              options={[{ value: "logo", label: "Firma logosu" }, ...(files.data || []).map((f) => ({ value: String(f.id), label: f.filename }))]} /></Field>
            <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
            <button className="btn sm" onClick={() => fileRef.current?.click()}><Image size={15} /> Yeni görsel yükle</button>
          </>
        )}
        {el.type === "line" && <div className="form-grid">{N("x2", "Bitiş X (mm)")}{N("y2", "Bitiş Y (mm)")}{N("width", "Kalınlık (pt)")}{C("color", "Renk")}</div>}
        {el.type === "rect" && <div className="form-grid">{C("fill", "Dolgu")}{C("stroke", "Kenar")}{N("width", "Kenar kalınlığı")}{N("radius", "Köşe yuvarlama")}</div>}
        {el.type === "table" && (
          <>
            <div className="form-grid">{N("size", "Yazı boyutu")}{C("header_fill", "Başlık zemini")}{C("header_color", "Başlık yazısı")}{C("zebra", "Ara satır rengi")}</div>
            <div className="muted small" style={{ fontWeight: 600 }}>Sütunlar</div>
            {cols.map((c, i) => (
              <div key={i} className="card" style={{ padding: 10 }}>
                <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                  <input className="input sm" value={c.label} onChange={(e) => setCol(i, { label: e.target.value })} />
                  <button className="btn ghost icon sm" onClick={() => patch({ columns: cols.filter((_, j) => j !== i) })}><Trash2 size={14} /></button>
                </div>
                <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
                  <Select className="sm" allowEmpty={false} value={c.key} onChange={(v) => setCol(i, { key: v })} options={columns.map((x) => ({ value: x.key, label: x.label }))} />
                  <NumInput className="sm" dec={0} value={c.width} onChange={(v) => setCol(i, { width: v ?? 10 })} />
                </div>
                <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
                  <Select className="sm" allowEmpty={false} value={c.align || "left"} onChange={(v) => setCol(i, { align: v })} options={[{ value: "left", label: "Sol" }, { value: "center", label: "Orta" }, { value: "right", label: "Sağ" }]} />
                  <Select className="sm" value={c.format || ""} placeholder="Metin" onChange={(v) => setCol(i, { format: v || undefined })} options={[{ value: "money", label: "Tutar" }, { value: "qty", label: "Miktar" }, { value: "number", label: "Sayı" }]} />
                </div>
              </div>
            ))}
            <button className="btn sm" onClick={() => patch({ columns: [...cols, { key: "unit", label: "Yeni sütun", width: 20 }] })}><Plus size={14} /> Sütun ekle</button>
          </>
        )}
        <div className="form-grid">
          {N("x", "X (mm)")}{N("y", "Y (mm)")}
          {el.type !== "line" && <>{N("w", "Genişlik (mm)")}{N("h", "Yükseklik (mm)")}</>}
        </div>
        {el.type !== "table" && (
          <label className="check"><input type="checkbox" checked={!!el.flow} onChange={(e) => patch({ flow: e.target.checked })} />
            Tablonun altında kalsın (kalem sayısı artınca aşağı kayar)</label>
        )}
      </div>
    </Card>
  );
}
