import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Copy, FileDown, Plus, RefreshCw, Save, ShoppingBag, Trash2 } from "lucide-react";
import { api, openFile } from "../api";
import { money, num, today } from "../format";
import { useSession } from "../session";
import {
  Alert, Badge, Card, Field, Loading, Modal, NumInput, PageHead, SearchBox, Select, confirmBox, useDebounced, useLoad, useRun,
  type Option,
} from "../components/ui";
import { LookupInput, refOptions } from "../components/Resource";
import { CURRENCIES, MARGIN_TYPES, MODULE_LABEL, STATUS_COLOR, STATUS_LABEL, VAT_MODES } from "./quoteMeta";

type Line = {
  product_id?: number | null; cable_key?: string; description: string; quantity: number | null; unit: string;
  unit_cost: number | null; margin_type: string; margin_value: number | null; discount_percent: number | null;
  manual_price: number | null; extra: Record<string, any>;
};

const PRODUCT_RES: Record<string, string> = { copper: "copper_products", trade: "trade_products" };

/** Backend'deki calc_line ile ayni formul (anlik gosterim icin). */
function calcLine(module: string, ln: Line) {
  const qty = ln.quantity || 0, cost = ln.unit_cost || 0, m = ln.margin_value || 0, disc = ln.discount_percent || 0;
  let price: number;
  if (ln.manual_price !== null && ln.manual_price !== undefined) price = ln.manual_price;
  else if (ln.margin_type === "percent") price = cost * (1 + m / 100);
  else if (ln.margin_type === "onSales") price = m < 100 ? cost / (1 - m / 100) : cost;
  else if (ln.margin_type === "amountPerKg") price = cost + m * 1000;
  else price = cost + m;
  price *= 1 - disc / 100;
  if (module === "cable") return { price, total: qty * price, cost: qty * cost, weight: (qty / 1000) * (ln.extra?.weight_kg_km || 0) };
  return { price, total: (qty / 1000) * price, cost: (qty / 1000) * cost, weight: qty };
}

const emptyLine = (module: string): Line => ({
  description: "", quantity: null, unit: module === "cable" ? "M" : "KG", unit_cost: null,
  margin_type: module === "cable" ? "onSales" : module === "copper" ? "amountPerTon" : "percent", margin_value: null,
  discount_percent: null, manual_price: null, extra: module === "cable" ? { scenario: "RR", payment_rule: "CASH" } : {},
});

