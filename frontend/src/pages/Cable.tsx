import { useEffect, useMemo, useRef, useState } from "react";
import { Download, History, Play, Save, Send, Upload } from "lucide-react";
import { api, openFile } from "../api";
import { dateTime, num, pct } from "../format";
import { useSession } from "../session";
import {
  Alert, Badge, Card, Empty, Field, Loading, Modal, NumInput, PageHead, SearchBox, Select, Seg, Tabs, confirmBox, useDebounced,
  useLoad, useRun,
} from "../components/ui";

const SCEN: [string, string][] = [["RR", "RR"], ["RR2", "AR"], ["AA", "AA (Açık)"]];

function NoBook() {
  return (
    <Card><Empty text="Kablo hesap kitabı henüz yüklenmemiş.">
      <ImportBook />
    </Empty></Card>
  );
}

export function ImportBook({ onDone }: { onDone?: () => void }) {
  const run = useRun();
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const upload = async (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    fd.append("name", f.name.replace(/\.(xlsx|xlsm)$/i, ""));
    setBusy(true);
    const r = await run(() => api.post("/cable/import", fd), "Hesap kitabı içe aktarıldı");
    setBusy(false);
    if (r) (onDone ? onDone() : window.location.reload());
  };
  return (
    <>
      <input ref={ref} type="file" accept=".xlsx,.xlsm" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      <button className="btn primary" disabled={busy} onClick={() => ref.current?.click()}><Upload /> {busy ? "Aktarılıyor (1-2 dk)…" : "Excel'den içe aktar (.xlsm)"}</button>
    </>
  );
}

