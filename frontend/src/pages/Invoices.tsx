import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Ban, BookOpen, CheckCircle2, FileDown, FilePlus2, Plus, Printer, Receipt, Save, Trash2, Wallet } from "lucide-react";
import { api, openFile } from "../api";
import { date, money, num, today } from "../format";
import { useSession } from "../session";
import { LookupInput, refOptions } from "../components/Resource";
import { SearchSelect, type SSItem } from "../components/SearchSelect";
import {
  Alert, Badge, Card, Combo, Empty, Field, Loading, Modal, NumInput, PageHead, SearchBox, Seg, Select, confirmBox, useDebounced, useLoad,
  useRun, type Option,
} from "../components/ui";

type Kind = "sales" | "purchase";
const KIND_TITLE: Record<Kind, string> = { sales: "Satış Faturaları", purchase: "Alış Faturaları" };
const KIND_ONE: Record<Kind, string> = { sales: "Satış faturası", purchase: "Alış faturası" };
const KIND_SUB: Record<Kind, string> = { sales: "Kesilen faturalar · cariye borç yazılır", purchase: "Gelen faturalar · cariye alacak yazılır" };
const STATUS_COLOR: Record<string, string> = { open: "blue", partial: "amber", paid: "green", cancelled: "red" };
const CURRENCIES = ["EUR", "USD", "TRY", "GBP", "BGN"];
const VAT_RATES = [0, 1, 9, 10, 20];

const PREFS_KEY = "naropel_invoice_prefs";
const prefs = (): Record<string, any> => { try { return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}"); } catch { return {}; } };
const savePrefs = (p: Record<string, any>) => localStorage.setItem(PREFS_KEY, JSON.stringify({ ...prefs(), ...p }));

const addDays = (iso: string, d: number) => { const x = new Date(iso + "T00:00:00"); x.setDate(x.getDate() + d); return x.toISOString().slice(0, 10); };
const termDays = (term: string) => { const m = /(\d+)\s*(gün|gun|day)/i.exec(term || ""); return m ? Number(m[1]) : null; };

// ---- ortak: cari arama --------------------------------------------------------------------------
let contactCache: any[] | null = null;
async function contacts(): Promise<any[]> {
  if (!contactCache) contactCache = (await api.get("/resources/contacts", { limit: 5000 })).items;
  return contactCache!;
}
const TYPE_LABEL: Record<string, string> = { customer: "Müşteri", supplier: "Tedarikçi", both: "Müşteri + Tedarikçi" };
async function searchContacts(q: string, kind?: Kind): Promise<SSItem[]> {
  const all = await contacts();
  const t = q.toLocaleLowerCase("tr");
  const want = kind === "purchase" ? ["supplier", "both"] : kind === "sales" ? ["customer", "both"] : null;
  return all
    .filter((c) => !t || `${c.company} ${c.code} ${c.city} ${c.country}`.toLocaleLowerCase("tr").includes(t))
    .sort((a, b) => (want ? Number(!want.includes(a.type)) - Number(!want.includes(b.type)) : 0) || a.company.localeCompare(b.company, "tr"))
    .slice(0, 40)
    .map((c) => ({ id: c.id, label: c.company, sub: [TYPE_LABEL[c.type], c.city, c.country, c.default_currency].filter(Boolean).join(" · "), data: c }));
}

export function QuickContact({ name, kind, onClose, onSaved }: { name: string; kind?: Kind; onClose: () => void; onSaved: (c: any) => void }) {
  const run = useRun();
  const [f, setF] = useState({ company: name, type: kind === "purchase" ? "supplier" : "customer", default_currency: "EUR",
    vat_mode: "exportExempt", country: "", tax_no: "", vat_no: "", payment_term: "" });
  const save = async () => {
    const r = await run(() => api.post("/resources/contacts", f), "Cari eklendi");
    if (r) { contactCache = null; onSaved(r); }
  };
  return (
    <Modal title="Yeni cari" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Vazgeç</button><button className="btn primary" onClick={save}>Kaydet</button></>}>
      <div className="form-grid">
        <Field label="Firma adı" required className="span2"><input className="input" autoFocus value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} /></Field>
        <Field label="Tür"><Select allowEmpty={false} value={f.type} onChange={(v) => setF({ ...f, type: v })} options={Object.entries(TYPE_LABEL).map(([value, label]) => ({ value, label }))} /></Field>
        <Field label="Para birimi"><Select allowEmpty={false} value={f.default_currency} onChange={(v) => setF({ ...f, default_currency: v })} options={CURRENCIES.map((c) => ({ value: c, label: c }))} /></Field>
        <Field label="KDV modu"><Select allowEmpty={false} value={f.vat_mode} onChange={(v) => setF({ ...f, vat_mode: v })} options={[{ value: "exportExempt", label: "İhracat (KDV muaf)" }, { value: "domestic", label: "İç piyasa (KDV'li)" }]} /></Field>
        <Field label="Ülke"><input className="input" value={f.country} onChange={(e) => setF({ ...f, country: e.target.value })} /></Field>
        <Field label="Vergi no"><input className="input" value={f.tax_no} onChange={(e) => setF({ ...f, tax_no: e.target.value })} /></Field>
        <Field label="VAT no"><input className="input" value={f.vat_no} onChange={(e) => setF({ ...f, vat_no: e.target.value })} /></Field>
      </div>
      <p className="muted small" style={{ margin: "16px 0 0" }}>Diğer bilgileri sonra Cariler ekranından tamamlayabilirsiniz.</p>
    </Modal>
  );
}