export default function QuoteEditor() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const run = useRun();
  const { can, settings } = useSession();
  const [q, setQ] = useState<any>(null);
  const [saving, setSaving] = useState(false);
  const [contacts, setContacts] = useState<Option[]>([]);
  const [products, setProducts] = useState<any[]>([]);
  const [picker, setPicker] = useState<number | null>(null);
  const [cableMeta, setCableMeta] = useState<any>(null);

  useEffect(() => {
    (async () => {
      if (id) setQ(await api.get(`/quotes/${id}`));
      else {
        const module = sp.get("modul") || "copper";
        const d = await api.get("/quotes/defaults", { module });
        setQ({ ...d, module, number: "", customer: {}, payment_term: d.shipment?.payment_term || "", lines: [emptyLine(module)], notes: "", extra: {} });
      }
    })().catch((e) => run(() => Promise.reject(e)));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const module: string = q?.module || "copper";
  useEffect(() => {
    if (!q) return;
    refOptions("contacts", { type: ["customer", "both"] }).then(setContacts);
    if (module === "granule") api.get("/recipes", { currency: q.currency }).then(setProducts);
    else if (PRODUCT_RES[module]) api.get(`/resources/${PRODUCT_RES[module]}`, { limit: 5000 }).then((r) => setProducts(r.items));
    if (module === "cable") api.get("/cable/params").then(setCableMeta).catch(() => setCableMeta({ error: true }));
  }, [module, !!q]); // eslint-disable-line react-hooks/exhaustive-deps

  const totals = useMemo(() => {
    if (!q) return null;
    let sub = 0, cost = 0, weight = 0;
    const rows = q.lines.map((ln: Line) => { const r = calcLine(module, ln); sub += r.total; cost += r.cost; weight += r.weight; return r; });
    const vat = q.vat_mode === "domestic" ? (sub * (q.vat_rate || 0)) / 100 : 0;
    return { rows, sub, cost, weight, vat, grand: sub + vat, profit: sub - cost };
  }, [q, module]);

  if (!q || !totals) return <Loading />;
  const writable = can(module === "cable" ? "cable" : "trade", true);
  const set = (patch: any) => setQ((x: any) => ({ ...x, ...patch }));
  const setShip = (k: string, v: any) => setQ((x: any) => ({ ...x, shipment: { ...(x.shipment || {}), [k]: v } }));
  const setLine = (i: number, patch: Partial<Line>) => setQ((x: any) => ({ ...x, lines: x.lines.map((l: Line, j: number) => (j === i ? { ...l, ...patch } : l)) }));
  const setLineExtra = (i: number, patch: Record<string, any>) =>
    setQ((x: any) => ({ ...x, lines: x.lines.map((l: Line, j: number) => (j === i ? { ...l, extra: { ...l.extra, ...patch } } : l)) }));

  const fetchCost = async (i: number, ln: Line) => {
    if (module === "cable") {
      if (!ln.cable_key) return;
      const r = await run(() => api.post("/cable/line-cost", { key: ln.cable_key, scenario: ln.extra?.scenario, payment_rule: ln.extra?.payment_rule,
        pack_pct: ln.extra?.pack_pct, freight_pct: ln.extra?.freight_pct, currency: q.currency }));
      if (r) setLine(i, { unit_cost: Number(r.unit_cost.toFixed(6)), extra: { ...ln.extra, weight_kg_km: r.weight_kg_km, code: r.code, price_list_id: r.price_list_id } });
      return;
    }
    if (!ln.product_id) return;
    if (module === "granule") {
      const r = await run(() => api.get("/recipes", { currency: q.currency }));
      const p = r?.find((x: any) => x.id === ln.product_id);
      if (p?.cost_per_kg != null) setLine(i, { unit_cost: Number((p.cost_per_kg * 1000).toFixed(4)) });
      return;
    }
    const r = await run(() => api.get("/quotes/cost", { module, product_id: ln.product_id!, currency: q.currency }));
    if (r) setLine(i, { unit_cost: r.unit_cost });
  };

  const pickProduct = (i: number, p: any) => {
    const ln = { ...q.lines[i] };
    if (module === "cable") {
      ln.cable_key = p.key;
      ln.description = `${p.product || ""} ${p.cores && p.cores !== 1 ? p.cores + "x" : ""}${p.section || ""}`.trim();
      ln.margin_value = ln.margin_value ?? p.margin;
      ln.extra = { ...ln.extra, code: p.code, design: p.design, cross_section: p.section, weight_kg_km: p.weight_kg_km };
    } else {
      ln.product_id = p.id;
      ln.description = p.name + (p.spec ? ` - ${p.spec}` : "");
      if (p.packing_size) ln.extra = { ...ln.extra, packing: p.packing_size };
      if (p.produce_time) ln.extra = { ...ln.extra, delivery_time: p.produce_time };
    }
    setLine(i, ln);
    fetchCost(i, ln);
  };

  const save = async () => {
    if (!q.customer_id) return run(() => Promise.reject(new Error("Müşteri seçin")));
    setSaving(true);
    const body = { ...q, number: q.id ? q.number : q.number_input || "", lines: q.lines.filter((l: Line) => (l.quantity || 0) > 0) };
    const r = await run(() => (q.id ? api.put(`/quotes/${q.id}`, body) : api.post("/quotes", body)), "Teklif kaydedildi");
    setSaving(false);
    if (r) { setQ(r); if (!q.id) nav(`/teklif/${r.id}`, { replace: true }); }
  };
  const setStatus = async (status: string) => {
    const r = await run(() => api.post(`/quotes/${q.id}/status`, { status }), "Durum güncellendi");
    if (r) set({ status: r.status, status_label: r.status_label });
  };
  const copy = async () => { const r = await run(() => api.post(`/quotes/${q.id}/copy`), "Kopya oluşturuldu"); if (r) nav(`/teklif/${r.id}`); };
  const toOrder = async () => {
    if (!(await confirmBox("Bu teklif satış siparişine dönüştürülsün mü? Teklif 'Kazanıldı' olarak işaretlenir."))) return;
    const r = await run(() => api.post(`/quotes/${q.id}/to-order`), "Sipariş oluşturuldu");
    if (r) nav(`/siparis/${r.order_id}`);
  };
  const remove = async () => {
    if (!(await confirmBox(`${q.number} teklifi silinsin mi?`))) return;
    if (await run(() => api.del(`/quotes/${q.id}`), "Teklif silindi")) nav(module === "cable" ? "/kablo/teklifler" : "/ticaret/teklifler");
  };
  const applyTemplate = (name: string) => {
    const t = (settings.shipment_templates?.items || []).find((x: any) => x.name === name);
    if (t) set({ shipment: { ...q.shipment, ...t.info }, payment_term: t.info.payment_term || q.payment_term });
  };
  const priceUnit = module === "cable" ? `${q.currency}/m` : `${q.currency}/TON`;

  return (
    <>
      <PageHead
        title={<span className="row"><button className="btn ghost icon" onClick={() => nav(-1)}><ArrowLeft /></button>
          {q.id ? q.number : `Yeni ${MODULE_LABEL[module]} teklifi`}
          <Badge color="blue">{MODULE_LABEL[module]}</Badge>
          {q.id && <Badge color={STATUS_COLOR[q.status]}>{STATUS_LABEL[q.status]}</Badge>}</span>}
        sub={q.id ? `Oluşturan: ${q.created_by || "–"}` : "Kalemleri ekleyin, kâr marjını belirleyin ve kaydedin."}
        actions={<>
          {q.id && <button className="btn" onClick={() => openFile(`/pdf/quote/${q.id}`)}><FileDown /> PDF</button>}
          {q.id && writable && <button className="btn" onClick={copy}><Copy /> Kopyala</button>}
          {q.id && writable && can("sales", true) && q.status !== "lost" && <button className="btn" onClick={toOrder}><ShoppingBag /> Siparişe dönüştür</button>}
          {writable && <button className="btn primary" onClick={save} disabled={saving}><Save /> {saving ? "Kaydediliyor…" : "Kaydet"}</button>}
        </>} />

      <div className="stack">
        {q.extra?.escalations?.length > 0 && (
          <Alert>Bu teklif eskalasyonla güncellendi: {q.extra.escalations.map((e: any) => `v${e.price_list}: ${money(e.old_total)} → ${money(e.new_total)} ${q.currency}`).join(" · ")}</Alert>
        )}
        <div className="grid g2">
          <Card title="Teklif bilgileri">
            <div className="form-grid">
              <Field label="Teklif no" hint={!q.id ? `Boş bırakılırsa ${q.number || "sıradaki numara"} verilir` : undefined}>
                <input className="input" value={q.id ? q.number : q.number_input || ""} placeholder={q.number}
                  onChange={(e) => set(q.id ? { number: e.target.value } : { number_input: e.target.value })} />
              </Field>
              <Field label="Tarih"><input type="date" className="input" value={q.date || today()} onChange={(e) => set({ date: e.target.value })} /></Field>
              <Field label="Müşteri" required className="span2">
                <Select value={q.customer_id ?? ""} options={contacts} placeholder="Müşteri seçin"
                  onChange={(v) => set({ customer_id: v ? Number(v) : null, customer: {} })} />
              </Field>
              <Field label="Para birimi"><Select allowEmpty={false} value={q.currency} options={CURRENCIES} onChange={(v) => set({ currency: v })} /></Field>
              <Field label="KDV"><Select allowEmpty={false} value={q.vat_mode} options={VAT_MODES} onChange={(v) => set({ vat_mode: v })} /></Field>
              {q.vat_mode === "domestic" && <Field label="KDV oranı (%)"><NumInput value={q.vat_rate} onChange={(v) => set({ vat_rate: v ?? 0 })} /></Field>}
              <Field label="Ödeme şartı"><LookupInput listKey="payment_terms" value={q.payment_term || ""} onChange={(v) => set({ payment_term: v })} /></Field>
              {q.id && (
                <Field label="Durum">
                  <Select allowEmpty={false} value={q.status} onChange={setStatus} options={Object.entries(STATUS_LABEL).map(([value, label]) => ({ value, label }))} />
                </Field>
              )}
            </div>
          </Card>
          <Card title="Sevkiyat ve notlar" actions={(settings.shipment_templates?.items || []).length > 0 && (
            <Select value="" placeholder="Şablondan doldur" onChange={applyTemplate}
              options={(settings.shipment_templates.items as any[]).map((t) => ({ value: t.name, label: t.name }))} />
          )}>
            <div className="form-grid">
              <Field label="Teslim şekli"><LookupInput listKey="incoterms" value={q.shipment?.delivery_term || ""} onChange={(v) => setShip("delivery_term", v)} /></Field>
              <Field label="Yükleme yeri"><LookupInput listKey="loading_places" value={q.shipment?.place_of_loading || ""} onChange={(v) => setShip("place_of_loading", v)} /></Field>
              <Field label="Menşei"><LookupInput listKey="origins" value={q.shipment?.origin || ""} onChange={(v) => setShip("origin", v)} /></Field>
              <Field label="Geçerlilik"><LookupInput listKey="validity_notes" value={q.shipment?.validity_note || ""} onChange={(v) => setShip("validity_note", v)} /></Field>
              <Field label="KDV notu" className="span2"><LookupInput listKey="vat_notes" value={q.shipment?.vat_note || ""} onChange={(v) => setShip("vat_note", v)} /></Field>
              <Field label="Notlar" className="span2"><textarea className="input" value={q.notes || ""} onChange={(e) => set({ notes: e.target.value })} /></Field>
            </div>
          </Card>
        </div>

        {module === "cable" && cableMeta?.error && <Alert kind="warn">Kablo hesap kitabı yüklenmemiş. Kablo &gt; Hesap Sayfaları ekranından Excel dosyanızı içe aktarın.</Alert>}

        <Card title="Kalemler" pad={false} sub={`Maliyet ve fiyat ${priceUnit} cinsinden`}
          actions={writable && <button className="btn" onClick={() => set({ lines: [...q.lines, emptyLine(module)] })}><Plus /> Satır ekle</button>}>
          <div className="table-wrap">
            <table className="tbl lines" style={{ tableLayout: "fixed", minWidth: module === "cable" ? 1060 : 900 }}>
              <thead>
                <tr>
                  <th>Ürün / Açıklama</th>
                  {module === "cable" && <th style={{ width: "15%" }}>Senaryo / Vade</th>}
                  <th className="num" style={{ width: "8%" }}>{module === "cable" ? "Metre" : "KG"}</th>
                  <th className="num" style={{ width: "9%" }}>Maliyet</th>
                  <th style={{ width: "11%" }}>Kâr</th>
                  <th className="num" style={{ width: "6%" }}>İsk. %</th>
                  <th className="num" style={{ width: "8%" }}>Elle fiyat</th>
                  <th className="num" style={{ width: "8%" }}>Fiyat</th>
                  <th className="num" style={{ width: "9%" }}>Tutar</th>
                  <th style={{ width: 44 }} />
                </tr>
              </thead>
              <tbody>
                {q.lines.map((ln: Line, i: number) => {
                  const r = totals.rows[i];
                  return (
                    <tr key={i}>
                      <td>
                        <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                          {module === "cable" ? (
                            <button className="btn sm" onClick={() => setPicker(i)}>{ln.cable_key ? ln.extra?.code || ln.cable_key : "Kablo seç"}</button>
                          ) : (
                            <Select className="sm" value={ln.product_id ?? ""} placeholder="Ürün seç"
                              options={products.map((p) => ({ value: String(p.id), label: p.name }))}
                              onChange={(v) => { const p = products.find((x) => String(x.id) === v); if (p) pickProduct(i, p); }} />
                          )}
                          <button className="btn ghost icon sm" title="Maliyeti yeniden getir" onClick={() => fetchCost(i, ln)}><RefreshCw size={15} /></button>
                        </div>
                        <input className="input sm" style={{ marginTop: 6 }} value={ln.description} placeholder="Açıklama"
                          onChange={(e) => setLine(i, { description: e.target.value })} />
                        <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
                          <input className="input sm" placeholder="Ambalaj" value={ln.extra?.packing || ""} onChange={(e) => setLineExtra(i, { packing: e.target.value })} />
                          <input className="input sm" placeholder="Termin" value={ln.extra?.delivery_time || ""} onChange={(e) => setLineExtra(i, { delivery_time: e.target.value })} />
                        </div>
                      </td>
                      {module === "cable" && (
                        <td>
                          <Select className="sm" allowEmpty={false} value={ln.extra?.scenario || "RR"}
                            options={[{ value: "RR", label: "RR" }, { value: "RR2", label: "AR" }, { value: "AA", label: "AA (Açık)" }]}
                            onChange={(v) => { const n = { ...ln, extra: { ...ln.extra, scenario: v } }; setLine(i, n); fetchCost(i, n); }} />
                          <div style={{ marginTop: 6 }}>
                            <Select className="sm" allowEmpty={false} value={ln.extra?.payment_rule || "CASH"}
                              options={(cableMeta?.payment_rules || [{ key: "CASH", label: "Peşin" }]).map((x: any) => ({ value: x.key, label: x.label }))}
                              onChange={(v) => { const n = { ...ln, extra: { ...ln.extra, payment_rule: v } }; setLine(i, n); fetchCost(i, n); }} />
                          </div>
                          <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
                            <NumInput className="sm" placeholder="Amb. %" value={ln.extra?.pack_pct ?? null} onChange={(v) => setLineExtra(i, { pack_pct: v })} />
                            <NumInput className="sm" placeholder="Nak. %" value={ln.extra?.freight_pct ?? null} onChange={(v) => setLineExtra(i, { freight_pct: v })} />
                          </div>
                        </td>
                      )}
                      <td><NumInput className="sm" value={ln.quantity} dec={3} onChange={(v) => setLine(i, { quantity: v })} /></td>
                      <td><NumInput className="sm" value={ln.unit_cost} dec={6} onChange={(v) => setLine(i, { unit_cost: v })} /></td>
                      <td>
                        <Select className="sm" allowEmpty={false} value={ln.margin_type} options={MARGIN_TYPES} onChange={(v) => setLine(i, { margin_type: v })} />
                        <div style={{ marginTop: 6 }}><NumInput className="sm" value={ln.margin_value} onChange={(v) => setLine(i, { margin_value: v })} /></div>
                      </td>
                      <td><NumInput className="sm" value={ln.discount_percent} onChange={(v) => setLine(i, { discount_percent: v })} /></td>
                      <td><NumInput className="sm" value={ln.manual_price} dec={6} placeholder="—" onChange={(v) => setLine(i, { manual_price: v })} /></td>
                      <td className="num">{num(r.price, module === "cable" ? 4 : 2)}</td>
                      <td className="num" style={{ fontWeight: 600 }}>{num(r.total, 2)}</td>
                      <td>{writable && q.lines.length > 1 && (
                        <button className="btn ghost icon sm" onClick={() => set({ lines: q.lines.filter((_: Line, j: number) => j !== i) })}><Trash2 size={15} /></button>
                      )}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="card-body" style={{ borderTop: "1px solid var(--border)" }}>
            <div className="row between">
              <div className="muted small">
                Ağırlık: <b>{num(totals.weight, 0)} kg</b> · Maliyet: <b>{money(totals.cost, q.currency)}</b> · Kâr: <b className={totals.profit < 0 ? "up" : "down"}>{money(totals.profit, q.currency)}</b>
                {totals.sub > 0 && <> ({num((totals.profit / totals.sub) * 100, 1)}%)</>}
              </div>
              <div className="totals">
                <span className="muted">Ara toplam</span><span className="right">{money(totals.sub, q.currency)}</span>
                <span className="muted">KDV</span><span className="right">{money(totals.vat, q.currency)}</span>
                <span className="grand">Genel toplam</span><span className="grand right">{money(totals.grand, q.currency)}</span>
              </div>
            </div>
          </div>
        </Card>
        {q.id && writable && (
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn danger" onClick={remove}><Trash2 /> Teklifi sil</button>
          </div>
        )}
      </div>
      {picker !== null && <CablePicker currency={q.currency} onClose={() => setPicker(null)} onPick={(p) => { pickProduct(picker, p); setPicker(null); }} />}
    </>
  );
}

export function CablePicker({ onPick, onClose, currency }: { onPick: (p: any) => void; onClose: () => void; currency: string }) {
  const [q, setQ] = useState("");
  const [design, setDesign] = useState("");
  const dq = useDebounced(q);
  const list = useLoad<any>(() => api.get("/cable/products", { q: dq, design, currency, limit: 80 }), [dq, design]);
  return (
    <Modal wide title="Kablo seç" onClose={onClose}>
      <div className="row" style={{ marginBottom: 16 }}>
        <SearchBox value={q} onChange={setQ} placeholder="Kod, ürün veya kesit (ör. NYY 4x16)" />
        <Select value={design} onChange={setDesign} placeholder="Tüm dizaynlar" options={(list.data?.designs || []).map((d: string) => ({ value: d, label: d }))} />
        <span className="muted small">{list.data ? `${list.data.total} ürün` : ""}</span>
      </div>
      {list.loading && !list.data ? <Loading text="Maliyetler hesaplanıyor…" /> : (
        <table className="tbl compact">
          <thead><tr><th>Kod</th><th>Ürün</th><th>Kesit</th><th className="num">kg/km</th><th className="num">Maliyet</th><th className="num">Liste fiyatı</th></tr></thead>
          <tbody>
            {list.data?.items.map((p: any) => (
              <tr key={p.key} className="click" onClick={() => onPick(p)}>
                <td style={{ fontWeight: 600 }}>{p.code} <span className="muted small">{p.design}</span></td>
                <td>{p.product}</td><td>{p.cores && p.cores !== 1 ? `${p.cores}x` : ""}{p.section}</td>
                <td className="num">{num(p.weight_kg_km, 1)}</td>
                <td className="num">{num(p.unit_cost, 4)}</td>
                <td className="num">{num(p.price, 4)} {currency}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Modal>
  );
}