// ---- Urun maliyetleri ---------------------------------------------------------------------------
export function CableCosts() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [design, setDesign] = useState("");
  const [scenario, setScenario] = useState("RR");
  const [rule, setRule] = useState("");
  const [cur, setCur] = useState("USD");
  const [page, setPage] = useState(0);
  const params = useLoad<any>(() => api.get("/cable/params"), []);
  const list = useLoad<any>(() => api.get("/cable/products", { q: dq, design, scenario, payment_rule: rule, currency: cur, limit: 100, offset: page * 100 }),
    [dq, design, scenario, rule, cur, page]);
  useEffect(() => setPage(0), [dq, design, scenario, rule, cur]);
  if (list.error?.includes("yüklenmemiş")) return <><PageHead title="Ürün Maliyetleri" /><NoBook /></>;
  return (
    <>
      <PageHead title="Kablo Ürün Maliyetleri" sub="Maliyetler hesap kitabından anlık hesaplanır. Teklif maliyeti = senaryo maliyeti × vade × (1 + işçilik + enerji + stok finansmanı + ek gider)." />
      <Card pad={false} actions={<>
        <Seg value={scenario} onChange={setScenario} items={SCEN} />
        <Select value={rule} onChange={setRule} placeholder="Vade: varsayılan" options={(params.data?.payment_rules || []).map((r: any) => ({ value: r.key, label: r.label }))} />
        <Seg value={cur} onChange={setCur} items={[["USD", "USD"], ["EUR", "EUR"], ["TRY", "TL"]]} />
      </>}>
        <div className="card-body row" style={{ borderBottom: "1px solid var(--border)" }}>
          <SearchBox value={q} onChange={setQ} placeholder="Kod, ürün, kesit…" />
          <Select value={design} onChange={setDesign} placeholder="Tüm dizaynlar" options={(list.data?.designs || []).map((d: string) => ({ value: d, label: d }))} />
          <span className="muted small">{list.data ? `${num(list.data.total, 0)} ürün` : ""}</span>
        </div>
        {list.loading && !list.data ? <Loading text="Maliyetler hesaplanıyor…" /> : !list.data?.items.length ? <Empty /> : (
          <>
            <div className="table-wrap">
              <table className="tbl compact">
                <thead><tr><th>Kod</th><th>Dizayn</th><th>Ürün</th><th>Kesit</th><th>Sınıf</th><th className="num">Çap mm</th><th className="num">kg/km</th><th className="num">Cu kg/km</th>
                  <th className="num">RR $/m</th><th className="num">AR $/m</th><th className="num">AA $/m</th><th className="num">Teklif maliyeti</th><th className="num">Marj</th><th className="num">Liste fiyatı</th></tr></thead>
                <tbody>
                  {list.data.items.map((p: any) => (
                    <tr key={p.key}>
                      <td style={{ fontWeight: 600 }}>{p.code}</td><td><Badge>{p.design}</Badge></td><td>{p.product}</td>
                      <td>{p.cores && p.cores !== 1 ? `${p.cores}x` : ""}{p.section}</td><td className="small muted nowrap">{p.conductor_class}</td>
                      <td className="num">{num(p.outer_diameter, 2)}</td><td className="num">{num(p.weight_kg_km, 1)}</td><td className="num">{num(p.conductor_kg_km, 1)}</td>
                      <td className="num">{num(p.costs.RR, 4)}</td><td className="num">{num(p.costs.RR2, 4)}</td><td className="num">{num(p.costs.AA, 4)}</td>
                      <td className="num" style={{ fontWeight: 600 }}>{num(p.unit_cost, 4)}</td><td className="num">{pct(p.margin, 1)}</td>
                      <td className="num" style={{ fontWeight: 600, color: "var(--primary)" }}>{num(p.price, 4)} {cur}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="card-body row between">
              <span className="muted small">{page * 100 + 1}–{Math.min((page + 1) * 100, list.data.total)} / {list.data.total}</span>
              <div className="row">
                <button className="btn sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Önceki</button>
                <button className="btn sm" disabled={(page + 1) * 100 >= list.data.total} onClick={() => setPage(page + 1)}>Sonraki</button>
              </div>
            </div>
          </>
        )}
      </Card>
    </>
  );
}

// ---- Eskalasyon --------------------------------------------------------------------------------
export function Escalation() {
  const { can, reloadSettings } = useSession();
  const run = useRun();
  const params = useLoad<any>(() => api.get("/cable/params"), []);
  const [vals, setVals] = useState<Record<string, number | null>>({});
  const [scenario, setScenario] = useState("RR");
  const [preview, setPreview] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [publish, setPublish] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const writable = can("cable", true);

  const overrides = useMemo(() => {
    const o: Record<string, number> = {};
    for (const p of params.data?.params || []) {
      const v = vals[p.key];
      if (v !== undefined && v !== null && v !== p.value) o[p.key] = v;
    }
    return o;
  }, [vals, params.data]);
  const changed = Object.keys(overrides).length;

  if (params.error?.includes("yüklenmemiş")) return <><PageHead title="Eskalasyon" /><NoBook /></>;
  if (!params.data) return <Loading />;

  const groups: Record<string, any[]> = {};
  for (const p of params.data.params) (groups[p.group || "Diğer"] ||= []).push(p);

  const doPreview = async () => {
    setBusy(true);
    const r = await run(() => api.post("/cable/escalation/preview", { overrides, scenario, limit: 300 }));
    setBusy(false);
    if (r) setPreview(r);
  };
  const doPublish = async () => {
    setBusy(true);
    const r = await run(() => api.post("/cable/escalation/publish", { ...publish, overrides, scenario }), "Yeni fiyat listesi yayınlandı");
    setBusy(false);
    if (r) { setResult(r); setPublish(null); setVals({}); setPreview(null); params.reload(); reloadSettings(); }
  };

  return (
    <>
      <PageHead title="Eskalasyon" sub="LME, plastik hammadde, kur ve vade parametrelerini değiştirin; etkisini görün ve yeni fiyat listesi olarak yayınlayın."
        actions={<>
          <Seg value={scenario} onChange={setScenario} items={SCEN} />
          <button className="btn" disabled={!changed || busy} onClick={doPreview}><Play /> Etkiyi hesapla</button>
          {writable && <button className="btn primary" disabled={busy} onClick={() => setPublish({ name: "", note: "", reprice_quotes: true })}><Send /> Yayınla</button>}
        </>} />
      {result && (
        <Alert>Fiyat listesi <b>v{result.price_list.version}</b> yayınlandı. Ortalama değişim {pct(result.summary.avg_change_pct)}.
          {result.repriced_quotes.length > 0 && <> {result.repriced_quotes.length} açık teklif güncellendi: {result.repriced_quotes.map((q: any) => q.number).join(", ")}.</>}</Alert>
      )}
      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1.25fr)", alignItems: "start", marginTop: result ? 22 : 0 }}>
        <div className="stack">
          {Object.entries(groups).map(([g, items]) => (
            <Card key={g} title={g} pad={false}>
              <table className="tbl compact">
                <thead><tr><th>Parametre</th><th className="num">Mevcut</th><th className="num" style={{ width: 160 }}>Yeni değer</th><th className="num">Değişim</th></tr></thead>
                <tbody>
                  {items.map((p) => {
                    const v = vals[p.key];
                    const ch = v != null && typeof p.value === "number" && p.value ? (v / p.value - 1) * 100 : null;
                    return (
                      <tr key={p.key}>
                        <td>{p.label} <span className="muted small">{p.unit}</span>{p.formula && <div className="muted small" title={p.formula}>formül: {p.formula.slice(0, 40)}</div>}</td>
                        <td className="num">{typeof p.value === "number" ? num(p.value, p.format === "percent" ? 4 : 2) : p.value}</td>
                        <td><NumInput className="sm" value={v ?? null} placeholder="—" onChange={(x) => setVals({ ...vals, [p.key]: x })} /></td>
                        <td className={`num ${ch && ch > 0 ? "up" : ch && ch < 0 ? "down" : ""}`}>{ch !== null ? pct(ch, 2) : ""}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
          ))}
          <Card title="Vade / ödeme iskontoları" sub="Hesap kitabındaki ödeme koşulu tablosu (Hesap Sayfaları'ndan düzenlenir)" pad={false}>
            <table className="tbl compact"><tbody>
              {params.data.payment_rules.map((r: any) => <tr key={r.key}><td>{r.label}</td><td className="num">{pct(r.factor * 100, 3)}</td></tr>)}
            </tbody></table>
          </Card>
        </div>
        <Card title="Etki analizi" sub={preview ? `${preview.count} ürün · senaryo ${scenario}` : "Değer girip 'Etkiyi hesapla'ya basın"} pad={false}>
          {busy && !publish ? <Loading text="Tüm ürünler yeniden hesaplanıyor…" /> : !preview ? <Empty text={changed ? `${changed} parametre değişti` : "Henüz değişiklik yok"} /> : (
            <>
              <div className="card-body grid g3">
                <div><div className="muted small">Ortalama</div><div className="stat-value">{pct(preview.avg_change_pct)}</div></div>
                <div><div className="muted small">En düşük</div><div className="stat-value">{pct(preview.min_change_pct)}</div></div>
                <div><div className="muted small">En yüksek</div><div className="stat-value">{pct(preview.max_change_pct)}</div></div>
              </div>
              <div className="card-body chip-row" style={{ paddingTop: 0 }}>
                {Object.entries(preview.by_design).map(([d, x]: any) => <Badge key={d} color="blue">{d}: {pct(x.avg_change_pct)} ({x.count})</Badge>)}
              </div>
              <div className="table-wrap" style={{ maxHeight: 560, overflowY: "auto" }}>
                <table className="tbl compact">
                  <thead><tr><th>Kod</th><th>Ürün</th><th className="num">Eski $/m</th><th className="num">Yeni $/m</th><th className="num">Değişim</th></tr></thead>
                  <tbody>
                    {preview.rows.map((r: any) => (
                      <tr key={r.key}><td style={{ fontWeight: 600 }}>{r.code}</td><td>{r.product} {r.section}</td>
                        <td className="num">{num(r.old, 4)}</td><td className="num">{num(r.new, 4)}</td>
                        <td className={`num ${r.change_pct > 0 ? "up" : r.change_pct < 0 ? "down" : ""}`}>{pct(r.change_pct)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Card>
      </div>
      {publish && (
        <Modal title="Fiyat listesi yayınla" onClose={() => setPublish(null)}
          footer={<><button className="btn" onClick={() => setPublish(null)}>Vazgeç</button>
            <button className="btn primary" disabled={busy} onClick={doPublish}>{busy ? "Yayınlanıyor…" : "Yayınla"}</button></>}>
          <div className="stack">
            {changed ? <Alert kind="warn">{changed} parametre kalıcı olarak hesap kitabına yazılacak.</Alert> : <Alert>Mevcut parametrelerle yeni bir fiyat listesi sürümü oluşturulacak.</Alert>}
            <Field label="Liste adı"><input className="input" value={publish.name} placeholder="ör. Ocak 2027 bülteni" onChange={(e) => setPublish({ ...publish, name: e.target.value })} /></Field>
            <Field label="Not"><textarea className="input" value={publish.note} onChange={(e) => setPublish({ ...publish, note: e.target.value })} /></Field>
            <label className="check"><input type="checkbox" checked={publish.reprice_quotes} onChange={(e) => setPublish({ ...publish, reprice_quotes: e.target.checked })} />
              Açık kablo tekliflerini (taslak/gönderildi) yeni maliyetle güncelle</label>
          </div>
        </Modal>
      )}
    </>
  );
}

// ---- Fiyat listeleri ---------------------------------------------------------------------------
export function PriceLists() {
  const lists = useLoad<any[]>(() => api.get("/cable/price-lists"), []);
  const [sel, setSel] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const current = sel ?? lists.data?.[0]?.id ?? null;
  const idx = lists.data?.findIndex((x) => x.id === current) ?? -1;
  const prev = idx >= 0 ? lists.data?.[idx + 1]?.id : undefined;
  const items = useLoad<any[]>(() => (current ? api.get(`/cable/price-lists/${current}/items`, { q: dq, compare_to: prev }) : Promise.resolve([])), [current, dq, prev]);
  return (
    <>
      <PageHead title="Fiyat Listeleri" sub="Her eskalasyon yayını yeni bir sürüm oluşturur; bülten olarak Excel'e aktarılabilir." />
      {!lists.data ? <Loading /> : !lists.data.length ? <Card><Empty text="Henüz fiyat listesi yayınlanmadı. Eskalasyon ekranından yayınlayın." /></Card> : (
        <div className="grid" style={{ gridTemplateColumns: "300px 1fr", alignItems: "start" }}>
          <Card pad={false} title="Sürümler">
            <table className="tbl"><tbody>
              {lists.data.map((p) => (
                <tr key={p.id} className="click" onClick={() => setSel(p.id)} style={p.id === current ? { background: "var(--primary-50)" } : undefined}>
                  <td><div style={{ fontWeight: 600 }}>v{p.version} {p.is_current && <Badge color="green">Güncel</Badge>}</div>
                    <div className="small">{p.name}</div><div className="muted small">{dateTime(p.created_at)} · {p.created_by}</div></td>
                </tr>
              ))}
            </tbody></table>
          </Card>
          <Card pad={false} title={lists.data[idx]?.name}
            sub={lists.data[idx] && `LME Cu ${num(lists.data[idx].params?.values?.lme_cu, 0)} · senaryo ${lists.data[idx].params?.scenario} · vade ${lists.data[idx].params?.payment_rule}`}
            actions={<>
              <SearchBox value={q} onChange={setQ} />
              {["USD", "EUR", "TRY"].map((c) => (
                <button key={c} className="btn" onClick={() => openFile(`/cable/price-lists/${current}/export`, { currency: c }, `fiyat_listesi_v${lists.data![idx].version}_${c}.xlsx`)}><Download /> {c}</button>
              ))}
            </>}>
            {items.loading && !items.data ? <Loading /> : (
              <div className="table-wrap" style={{ maxHeight: 640, overflowY: "auto" }}>
                <table className="tbl compact">
                  <thead><tr><th>Kod</th><th>Ürün</th><th>Kesit</th><th className="num">kg/km</th><th className="num">Teklif maliyeti</th><th className="num">Liste fiyatı $/m</th>{prev && <th className="num">Önceki</th>}{prev && <th className="num">Değişim</th>}</tr></thead>
                  <tbody>
                    {items.data?.slice(0, 1500).map((i) => (
                      <tr key={i.key}><td style={{ fontWeight: 600 }}>{i.code} <span className="muted small">{i.design}</span></td><td>{i.product}</td><td>{i.section}</td>
                        <td className="num">{num(i.weight_kg_km, 1)}</td><td className="num">{num(i.costs?.offer, 4)}</td>
                        <td className="num" style={{ fontWeight: 600 }}>{num(i.price, 4)}</td>
                        {prev && <td className="num muted">{num(i.previous, 4)}</td>}
                        {prev && <td className={`num ${i.change_pct > 0 ? "up" : i.change_pct < 0 ? "down" : ""}`}>{pct(i.change_pct)}</td>}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

// ---- Hesap sayfalari ---------------------------------------------------------------------------
const colName = (c: number) => { let s = ""; while (c > 0) { const m = (c - 1) % 26; s = String.fromCharCode(65 + m) + s; c = Math.floor((c - 1) / 26); } return s; };

export function Sheets() {
  const { can } = useSession();
  const run = useRun();
  const book = useLoad<any>(() => api.get("/cable/book"), []);
  const [tab, setTab] = useState<"grid" | "changes" | "book">("grid");
  const [sheet, setSheet] = useState("");
  const [r1, setR1] = useState(1);
  const [c1, setC1] = useState(1);
  const [sel, setSel] = useState<{ r: number; c: number } | null>(null);
  const [edit, setEdit] = useState("");
  const name = sheet || book.data?.sheets?.find((s: any) => s.kind === "param")?.name || book.data?.sheets?.[0]?.name || "";
  const win = useLoad<any>(() => (name ? api.get(`/cable/sheets/${encodeURIComponent(name)}`, { r1, r2: r1 + 59, c1, c2: c1 + 25 }) : Promise.resolve(null)), [name, r1, c1]);
  const changes = useLoad<any[]>(() => (tab === "changes" ? api.get("/cable/changes") : Promise.resolve([])), [tab]);
  const cells = useMemo(() => {
    const m = new Map<string, [number, number, any, string | null]>();
    win.data?.cells.forEach((x: any) => m.set(`${x[0]},${x[1]}`, x));
    return m;
  }, [win.data]);
  const writable = can("cable", true);

  if (book.data && !book.data.loaded) return <><PageHead title="Hesap Sayfaları" /><NoBook /></>;
  if (!book.data) return <Loading />;
  const select = (r: number, c: number) => {
    setSel({ r, c });
    const x = cells.get(`${r},${c}`);
    setEdit(x ? (x[3] ?? (x[2] === null ? "" : String(x[2]))) : "");
  };
  const saveCell = async () => {
    if (!sel) return;
    const ref = `${colName(sel.c)}${sel.r}`;
    if (!(await confirmBox(`${name}!${ref} hücresi "${edit}" olarak değiştirilsin mi? Tüm maliyetler yeniden hesaplanır.`))) return;
    if (await run(() => api.put(`/cable/sheets/${encodeURIComponent(name)}/cells`, { cells: [{ ref, value: edit }], reason: "Hesap sayfası" }), "Hücre kaydedildi")) win.reload();
  };
  const rows = Array.from({ length: 60 }, (_, i) => r1 + i);
  const cols = Array.from({ length: 26 }, (_, i) => c1 + i);
  const meta = book.data.sheets.find((s: any) => s.name === name);

  return (
    <>
      <PageHead title="Hesap Sayfaları" sub={`${book.data.name} · ${book.data.source} · ${book.data.sheets.length} sayfa`}
        actions={writable && <ImportBook onDone={book.reload} />} />
      <Tabs value={tab} onChange={setTab} items={[["grid", "Sayfalar"], ["changes", "Değişiklik geçmişi"], ["book", "Kitap ayarları"]]} />
      {tab === "grid" && (
        <Card pad={false}>
          <div className="card-body stack" style={{ gap: 14 }}>
            <div className="row">
              <Select allowEmpty={false} value={name} onChange={(v) => { setSheet(v); setR1(1); setC1(1); setSel(null); }}
                options={book.data.sheets.map((s: any) => ({ value: s.name, label: `${s.name}${s.hidden ? " (gizli)" : ""}` }))} />
              <span className="muted small">{meta && `${meta.rows} satır × ${meta.cols} sütun`}</span>
              <div style={{ flex: 1 }} />
              <button className="btn sm" disabled={r1 <= 1} onClick={() => setR1(Math.max(1, r1 - 50))}>↑ 50</button>
              <button className="btn sm" onClick={() => setR1(r1 + 50)}>↓ 50</button>
              <button className="btn sm" disabled={c1 <= 1} onClick={() => setC1(Math.max(1, c1 - 20))}>← 20</button>
              <button className="btn sm" onClick={() => setC1(c1 + 20)}>→ 20</button>
              <input className="input sm" style={{ width: 120 }} placeholder="Git: AI7" onKeyDown={(e) => {
                if (e.key !== "Enter") return;
                const m = /^([A-Za-z]{1,3})(\d+)$/.exec((e.target as HTMLInputElement).value.trim());
                if (!m) return;
                const c = m[1].toUpperCase().split("").reduce((s, ch) => s * 26 + ch.charCodeAt(0) - 64, 0);
                const r = Number(m[2]);
                setR1(Math.max(1, r - 5)); setC1(Math.max(1, c - 3)); setTimeout(() => setSel({ r, c }), 300);
              }} />
            </div>
            <div className="formula-bar">
              <input className="input sm cellref" readOnly value={sel ? `${colName(sel.c)}${sel.r}` : ""} />
              <input className="input sm" value={edit} disabled={!sel || !writable} onChange={(e) => setEdit(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && saveCell()} placeholder={sel ? "Değer veya =formül" : "Hücre seçin"} />
              {writable && <button className="btn sm primary" disabled={!sel} onClick={saveCell}><Save size={15} /> Kaydet</button>}
            </div>
          </div>
          {win.loading && !win.data ? <Loading text="Hesaplanıyor…" /> : (
            <div className="sheet" style={{ margin: "0 20px 20px" }}>
              <table>
                <thead><tr><th className="rh" />{cols.map((c) => <th key={c}>{colName(c)}</th>)}</tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r}>
                      <td className="rh">{r}</td>
                      {cols.map((c) => {
                        const x = cells.get(`${r},${c}`);
                        const v = x?.[2];
                        const isErr = typeof v === "string" && v.startsWith("#");
                        const shown = typeof v === "number" ? num(v, Math.abs(v) < 1 ? 6 : 2, 0) : v ?? "";
                        return (
                          <td key={c} className={`${x?.[3] ? "f" : ""} ${isErr ? "err" : ""} ${sel?.r === r && sel?.c === c ? "sel" : ""}`}
                            title={x?.[3] || undefined} onClick={() => select(r, c)}>{String(shown)}</td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
      {tab === "changes" && (
        <Card pad={false} title={<span className="row"><History size={18} /> Değişiklik geçmişi</span>}>
          {!changes.data?.length ? <Empty /> : (
            <table className="tbl compact">
              <thead><tr><th>Zaman</th><th>Kullanıcı</th><th>Sayfa</th><th>Hücre</th><th>Eski</th><th>Yeni</th><th>Açıklama</th></tr></thead>
              <tbody>{changes.data.map((c, i) => <tr key={i}><td className="nowrap">{dateTime(c.at)}</td><td>{c.username}</td><td>{c.sheet}</td><td>{c.cell}</td>
                <td className="muted">{c.old}</td><td style={{ fontWeight: 600 }}>{c.new}</td><td>{c.reason}</td></tr>)}</tbody>
            </table>
          )}
        </Card>
      )}
      {tab === "book" && <BookConfig book={book.data} onSaved={book.reload} />}
    </>
  );
}

function BookConfig({ book, onSaved }: { book: any; onSaved: () => void }) {
  const { can } = useSession();
  const run = useRun();
  const [cfg, setCfg] = useState<any>(book.config);
  const [newP, setNewP] = useState({ key: "", label: "", ref: "", group: "Diğer", unit: "" });
  const writable = can("cable", true);
  const save = async () => { if (await run(() => api.put("/cable/config", cfg), "Ayarlar kaydedildi")) onSaved(); };
  return (
    <div className="grid g2" style={{ alignItems: "start" }}>
      <Card title="Genel" actions={writable && <button className="btn primary" onClick={save}><Save /> Kaydet</button>}>
        <div className="form-grid">
          <Field label="Varsayılan senaryo"><Select allowEmpty={false} value={cfg.default_scenario} onChange={(v) => setCfg({ ...cfg, default_scenario: v })} options={SCEN.map(([value, label]) => ({ value, label }))} /></Field>
          <Field label="Varsayılan vade"><input className="input" value={cfg.default_payment_rule} onChange={(e) => setCfg({ ...cfg, default_payment_rule: e.target.value })} /></Field>
          <Field label="Varsayılan marj (% satış üzerinden)"><NumInput value={cfg.default_margin} onChange={(v) => setCfg({ ...cfg, default_margin: v ?? 0 })} /></Field>
          <Field label="Ek gider oranı" hint="Teklif sayfasındaki sabit ek oran (ör. 0,02)"><NumInput value={cfg.finance?.extra_ratio} onChange={(v) => setCfg({ ...cfg, finance: { ...cfg.finance, extra_ratio: v ?? 0 } })} /></Field>
          <Field label="Ürün grubu marjları" className="span2" hint="Her satır: Ürün adı = marj (ör. NYY = 18)">
            <textarea className="input" rows={6} value={Object.entries(cfg.margins || {}).map(([k, v]) => `${k} = ${v}`).join("\n")}
              onChange={(e) => {
                const m: Record<string, number> = {};
                e.target.value.split("\n").forEach((l) => { const [k, v] = l.split("="); if (k?.trim() && v && !Number.isNaN(Number(v.replace(",", ".")))) m[k.trim()] = Number(v.replace(",", ".")); });
                setCfg({ ...cfg, margins: m });
              }} />
          </Field>
        </div>
      </Card>
      <Card title="Eskalasyon parametreleri" sub="Herhangi bir hücreyi parametre olarak ekleyebilirsiniz" pad={false}
        actions={writable && <button className="btn primary" onClick={save}><Save /> Kaydet</button>}>
        <table className="tbl compact">
          <thead><tr><th>Ad</th><th>Hücre</th><th>Grup</th><th /></tr></thead>
          <tbody>
            {cfg.params.map((p: any, i: number) => (
              <tr key={p.key}><td>{p.label}</td><td className="mono">{p.ref}</td><td className="muted">{p.group}</td>
                <td>{writable && <button className="btn ghost sm" onClick={() => setCfg({ ...cfg, params: cfg.params.filter((_: any, j: number) => j !== i) })}>Kaldır</button>}</td></tr>
            ))}
            {writable && (
              <tr>
                <td><input className="input sm" placeholder="Ad" value={newP.label} onChange={(e) => setNewP({ ...newP, label: e.target.value })} /></td>
                <td><input className="input sm" placeholder="Hammadde!D5" value={newP.ref} onChange={(e) => setNewP({ ...newP, ref: e.target.value })} /></td>
                <td><input className="input sm" placeholder="Grup" value={newP.group} onChange={(e) => setNewP({ ...newP, group: e.target.value })} /></td>
                <td><button className="btn sm" disabled={!newP.label || !newP.ref.includes("!")}
                  onClick={() => { setCfg({ ...cfg, params: [...cfg.params, { ...newP, key: "p_" + newP.ref.replace(/\W/g, "_").toLowerCase(), format: "number" }] }); setNewP({ key: "", label: "", ref: "", group: newP.group, unit: "" }); }}>Ekle</button></td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