function QuickProduct({ name, onClose, onSaved }: { name: string; onClose: () => void; onSaved: (p: any) => void }) {
  const run = useRun();
  const { lookupOptions } = useSession();
  const [f, setF] = useState({ name, code: "", category: "", unit: "KG", spec: "" });
  const save = async () => {
    const r = await run(() => api.post("/resources/stock_products", f), "Stok kartı eklendi");
    if (r) onSaved(r);
  };
  return (
    <Modal title="Yeni stok kartı" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Vazgeç</button><button className="btn primary" onClick={save}>Kaydet ve seç</button></>}>
      <div className="form-grid">
        <Field label="Ürün adı" required className="span2"><input className="input" autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Stok kodu"><input className="input" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} /></Field>
        <Field label="Birim"><Select allowEmpty={false} value={f.unit} onChange={(v) => setF({ ...f, unit: v })} options={lookupOptions("units")} /></Field>
        <Field label="Grup" className="span2" hint="Ör. Bakır, Granül, Hammadde, Hizmet"><input className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

// ---- tahsilat / odeme penceresi (fatura eslestirmeli) ---------------------------------------------
export function TxModal({ initial, onClose, onSaved }: { initial: Record<string, any>; onClose: () => void; onSaved: () => void }) {
  const run = useRun();
  const { lookupOptions } = useSession();
  const [f, setF] = useState<any>({ kind: "collection", account_id: "", contact_id: "", contact_label: "", amount: null, description: "", date: today(), invoice_id: "", ...initial });
  const accounts = useLoad<any[]>(() => api.get("/finance/accounts/balances"), []);
  const acc = accounts.data?.find((a) => String(a.id) === String(f.account_id));
  const linkable = ["collection", "payment"].includes(f.kind) && f.contact_id;
  const invs = useLoad<any[]>(() => (linkable ? api.get(`/finance/open-invoices/${f.contact_id}`) : Promise.resolve([])), [f.contact_id, f.kind]);
  const invOptions = (invs.data || [])
    .filter((i) => (f.kind === "collection" ? i.kind === "sales" : i.kind === "purchase") && (!acc || i.currency === acc.currency))
    .map((i) => ({ value: String(i.id), label: `${i.number} · ${date(i.date)} · kalan ${money(i.remaining, i.currency)}${i.overdue ? " · vadesi geçti" : ""}` }));
  const chosen = invs.data?.find((i) => String(i.id) === String(f.invoice_id));
  useEffect(() => { // fatura secilince tutar ve uygun hesap
    if (!chosen) return;
    setF((x: any) => ({ ...x, amount: x.amount ?? chosen.remaining,
      account_id: x.account_id || String(accounts.data?.find((a) => a.currency === chosen.currency)?.id || "") }));
  }, [chosen?.id, accounts.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const KIND: [string, string][] = [["collection", "Tahsilat"], ["payment", "Ödeme"], ["income", "Gelir"], ["expense", "Gider"]];
  const save = async () => {
    const body = { ...f, account_id: Number(f.account_id), contact_id: f.contact_id ? Number(f.contact_id) : null, invoice_id: f.invoice_id ? Number(f.invoice_id) : null };
    if (await run(() => api.post("/finance/transactions", body), "İşlem kaydedildi")) onSaved();
  };
  return (
    <Modal title={KIND.find((k) => k[0] === f.kind)?.[1]} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Vazgeç</button><button className="btn primary" onClick={save}>Kaydet</button></>}>
      <div className="form-grid">
        {!initial.invoice_id && <Field label="Tür" className="span2"><Seg value={f.kind} onChange={(v) => setF({ ...f, kind: v, invoice_id: "" })} items={KIND} /></Field>}
        <Field label="Cari" required={["collection", "payment"].includes(f.kind)} className="span2">
          {initial.contact_id ? <input className="input" disabled value={f.contact_label} /> : (
            <SearchSelect value={f.contact_id} label={f.contact_label} search={(q) => searchContacts(q)}
              onPick={(c) => setF({ ...f, contact_id: c.id, contact_label: c.label, invoice_id: "" })} onClear={() => setF({ ...f, contact_id: "", contact_label: "", invoice_id: "" })} />
          )}
        </Field>
        <Field label="Kasa / banka" required><Select value={f.account_id} onChange={(v) => setF({ ...f, account_id: v })}
          options={(accounts.data || []).filter((a) => !chosen || a.currency === chosen.currency).map((a) => ({ value: String(a.id), label: `${a.name} (${a.currency})` }))} /></Field>
        <Field label="Tarih"><input type="date" className="input" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
        {linkable && (
          <Field label="Kapatılacak fatura" className="span2" hint={invOptions.length ? "İsteğe bağlı. Seçilirse fatura ödendi/kısmi olarak işaretlenir." : "Bu carinin açık faturası yok"}>
            {initial.invoice_id ? <input className="input" disabled value={initial.invoice_label} /> : (
              <Select value={f.invoice_id} placeholder="Faturaya bağlama" onChange={(v) => setF({ ...f, invoice_id: v, amount: v ? null : f.amount })} options={invOptions} />
            )}
          </Field>
        )}
        <Field label={`Tutar${acc ? ` (${acc.currency})` : ""}`} required><NumInput value={f.amount} onChange={(v) => setF({ ...f, amount: v })} /></Field>
        <Field label="Dekont no"><input className="input" value={f.ref_no || ""} onChange={(e) => setF({ ...f, ref_no: e.target.value })} /></Field>
        {["income", "expense"].includes(f.kind) && (
          <Field label="Kategori"><Combo value={f.category || ""} onChange={(v) => setF({ ...f, category: v })}
            options={lookupOptions(f.kind === "income" ? "income_categories" : "expense_categories")} /></Field>
        )}
        <Field label="Açıklama" className={["income", "expense"].includes(f.kind) ? "" : "span2"}><input className="input" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

// ---- fatura listesi -------------------------------------------------------------------------------
export function Invoices({ kind }: { kind: Kind }) {
  const nav = useNavigate();
  const { can } = useSession();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const list = useLoad<any>(() => api.get("/invoices", { kind, q: dq, status, date_from: from, date_to: to }), [kind, dq, status, from, to]);
  const writable = can("finance", true) || can(kind === "sales" ? "sales" : "purchasing", true);
  const totals = Object.entries((list.data?.totals || {}) as Record<string, any>);
  return (
    <>
      <PageHead title={KIND_TITLE[kind]} sub={KIND_SUB[kind]}
        actions={writable && <button className="btn primary" onClick={() => nav(`/fatura/yeni?tur=${kind}`)}><Plus /> {kind === "sales" ? "Satış faturası gir" : "Alış faturası gir"}</button>} />
      {totals.length > 0 && (
        <div className="grid g4" style={{ marginBottom: 22 }}>
          {totals.map(([cur, t]) => (
            <div key={cur} className="card stat">
              <div className="stat-label">{t.count} fatura · {cur}</div>
              <div className="stat-value">{money(t.total, cur)}</div>
              <div className="stat-sub">{kind === "sales" ? "Tahsil edilecek" : "Ödenecek"}: <b>{money(t.remaining, cur)}</b>
                {t.overdue > 0 && <> · <span className="up">vadesi geçmiş {money(t.overdue, cur)}</span></>}</div>
            </div>
          ))}
        </div>
      )}
      <Card pad={false} actions={<>
        <Seg value={status} onChange={setStatus} items={[["", "Tümü"], ["unpaid", kind === "sales" ? "Tahsil edilmemiş" : "Ödenmemiş"], ["overdue", "Vadesi geçmiş"], ["paid", "Kapanmış"], ["cancelled", "İptal"]]} />
      </>}>
        <div className="card-body row" style={{ borderBottom: "1px solid var(--border)" }}>
          <SearchBox value={q} onChange={setQ} placeholder="Fatura no, cari, not…" />
          <span className="muted small">Tarih</span>
          <input type="date" className="input" style={{ width: 160 }} value={from} onChange={(e) => setFrom(e.target.value)} />
          <span className="muted">–</span>
          <input type="date" className="input" style={{ width: 160 }} value={to} onChange={(e) => setTo(e.target.value)} />
          <span className="muted small">{list.data ? `${list.data.items.length} fatura` : ""}</span>
        </div>
        {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? (
          <Empty text="Fatura yok">{writable && <button className="btn" style={{ marginTop: 12 }} onClick={() => nav(`/fatura/yeni?tur=${kind}`)}><Plus /> İlk faturayı girin</button>}</Empty>
        ) : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Fatura no</th><th>Tarih</th><th>Vade</th><th>Cari</th><th>Durum</th><th className="num">KDV</th><th className="num">Toplam</th><th className="num">Kalan</th></tr></thead>
              <tbody>{list.data.items.map((i: any) => (
                <tr key={i.id} className="click" onClick={() => nav(`/fatura/${i.id}`)} style={i.cancelled ? { opacity: 0.55 } : undefined}>
                  <td style={{ fontWeight: 600 }}>{i.number}</td>
                  <td>{date(i.date)}</td>
                  <td className={i.overdue ? "up" : "muted"}>{date(i.due_date)}</td>
                  <td>{i.contact}</td>
                  <td><Badge color={STATUS_COLOR[i.status]}>{i.status_label}</Badge> {i.overdue && <Badge color="red">Vadesi geçti</Badge>}</td>
                  <td className="num muted">{money(i.vat_total, i.currency)}</td>
                  <td className="num" style={{ fontWeight: 600 }}>{money(i.grand_total, i.currency)}</td>
                  <td className="num">{i.cancelled ? "–" : money(i.remaining, i.currency)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

// ---- fatura giris / duzenleme -----------------------------------------------------------------------
type Line = { product_id: number | null; product_label: string; description: string; quantity: number | null; unit: string;
  unit_price: number | null; discount_percent: number | null; vat_rate: number };
const emptyLine = (vat: number): Line => ({ product_id: null, product_label: "", description: "", quantity: null, unit: "KG", unit_price: null, discount_percent: null, vat_rate: vat });

function newInvoice(kind: Kind, keep: Record<string, any> = {}) {
  const p = prefs();
  return { id: undefined as number | undefined, kind, number: "", date: keep.date || today(), due_date: "", contact_id: null as number | null, contact_label: "",
    currency: keep.currency || p.currency || "EUR", fx_rate: null as number | null, payment_term: "", stock_effect: p.stock_effect ?? true,
    warehouse_id: p.warehouse_id || "", notes: "", default_vat: 0, lines: [emptyLine(0), emptyLine(0)] as Line[],
    status: "new", cancelled: false, payments: [] as any[], remaining: 0, paid: 0, order_id: null as number | null,
    shipment: {} as Record<string, string> };
}

function calc(lines: Line[]) {
  let sub = 0, disc = 0, vat = 0;
  const rows = lines.map((l) => {
    const gross = (l.quantity || 0) * (l.unit_price || 0);
    const net = Math.round(gross * (1 - (l.discount_percent || 0) / 100) * 100) / 100;
    const v = Math.round(net * (l.vat_rate || 0)) / 100;
    sub += net; disc += gross - net; vat += v;
    return { net, vat: v, total: net + v };
  });
  return { rows, sub, disc, vat, grand: sub + vat };
}

export function InvoiceEditor() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const run = useRun();
  const { can, lookupOptions } = useSession();
  const isNew = !id;
  const [inv, setInv] = useState<any>(() => newInvoice((sp.get("tur") as Kind) || "sales"));
  const [pay, setPay] = useState<{ mode: "none" | "full" | "partial"; account_id: string; date: string; amount: number | null }>({ mode: "none", account_id: "", date: "", amount: null });
  const [loading, setLoading] = useState(!isNew);
  const [quickProduct, setQuickProduct] = useState<{ i: number; name: string } | null>(null);
  const [quickContact, setQuickContact] = useState<string | null>(null);
  const [tx, setTx] = useState(false);
  const [nextNo, setNextNo] = useState("");
  const contactRef = useRef<HTMLInputElement>(null);
  const kind: Kind = inv.kind;
  const writable = (can("finance", true) || can(kind === "sales" ? "sales" : "purchasing", true)) && !inv.cancelled;
  const accounts = useLoad<any[]>(() => api.get("/finance/accounts/balances").catch(() => []), []);
  const [warehouses, setWarehouses] = useState<Option[]>([]);
  useEffect(() => { refOptions("warehouses").then(setWarehouses).catch(() => {}); }, []);

  const load = async (iid: string) => {
    setLoading(true);
    const d = await run(() => api.get(`/invoices/${iid}`));
    if (d) {
      setInv({ ...d, contact_label: d.contact, warehouse_id: d.warehouse_id ? String(d.warehouse_id) : "", due_date: d.due_date || "",
        default_vat: d.lines[0]?.vat_rate ?? 0,
        lines: d.lines.map((l: any) => ({ ...l, product_label: l.product ? `${l.product_code ? l.product_code + " · " : ""}${l.product}` : "" })) });
    }
    setLoading(false);
  };
  useEffect(() => {
    if (id) load(id);
    else {
      setInv(newInvoice((sp.get("tur") as Kind) || "sales"));
      setPay({ mode: "none", account_id: "", date: "", amount: null });
      const cid = sp.get("cari");
      if (cid) contacts().then((all) => { const c = all.find((x) => String(x.id) === cid); if (c) pickContact({ id: c.id, label: c.company, data: c }); });
    }
  }, [id, sp]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (isNew && kind === "sales") api.get("/invoices/next-number").then((r) => setNextNo(r.number)).catch(() => {}); }, [isNew, kind]);

  const t = useMemo(() => calc(inv.lines), [inv.lines]);
  const set = (p: any) => setInv((x: any) => ({ ...x, ...p }));
  const setShip = (k: string, v: string) => setInv((x: any) => ({ ...x, shipment: { ...(x.shipment || {}), [k]: v } }));
  const setLine = (i: number, p: Partial<Line>) => setInv((x: any) => ({ ...x, lines: x.lines.map((l: Line, j: number) => (j === i ? { ...l, ...p } : l)) }));
  const addLine = () => setInv((x: any) => ({ ...x, lines: [...x.lines, emptyLine(x.default_vat)] }));

  const pickContact = (c: SSItem) => {
    const d = c.data || {};
    setInv((x: any) => {
      const vat = d.vat_mode === "domestic" ? 20 : 0;
      const days = termDays(d.payment_term);
      return { ...x, contact_id: c.id, contact_label: c.label, payment_term: d.payment_term || x.payment_term,
        ...(x.id ? {} : { currency: d.default_currency || x.currency, default_vat: vat, lines: x.lines.map((l: Line) => ({ ...l, vat_rate: vat })),
          due_date: days !== null ? addDays(x.date, days) : x.due_date }) };
    });
  };
  const pickProduct = (i: number, p: any) => setLine(i, {
    product_id: p.id, product_label: `${p.code ? p.code + " · " : ""}${p.name}`, unit: (p.unit || "KG").toUpperCase(),
    description: inv.lines[i].description || p.name,
  });
  const searchProducts = async (q: string): Promise<SSItem[]> =>
    (await api.get("/products/search", { q, limit: 40 })).map((p: any) => ({
      id: p.id, label: `${p.code ? p.code + " · " : ""}${p.name}`, sub: `${p.module_label} · ${p.unit || ""}`, data: p }));

  const body = () => ({
    ...inv, warehouse_id: inv.warehouse_id ? Number(inv.warehouse_id) : null, due_date: inv.due_date || null,
    lines: inv.lines.map(({ product_label, ...l }: any) => l),
    payment: isNew && pay.mode !== "none" ? { account_id: Number(pay.account_id), date: pay.date || inv.date, amount: pay.mode === "full" ? Math.round(t.grand * 100) / 100 : pay.amount } : undefined,
  });
  const save = async (andNew = false) => {
    if (isNew && pay.mode !== "none" && !pay.account_id) return run(() => Promise.reject(new Error("Ödeme için kasa/banka hesabı seçin")));
    const r = await run(() => (inv.id ? api.put(`/invoices/${inv.id}`, body()) : api.post("/invoices", body())), `${KIND_ONE[kind]} kaydedildi`);
    if (!r) return;
    savePrefs({ stock_effect: inv.stock_effect, warehouse_id: inv.warehouse_id, currency: inv.currency });
    contactCache = null;
    if (andNew) {
      setInv(newInvoice(kind, { date: inv.date, currency: inv.currency }));
      setPay({ mode: "none", account_id: "", date: "", amount: null });
      if (!isNew) nav(`/fatura/yeni?tur=${kind}`);
      else if (kind === "sales") api.get("/invoices/next-number").then((x) => setNextNo(x.number)).catch(() => {});
      window.scrollTo({ top: 0 });
      setTimeout(() => contactRef.current?.focus(), 50);
    } else if (isNew) nav(`/fatura/${r.id}`, { replace: true });
    else load(String(r.id));
  };
  useEffect(() => { // Ctrl+S kaydet, Ctrl+Enter kaydet ve yeni
    const h = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || !writable) return;
      if (e.key === "s") { e.preventDefault(); save(false); }
      if (e.key === "Enter") { e.preventDefault(); save(true); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });
  const cancelInv = async () => {
    if (!(await confirmBox(`${inv.number} iptal edilsin mi? Cari ve stok kayıtları geri alınır, fatura listede iptal olarak kalır.`))) return;
    if (await run(() => api.post(`/invoices/${inv.id}/cancel`), "Fatura iptal edildi")) load(String(inv.id));
  };
  const delInv = async () => {
    if (!(await confirmBox(`${inv.number} tamamen silinsin mi? Cari ve stok kayıtları da silinir.`))) return;
    if (await run(() => api.del(`/invoices/${inv.id}`), "Fatura silindi")) nav(kind === "sales" ? "/faturalar/satis" : "/faturalar/alis");
  };
  const delPayment = async (p: any) => {
    if (!(await confirmBox(`${date(p.date)} tarihli ${money(p.amount, inv.currency)} hareket silinsin mi?`))) return;
    if (await run(() => api.del(`/finance/transactions/${p.id}`), "Hareket silindi")) load(String(inv.id));
  };

  if (loading) return <Loading />;
  const payAccounts = (accounts.data || []).filter((a) => a.currency === inv.currency);
  return (
    <>
      <PageHead
        title={<span className="row" style={{ gap: 12 }}>
          <button className="btn ghost icon" onClick={() => nav(kind === "sales" ? "/faturalar/satis" : "/faturalar/alis")}><ArrowLeft /></button>
          {isNew ? `Yeni ${KIND_ONE[kind].toLocaleLowerCase("tr")}` : `${KIND_ONE[kind]} ${inv.number}`}
          {!isNew && <Badge color={STATUS_COLOR[inv.status]}>{inv.status_label}</Badge>}
          {inv.overdue && <Badge color="red">Vadesi geçti</Badge>}
        </span>}
        sub={isNew ? <>Faturadaki bilgileri girin. <span className="kbd">Ctrl</span>+<span className="kbd">Enter</span> kaydedip yeni faturaya geçer.</> : `${inv.contact} · ${date(inv.date)} · giren: ${inv.username || "–"}`}
        actions={!isNew && <>
          <Link className="btn" to={`/cari-hesaplar/${inv.contact_id}`}><BookOpen /> Cari ekstre</Link>
          {kind === "sales" && <button className="btn" onClick={() => openFile(`/pdf/invoice/${inv.id}`)}><FileDown /> PDF</button>}
          {writable && inv.remaining > 0 && can("finance", true) && <button className="btn" onClick={() => setTx(true)}><Wallet /> {kind === "sales" ? "Tahsilat ekle" : "Ödeme ekle"}</button>}
          {writable && <button className="btn danger" onClick={cancelInv}><Ban /> İptal et</button>}
          {(writable || inv.cancelled) && can("finance", true) && <button className="btn danger" onClick={delInv}><Trash2 /> Sil</button>}
        </>} />
      {inv.cancelled && <div style={{ marginBottom: 18 }}><Alert kind="warn">Bu fatura iptal edilmiş; cari ve stok kayıtları geri alındı.</Alert></div>}

      <div className="grid g2" style={{ gridTemplateColumns: "minmax(0, 1.25fr) minmax(0, 1fr)" }}>
        <Card title="Fatura bilgileri">
          <div className="form-grid">
            {isNew && (
              <Field label="Fatura türü" className="span2">
                <Seg value={kind} onChange={(v) => set({ kind: v })}
                  items={[["sales", "Satış (kesilen)"], ["purchase", "Alış (gelen)"]]} />
              </Field>
            )}
            <Field label={kind === "sales" ? "Müşteri" : "Tedarikçi"} required className="span2">
              {writable ? (
                <SearchSelect inputRef={contactRef} autoFocus={isNew} value={inv.contact_id} label={inv.contact_label} search={(q) => searchContacts(q, kind)}
                  placeholder="Cari adı yazın…" onPick={pickContact} onCreate={(name) => setQuickContact(name)} createLabel="Yeni cari ekle"
                  onClear={() => set({ contact_id: null, contact_label: "" })} />
              ) : <input className="input" disabled value={inv.contact_label} />}
            </Field>
            <Field label="Fatura no" required={kind === "purchase"}
              hint={kind === "sales" ? (isNew ? `Boş bırakılırsa ${nextNo || "sıradaki numara"} verilir` : undefined) : "Tedarikçinin fatura numarası"}>
              <input className="input" disabled={!writable} value={inv.number} onChange={(e) => set({ number: e.target.value })} />
            </Field>
            <Field label="Fatura tarihi" required>
              <input type="date" className="input" disabled={!writable} value={inv.date}
                onChange={(e) => { const d = e.target.value; const days = termDays(inv.payment_term); set({ date: d, ...(days !== null && isNew ? { due_date: addDays(d, days) } : {}) }); }} />
            </Field>
            <Field label="Vade tarihi">
              <input type="date" className="input" disabled={!writable} value={inv.due_date} onChange={(e) => set({ due_date: e.target.value })} />
              {writable && <div className="quick-due">
                {[0, 30, 45, 60, 90].map((d) => <button key={d} type="button" onClick={() => set({ due_date: addDays(inv.date, d) })}>{d ? `${d} gün` : "Peşin"}</button>)}
              </div>}
            </Field>
            <Field label="Ödeme şartı"><input className="input" disabled={!writable} list="pt-list" value={inv.payment_term} onChange={(e) => set({ payment_term: e.target.value })} />
              <datalist id="pt-list">{lookupOptions("payment_terms").map((o) => <option key={o.value} value={o.value} />)}</datalist></Field>
            <Field label="Para birimi"><Select allowEmpty={false} value={inv.currency} onChange={(v) => set({ currency: v })} options={CURRENCIES.map((c) => ({ value: c, label: c }))} /></Field>
            <Field label="Kur (1 birim = TL)" hint="İsteğe bağlı, fatura tarihindeki kur">
              <NumInput value={inv.fx_rate} disabled={!writable || inv.currency === "TRY"} onChange={(v) => set({ fx_rate: v })} />
            </Field>
          </div>
        </Card>

        <div className="stack">
          {kind === "sales" && (
            <Card title="Sevkiyat" sub="PDF'teki sevkiyat kutusuna ve KDV notuna basılır. Faturanın siparişi bir tekliften geldiyse boş alanlar tekliften alınır.">
              <fieldset disabled={!writable} style={{ border: 0, padding: 0, margin: 0 }}>
                <div className="form-grid">
                  <Field label="Yükleme yeri"><LookupInput listKey="loading_places" value={inv.shipment?.place_of_loading || ""} onChange={(v) => setShip("place_of_loading", v)} /></Field>
                  <Field label="Teslim şekli"><LookupInput listKey="incoterms" value={inv.shipment?.delivery_term || ""} onChange={(v) => setShip("delivery_term", v)} /></Field>
                  <Field label="Menşei"><LookupInput listKey="origins" value={inv.shipment?.origin || ""} onChange={(v) => setShip("origin", v)} /></Field>
                  <Field label="Brüt ağırlık (kg)" hint="Net ağırlık satırlardan hesaplanır">
                    <input className="input" value={inv.shipment?.gross_weight_kg || ""} onChange={(e) => setShip("gross_weight_kg", e.target.value)} /></Field>
                  <Field label="KDV notu" className="span2"><LookupInput listKey="vat_notes" value={inv.shipment?.vat_note || ""} onChange={(v) => setShip("vat_note", v)} /></Field>
                </div>
              </fieldset>
            </Card>
          )}
          <Card title="Stok">
            <label className="check"><input type="checkbox" disabled={!writable} checked={inv.stock_effect} onChange={(e) => set({ stock_effect: e.target.checked })} />
              {kind === "sales" ? "Stoktan düş (satılan miktarlar)" : "Stoğa ekle (alınan miktarlar)"}</label>
            {inv.stock_effect && (
              <div style={{ marginTop: 14 }}>
                <Field label="Depo"><Select value={inv.warehouse_id} placeholder="Varsayılan depo" onChange={(v) => set({ warehouse_id: v })} options={warehouses} /></Field>
              </div>
            )}
            <p className="muted small" style={{ margin: "12px 0 0" }}>Yalnızca stok kartı seçilen satırlar stoğa işlenir. Eski faturalar için stok hareketi istemiyorsanız kapatın.</p>
          </Card>
          {isNew ? (
            <Card title={kind === "sales" ? "Tahsilat durumu" : "Ödeme durumu"}>
              <Seg value={pay.mode} onChange={(v) => setPay({ ...pay, mode: v, account_id: pay.account_id || String(payAccounts[0]?.id || "") })}
                items={[["none", kind === "sales" ? "Tahsil edilmedi" : "Ödenmedi"], ["full", "Tamamı ödendi"], ["partial", "Kısmen"]]} />
              {pay.mode !== "none" && (
                <div className="form-grid" style={{ marginTop: 16 }}>
                  <Field label="Kasa / banka" required className="span2"><Select value={pay.account_id} onChange={(v) => setPay({ ...pay, account_id: v })}
                    options={payAccounts.map((a) => ({ value: String(a.id), label: a.name }))} placeholder={payAccounts.length ? "Seçin" : `${inv.currency} hesabı yok`} /></Field>
                  <Field label="Ödeme tarihi"><input type="date" className="input" value={pay.date || inv.date} onChange={(e) => setPay({ ...pay, date: e.target.value })} /></Field>
                  <Field label="Tutar">{pay.mode === "full" ? <input className="input num" disabled value={money(t.grand, inv.currency)} />
                    : <NumInput value={pay.amount} onChange={(v) => setPay({ ...pay, amount: v })} />}</Field>
                </div>
              )}
            </Card>
          ) : (
            <Card title={kind === "sales" ? "Tahsilatlar" : "Ödemeler"} pad={false}
              sub={inv.cancelled ? undefined : `Ödenen ${money(inv.paid, inv.currency)} · kalan ${money(inv.remaining, inv.currency)}`}>
              {!inv.payments.length ? <Empty text="Henüz ödeme yok" /> : (
                <table className="tbl compact"><tbody>{inv.payments.map((p: any) => (
                  <tr key={p.id}><td>{date(p.date)}</td><td className="muted">{p.account}</td><td className="num" style={{ fontWeight: 600 }}>{money(p.amount, inv.currency)}</td>
                    <td style={{ width: 40 }}>{can("finance", true) && <button className="btn ghost icon sm" title="Sil" onClick={() => delPayment(p)}><Trash2 size={14} /></button>}</td></tr>
                ))}</tbody></table>
              )}
            </Card>
          )}
        </div>
      </div>

      <div style={{ height: 22 }} />
      <Card title="Fatura satırları" pad={false} sub="Ürünü yazarak arayın; listede yoksa yeni stok kartı ekleyin. Hizmet/masraf satırları için ürün seçmeden açıklama yazmanız yeterli."
        actions={writable && <div className="row">
          <span className="muted small">Varsayılan KDV</span>
          <Select className="sm" allowEmpty={false} value={String(inv.default_vat)} options={VAT_RATES.map((v) => ({ value: String(v), label: `%${v}` }))}
            onChange={(v) => set({ default_vat: Number(v), lines: inv.lines.map((l: Line) => ({ ...l, vat_rate: Number(v) })) })} />
        </div>}>
        <div className="table-wrap">
          <table className="tbl inv-lines" style={{ tableLayout: "fixed", minWidth: 1020 }}>
            <thead><tr>
              <th style={{ width: "24%" }}>Ürün / stok kartı</th><th>Açıklama</th><th className="num" style={{ width: "9%" }}>Miktar</th>
              <th style={{ width: 92 }}>Birim</th><th className="num" style={{ width: "10%" }}>Birim fiyat</th><th className="num" style={{ width: 72 }}>İsk. %</th>
              <th style={{ width: 82 }}>KDV</th><th className="num" style={{ width: "11%" }}>Tutar</th><th style={{ width: 40 }} />
            </tr></thead>
            <tbody>{inv.lines.map((l: Line, i: number) => (
              <tr key={i}>
                <td>{writable ? (
                  <SearchSelect value={l.product_id} label={l.product_label} search={searchProducts} placeholder="Ürün ara…"
                    onPick={(p) => pickProduct(i, p.data)} onClear={() => setLine(i, { product_id: null, product_label: "" })}
                    onCreate={(name) => setQuickProduct({ i, name })} createLabel="Yeni stok kartı" />
                ) : <span>{l.product_label || "–"}</span>}</td>
                <td><input className="input" disabled={!writable} value={l.description} placeholder="Açıklama" onChange={(e) => setLine(i, { description: e.target.value })} /></td>
                <td><NumInput dec={4} disabled={!writable} value={l.quantity} onChange={(v) => setLine(i, { quantity: v })} /></td>
                <td><Select allowEmpty={false} value={l.unit} options={lookupOptions("units")} onChange={(v) => setLine(i, { unit: v })} /></td>
                <td><NumInput dec={6} disabled={!writable} value={l.unit_price} onChange={(v) => setLine(i, { unit_price: v })} /></td>
                <td><NumInput dec={2} disabled={!writable} value={l.discount_percent} placeholder="0" onChange={(v) => setLine(i, { discount_percent: v })} /></td>
                <td><Select allowEmpty={false} value={String(l.vat_rate)} onChange={(v) => setLine(i, { vat_rate: Number(v) })}
                  options={[...new Set([...VAT_RATES, l.vat_rate])].map((v) => ({ value: String(v), label: `%${v}` }))} /></td>
                <td className="num" style={{ fontWeight: 600 }}>{t.rows[i].net ? num(t.rows[i].net, 2) : "–"}</td>
                <td>{writable && inv.lines.length > 1 && <button className="btn ghost icon sm" tabIndex={-1} title="Satırı sil"
                  onClick={() => set({ lines: inv.lines.filter((_: Line, j: number) => j !== i) })}><Trash2 size={15} /></button>}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <div className="card-body row between" style={{ borderTop: "1px solid var(--border)", alignItems: "flex-start" }}>
          <div className="stack" style={{ gap: 14, flex: 1, minWidth: 280, maxWidth: 560 }}>
            {writable && <div><button className="btn" onClick={addLine}><Plus /> Satır ekle</button></div>}
            <Field label="Not"><textarea className="input" rows={2} disabled={!writable} value={inv.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
          </div>
          <div className="totals">
            <span className="muted">Ara toplam</span><span className="right">{money(t.sub, inv.currency)}</span>
            {t.disc > 0.004 && <><span className="muted">İskonto</span><span className="right">−{money(t.disc, inv.currency)}</span></>}
            <span className="muted">KDV</span><span className="right">{money(t.vat, inv.currency)}</span>
            <span className="grand">Genel toplam</span><span className="grand right">{money(t.grand, inv.currency)}</span>
          </div>
        </div>
      </Card>

      {writable && (
        <div className="sticky-foot">
          {isNew && <button className="btn" onClick={() => save(true)}><FilePlus2 /> Kaydet ve yeni fatura</button>}
          <button className="btn primary" onClick={() => save(false)}><Save /> Kaydet</button>
        </div>
      )}

      {quickProduct && <QuickProduct name={quickProduct.name} onClose={() => setQuickProduct(null)}
        onSaved={(p) => { pickProduct(quickProduct.i, p); setQuickProduct(null); }} />}
      {quickContact !== null && <QuickContact name={quickContact} kind={kind} onClose={() => setQuickContact(null)}
        onSaved={(c) => { pickContact({ id: c.id, label: c.company, data: c }); setQuickContact(null); }} />}
      {tx && <TxModal onClose={() => setTx(false)} onSaved={() => { setTx(false); load(String(inv.id)); }}
        initial={{ kind: kind === "sales" ? "collection" : "payment", contact_id: inv.contact_id, contact_label: inv.contact, invoice_id: String(inv.id),
          invoice_label: `${inv.number} · kalan ${money(inv.remaining, inv.currency)}`, amount: inv.remaining,
          account_id: String(payAccounts[0]?.id || "") }} />}
    </>
  );
}

// ---- cari hesaplar ---------------------------------------------------------------------------------
export function ContactAccounts() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [onlyOpen, setOnlyOpen] = useState(false);
  const list = useLoad<any[]>(() => api.get("/finance/contacts-summary", { q: dq, only_open: onlyOpen }), [dq, onlyOpen]);
  const totals = useMemo(() => {
    const t: Record<string, { rec: number; pay: number; overdue: number }> = {};
    for (const c of list.data || []) for (const b of c.balances) {
      const x = (t[b.currency] ||= { rec: 0, pay: 0, overdue: 0 });
      if (b.balance > 0) x.rec += b.balance; else x.pay -= b.balance;
      if (b.overdue > 0) x.overdue += b.overdue;
    }
    return Object.entries(t);
  }, [list.data]);
  return (
    <>
      <PageHead title="Cari Hesaplar" sub="Müşteri ve tedarikçi bakiyeleri. Pozitif bakiye: cari bize borçlu · negatif: biz cariye borçluyuz." />
      {totals.length > 0 && (
        <div className="grid g4" style={{ marginBottom: 22 }}>
          {totals.map(([cur, x]) => (
            <div key={cur} className="card stat">
              <div className="stat-label">{cur}</div>
              <div className="stat-value" style={{ fontSize: "1.3rem" }}>Alacak {money(x.rec, cur)}</div>
              <div className="stat-sub">Borç: <b>{money(x.pay, cur)}</b>{x.overdue > 0 && <> · <span className="up">vadesi geçmiş {money(x.overdue, cur)}</span></>}</div>
            </div>
          ))}
        </div>
      )}
      <Card pad={false} actions={<label className="check"><input type="checkbox" checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} /> Yalnızca bakiyesi olanlar</label>}>
        <div className="card-body row" style={{ borderBottom: "1px solid var(--border)" }}>
          <SearchBox value={q} onChange={setQ} placeholder="Cari adı veya kodu…" />
          <span className="muted small">{q ? "Hareketi olmayan cariler de aranır" : "Hareketi olan cariler listelenir"}</span>
        </div>
        {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty text="Cari hareketi yok. Fatura veya açılış bakiyesi girdikçe burada görünür." /> : (
          <table className="tbl">
            <thead><tr><th>Cari</th><th>Tür</th><th className="num">Borç</th><th className="num">Alacak</th><th className="num">Bakiye</th><th className="num">Vadesi geçmiş</th><th>Son hareket</th></tr></thead>
            <tbody>{list.data.map((c) => (
              <tr key={c.contact_id} className="click" onClick={() => nav(`/cari-hesaplar/${c.contact_id}`)}>
                <td style={{ fontWeight: 600 }}>{c.company}{c.code && <span className="muted small"> · {c.code}</span>}</td>
                <td className="muted small">{TYPE_LABEL[c.type]}</td>
                {c.balances.length ? <>
                  <td className="num cur-lines">{c.balances.map((b: any) => <div key={b.currency}>{money(b.debit, b.currency)}</div>)}</td>
                  <td className="num cur-lines">{c.balances.map((b: any) => <div key={b.currency}>{money(b.credit, b.currency)}</div>)}</td>
                  <td className="num cur-lines" style={{ fontWeight: 650 }}>{c.balances.map((b: any) => <div key={b.currency} className={b.balance < 0 ? "up" : ""}>{money(b.balance, b.currency)}</div>)}</td>
                  <td className="num cur-lines">{c.balances.map((b: any) => <div key={b.currency} className={b.overdue ? "up" : "muted"}>{b.overdue ? money(b.overdue, b.currency) : "–"}</div>)}</td>
                </> : <td colSpan={4} className="muted small">Hareket yok</td>}
                <td className="muted">{date(c.last_date)}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}

export function Statement() {
  const { id } = useParams();
  const nav = useNavigate();
  const run = useRun();
  const { can } = useSession();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [cur, setCur] = useState("");
  const st = useLoad<any>(() => api.get(`/finance/statement/${id}`, { date_from: from, date_to: to, currency: cur }), [id, from, to, cur]);
  const [entry, setEntry] = useState<any>(null);
  const [tx, setTx] = useState<string | null>(null);
  const write = can("finance", true);
  const c = st.data?.contact;
  const saveEntry = async () => {
    const amount = entry.amount || 0;
    const body = { kind: entry.kind, contact_id: Number(id), currency: entry.currency, date: entry.date, description: entry.description,
      debit: entry.side === "debit" ? amount : 0, credit: entry.side === "credit" ? amount : 0 };
    if (await run(() => api.post("/finance/ledger-entries", body), "Kayıt eklendi")) { setEntry(null); st.reload(); }
  };
  const delEntry = async (r: any) => {
    if (!(await confirmBox(`"${r.description}" kaydı silinsin mi?`))) return;
    if (await run(() => api.del(`/finance/ledger-entries/${r.id}`), "Kayıt silindi")) st.reload();
  };
  const currencies = st.data?.summary.map((s: any) => s.currency) || [];
  const newEntry = (kind: string) => setEntry({ kind, side: "debit", amount: null, currency: currencies[0] || "EUR",
    date: kind === "opening" ? "" : today(), description: kind === "opening" ? "Açılış / devir bakiyesi" : "" });
  if (!st.data) return <Loading />;
  return (
    <>
      <PageHead
        title={<span className="row" style={{ gap: 12 }}><button className="btn ghost icon no-print" onClick={() => nav("/cari-hesaplar")}><ArrowLeft /></button>Cari ekstre · {c.company}</span>}
        sub={[c.code, c.address, c.city, c.country, c.tax_no && `VKN ${c.tax_no}`, c.vat_no && `VAT ${c.vat_no}`].filter(Boolean).join(" · ") || undefined}
        actions={<>
          {can("sales", true) && <Link className="btn" to={`/fatura/yeni?tur=sales&cari=${id}`}><Receipt /> Satış faturası</Link>}
          {can("purchasing", true) && <Link className="btn" to={`/fatura/yeni?tur=purchase&cari=${id}`}><Receipt /> Alış faturası</Link>}
          {write && <button className="btn" onClick={() => setTx("collection")}><Wallet /> Tahsilat</button>}
          {write && <button className="btn" onClick={() => setTx("payment")}><Wallet /> Ödeme</button>}
          {write && <button className="btn" onClick={() => newEntry("manual")}><Plus /> Cari fiş</button>}
          {write && <button className="btn" onClick={() => newEntry("opening")}><CheckCircle2 /> Açılış bakiyesi</button>}
          <button className="btn" onClick={() => window.print()}><Printer /> Yazdır</button>
        </>} />
      <div className="grid g4" style={{ marginBottom: 22 }}>
        {st.data.summary.map((s: any) => (
          <div key={s.currency} className="card stat">
            <div className="stat-label">{s.currency} bakiye {s.closing > 0 ? "(cari borçlu)" : s.closing < 0 ? "(biz borçluyuz)" : ""}</div>
            <div className={`stat-value ${s.closing < 0 ? "up" : ""}`}>{money(s.closing, s.currency)}</div>
            <div className="stat-sub">{from && <>Devir {money(s.opening, s.currency)} · </>}Borç {money(s.debit, s.currency)} · Alacak {money(s.credit, s.currency)}</div>
          </div>
        ))}
      </div>
      <Card title="Hareketler" pad={false} actions={<div className="row no-print">
        {currencies.length > 1 && <Seg value={cur} onChange={setCur} items={[["", "Tümü"], ...currencies.map((x: string) => [x, x] as [string, string])]} />}
        <input type="date" className="input" style={{ width: 160 }} value={from} onChange={(e) => setFrom(e.target.value)} title="Başlangıç" />
        <span className="muted">–</span>
        <input type="date" className="input" style={{ width: 160 }} value={to} onChange={(e) => setTo(e.target.value)} title="Bitiş" />
      </div>}>
        {!st.data.rows.length ? <Empty text="Bu dönemde hareket yok" /> : (
          <table className="tbl">
            <thead><tr><th>Tarih</th><th>Tür</th><th>Belge</th><th>Açıklama</th><th>Vade</th><th className="num">Borç</th><th className="num">Alacak</th><th className="num">Bakiye</th><th className="no-print" /></tr></thead>
            <tbody>
              {from && st.data.summary.map((s: any) => (
                <tr key={"o" + s.currency} style={{ background: "var(--surface-2)" }}><td colSpan={7} className="muted">Devir ({date(from)} öncesi)</td>
                  <td className="num" style={{ fontWeight: 600 }}>{money(s.opening, s.currency)}</td><td className="no-print" /></tr>
              ))}
              {st.data.rows.map((r: any) => (
                <tr key={r.id} className={r.ref_type === "invoice" ? "click" : ""} onClick={() => r.ref_type === "invoice" && nav(`/fatura/${r.ref_id}`)}>
                  <td className="nowrap">{date(r.date)}</td>
                  <td><Badge color={r.ref_type === "invoice" ? "blue" : r.ref_type === "tx" ? "green" : ""}>{r.ref_label}</Badge></td>
                  <td style={{ fontWeight: r.ref_type === "invoice" ? 600 : 400 }}>{r.doc}</td>
                  <td>{r.description}</td>
                  <td className="muted nowrap">{r.due_date ? date(r.due_date) : ""}</td>
                  <td className="num">{r.debit ? money(r.debit, r.currency) : ""}</td>
                  <td className="num">{r.credit ? money(r.credit, r.currency) : ""}</td>
                  <td className={`num ${r.balance < 0 ? "up" : ""}`} style={{ fontWeight: 600 }}>{money(r.balance, r.currency)}</td>
                  <td className="no-print" style={{ width: 40 }}>{write && r.deletable && <button className="btn ghost icon sm" title="Sil" onClick={(e) => { e.stopPropagation(); delEntry(r); }}><Trash2 size={14} /></button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {entry && (
        <Modal title={entry.kind === "opening" ? "Açılış / devir bakiyesi" : "Cari fiş"} onClose={() => setEntry(null)}
          footer={<><button className="btn" onClick={() => setEntry(null)}>Vazgeç</button><button className="btn primary" onClick={saveEntry}>Kaydet</button></>}>
          {entry.kind === "opening" && <div style={{ marginBottom: 16 }}><Alert>Sisteme girmediğiniz eski dönemden kalan bakiyeyi tek kalemde girin. Tarihi, girdiğiniz ilk faturadan önceki bir gün yapın.</Alert></div>}
          <div className="form-grid">
            <Field label="Yön" className="span2"><Seg value={entry.side} onChange={(v) => setEntry({ ...entry, side: v })}
              items={[["debit", "Borç (cari bize borçlu)"], ["credit", "Alacak (biz cariye borçluyuz)"]]} /></Field>
            <Field label="Tutar" required><NumInput value={entry.amount} onChange={(v) => setEntry({ ...entry, amount: v })} /></Field>
            <Field label="Para birimi"><Select allowEmpty={false} value={entry.currency} onChange={(v) => setEntry({ ...entry, currency: v })} options={CURRENCIES.map((x) => ({ value: x, label: x }))} /></Field>
            <Field label="Tarih" required><input type="date" className="input" value={entry.date} onChange={(e) => setEntry({ ...entry, date: e.target.value })} /></Field>
            <Field label="Açıklama"><input className="input" value={entry.description} onChange={(e) => setEntry({ ...entry, description: e.target.value })} /></Field>
          </div>
        </Modal>
      )}
      {tx && <TxModal initial={{ kind: tx, contact_id: Number(id), contact_label: c.company }} onClose={() => setTx(null)} onSaved={() => { setTx(null); st.reload(); }} />}
    </>
  );
}
