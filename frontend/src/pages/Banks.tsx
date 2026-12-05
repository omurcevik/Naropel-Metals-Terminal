import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, ArrowLeftRight, Building2, Copy, ListPlus, Pencil, Plus, Printer, Save, Trash2, Wallet, X } from "lucide-react";
import { api } from "../api";
import { date, money, today } from "../format";
import { useSession } from "../session";
import { SearchSelect, type SSItem } from "../components/SearchSelect";
import {
  Alert, Badge, Card, Combo, Empty, Field, Loading, Modal, NumInput, PageHead, SearchBox, Select, Seg, Tabs, confirmBox, useDebounced,
  useLoad, useRun, useToast,
} from "../components/ui";
import { TxModal } from "./Invoices";

const CURRENCIES = ["EUR", "USD", "TRY", "GBP", "BGN"];
const KIND_COLOR: Record<string, string> = { collection: "green", income: "green", transfer_in: "teal", payment: "red", expense: "red", transfer_out: "amber" };

let contactList: any[] | null = null;
async function searchContacts(q: string): Promise<SSItem[]> {
  if (!contactList) contactList = (await api.get("/resources/contacts", { limit: 5000 })).items;
  const t = q.toLocaleLowerCase("tr");
  return contactList!.filter((c) => !t || `${c.company} ${c.code}`.toLocaleLowerCase("tr").includes(t)).slice(0, 40)
    .map((c) => ({ id: c.id, label: c.company, sub: [c.city, c.country].filter(Boolean).join(" · ") }));
}

// ---- hesap formu ----------------------------------------------------------------------------------
function AccountForm({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved: (a: any) => void }) {
  const run = useRun();
  const [f, setF] = useState<any>({ name: "", kind: "bank", currency: "EUR", bank_name: "", branch: "", account_no: "", iban: "", swift: "",
    opening_balance: null, opening_date: "", show_on_documents: false, notes: "", active: true, ...initial });
  const set = (p: any) => setF({ ...f, ...p });
  const save = async () => {
    const body = { ...f, opening_date: f.opening_date || null, opening_balance: f.opening_balance ?? 0 };
    const r = await run(() => (f.id ? api.put(`/resources/accounts/${f.id}`, body) : api.post("/resources/accounts", body)), "Hesap kaydedildi");
    if (r) onSaved(r);
  };
  const bank = f.kind === "bank";
  return (
    <Modal title={f.id ? `Hesabı düzenle · ${initial.name}` : "Yeni kasa / banka hesabı"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Vazgeç</button><button className="btn primary" onClick={save}>Kaydet</button></>}>
      <div className="form-grid">
        <Field label="Tür" className="span2"><Seg value={f.kind} onChange={(v) => set({ kind: v })} items={[["bank", "Banka hesabı"], ["cash", "Kasa"]]} /></Field>
        {bank && <Field label="Banka" required><input className="input" autoFocus value={f.bank_name} placeholder="Ör. Ziraat Bankası"
          onChange={(e) => set({ bank_name: e.target.value, ...(!f.id && (!f.name || f.name === `${f.bank_name} ${f.currency}`.trim()) ? { name: `${e.target.value} ${f.currency}`.trim() } : {}) })} /></Field>}
        <Field label="Para birimi"><Select allowEmpty={false} value={f.currency} options={CURRENCIES.map((c) => ({ value: c, label: c }))}
          onChange={(v) => set({ currency: v, ...(!f.id && f.name === `${f.bank_name} ${f.currency}`.trim() ? { name: `${f.bank_name} ${v}`.trim() } : {}) })} /></Field>
        <Field label="Hesap adı" required className={bank ? "" : "span2"} hint="Listelerde görünen kısa ad"><input className="input" value={f.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        {bank && <>
          <Field label="Şube"><input className="input" value={f.branch} onChange={(e) => set({ branch: e.target.value })} /></Field>
          <Field label="Hesap no"><input className="input" value={f.account_no} onChange={(e) => set({ account_no: e.target.value })} /></Field>
          <Field label="SWIFT / BIC"><input className="input" value={f.swift} onChange={(e) => set({ swift: e.target.value.toUpperCase() })} /></Field>
          <Field label="IBAN" className="span2"><input className="input mono" value={f.iban} onChange={(e) => set({ iban: e.target.value.toUpperCase() })} /></Field>
          <Field label="Belgelerde" className="span2"><label className="check"><input type="checkbox" checked={f.show_on_documents} onChange={(e) => set({ show_on_documents: e.target.checked })} />
            Teklif / sipariş PDF'lerinde bu hesabı göster (aynı para birimindeki belgelerde)</label></Field>
        </>}
        <Field label="Açılış bakiyesi" hint="İlk hareketi girmeden önceki bakiye"><NumInput value={f.opening_balance} onChange={(v) => set({ opening_balance: v })} /></Field>
        <Field label="Açılış tarihi"><input type="date" className="input" value={f.opening_date || ""} onChange={(e) => set({ opening_date: e.target.value })} /></Field>
        <Field label="Not" className="span2"><input className="input" value={f.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
        {f.id && <Field label="Durum"><label className="check"><input type="checkbox" checked={f.active} onChange={(e) => set({ active: e.target.checked })} /> Aktif</label></Field>}
      </div>
    </Modal>
  );
}

function TransferModal({ accounts, from, onClose, onSaved }: { accounts: any[]; from?: number; onClose: () => void; onSaved: () => void }) {
  const run = useRun();
  const [f, setF] = useState<any>({ from_account_id: from ? String(from) : "", to_account_id: "", amount: null, to_amount: null, date: today(), description: "", ref_no: "" });
  const src = accounts.find((a) => String(a.id) === f.from_account_id);
  const dst = accounts.find((a) => String(a.id) === f.to_account_id);
  const fx = src && dst && src.currency !== dst.currency;
  const opts = accounts.filter((a) => a.active).map((a) => ({ value: String(a.id), label: `${a.name} (${a.currency}) · ${money(a.balance, a.currency)}` }));
  const save = async () => {
    const body = { ...f, from_account_id: Number(f.from_account_id), to_account_id: Number(f.to_account_id) };
    if (await run(() => api.post("/finance/transfers", body), "Virman kaydedildi")) onSaved();
  };
  return (
    <Modal title="Virman (hesaplar arası transfer)" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Vazgeç</button><button className="btn primary" onClick={save}>Kaydet</button></>}>
      <div className="form-grid">
        <Field label="Çıkış hesabı" required className="span2"><Select value={f.from_account_id} options={opts} onChange={(v) => setF({ ...f, from_account_id: v })} /></Field>
        <Field label="Giriş hesabı" required className="span2"><Select value={f.to_account_id} options={opts.filter((o) => o.value !== f.from_account_id)} onChange={(v) => setF({ ...f, to_account_id: v })} /></Field>
        <Field label={`Çıkan tutar${src ? ` (${src.currency})` : ""}`} required><NumInput value={f.amount} onChange={(v) => setF({ ...f, amount: v })} /></Field>
        {fx ? <Field label={`Giren tutar (${dst.currency})`} required hint={f.amount && f.to_amount ? `Kur: ${(f.to_amount / f.amount).toFixed(4)}` : "Döviz alım/satımında hesaba geçen tutar"}>
          <NumInput value={f.to_amount} onChange={(v) => setF({ ...f, to_amount: v })} /></Field>
          : <Field label="Tarih"><input type="date" className="input" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>}
        {fx && <Field label="Tarih"><input type="date" className="input" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>}
        <Field label="Dekont no"><input className="input" value={f.ref_no} onChange={(e) => setF({ ...f, ref_no: e.target.value })} /></Field>
        <Field label="Açıklama" className={fx ? "" : "span2"}><input className="input" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

// ---- kasa ve bankalar ----------------------------------------------------------------------------
export function Banks() {
  const nav = useNavigate();
  const run = useRun();
  const { can } = useSession();
  const write = can("finance", true);
  const [tab, setTab] = useState<"accounts" | "tx">("accounts");
  const [showPassive, setShowPassive] = useState(false);
  const accs = useLoad<any[]>(() => api.get("/finance/accounts/balances"), []);
  const tx = useLoad<any[]>(() => (tab === "tx" ? api.get("/finance/transactions") : Promise.resolve([])), [tab]);
  const [form, setForm] = useState<any>(null);
  const [transfer, setTransfer] = useState(false);
  const [txKind, setTxKind] = useState<string | null>(null);
  const reload = () => { accs.reload(); tx.reload(); };
  const groups = useMemo(() => {
    const g: Record<string, any[]> = {};
    for (const a of accs.data || []) {
      if (!a.active && !showPassive) continue;
      (g[a.kind === "cash" ? "Kasalar" : a.bank_name || "Diğer banka hesapları"] ||= []).push(a);
    }
    return Object.entries(g).sort(([a], [b]) => (a === "Kasalar" ? 1 : b === "Kasalar" ? -1 : a.localeCompare(b, "tr")));
  }, [accs.data, showPassive]);
  const totals = useMemo(() => {
    const t: Record<string, number> = {};
    for (const a of accs.data || []) if (a.active) t[a.currency] = (t[a.currency] || 0) + a.balance;
    return Object.entries(t);
  }, [accs.data]);
  const delTx = async (t: any) => {
    if (!(await confirmBox(`${date(t.date)} tarihli ${t.kind_label} (${money(t.amount, t.currency)}) silinsin mi?${t.transfer_group ? " Virmanın karşı hesaptaki kaydı da silinir." : ""}`))) return;
    if (await run(() => api.del(`/finance/transactions/${t.id}`), "Hareket silindi")) reload();
  };
  return (
    <>
      <PageHead title="Kasa ve Bankalar" sub="Banka hesaplarınız ve kasalarınız. Bir hesaba tıklayıp ekstresini görün ve banka dökümünden hareketleri toplu girin."
        actions={write && <>
          <button className="btn" onClick={() => setTxKind("collection")}><Wallet /> Tahsilat</button>
          <button className="btn" onClick={() => setTxKind("payment")}><Wallet /> Ödeme</button>
          <button className="btn" onClick={() => setTransfer(true)}><ArrowLeftRight /> Virman</button>
          <button className="btn primary" onClick={() => setForm({})}><Plus /> Yeni hesap</button>
        </>} />
      {totals.length > 0 && (
        <div className="row" style={{ gap: 26, marginBottom: 20 }}>
          <span className="muted">Toplam:</span>
          {totals.map(([cur, v]) => <span key={cur} style={{ fontSize: "1.15rem", fontWeight: 650 }} className={v < 0 ? "up" : ""}>{money(v, cur)}</span>)}
        </div>
      )}
      <Tabs value={tab} onChange={setTab} items={[["accounts", "Hesaplar"], ["tx", "Tüm hareketler"]]} />
      {tab === "accounts" && (accs.loading && !accs.data ? <Loading /> : (
        <div className="stack">
          {groups.map(([bank, list]) => (
            <Card key={bank} title={<span className="row" style={{ gap: 10 }}>{bank === "Kasalar" ? <Wallet size={18} /> : <Building2 size={18} />}{bank}</span>}
              sub={`${list.length} hesap`} actions={write && bank !== "Kasalar" && bank !== "Diğer banka hesapları" &&
                <button className="btn sm" onClick={() => setForm({ bank_name: bank, name: `${bank} `, currency: "USD" })}><Plus size={14} /> Bu bankaya hesap ekle</button>}>
              <div className="grid g3">
                {list.map((a) => (
                  <div key={a.id} className="acc-tile" onClick={() => nav(`/finans/hesap/${a.id}`)} style={a.active ? undefined : { opacity: 0.55 }}>
                    <div className="row between"><b>{a.name}</b><Badge color="blue">{a.currency}</Badge></div>
                    <div className="muted small mono acc-iban">{a.iban || (a.account_no ? `Hesap no ${a.account_no}` : a.kind === "cash" ? "Kasa" : "IBAN girilmemiş")}</div>
                    <div className={`acc-bal ${a.balance < 0 ? "up" : ""}`}>{money(a.balance, a.currency)}</div>
                    <div className="muted small">{a.count ? `${a.count} hareket · son ${date(a.last_date)}` : "Henüz hareket yok"}
                      {a.show_on_documents && <> · <span title="PDF belgelerde gösteriliyor">PDF</span></>}{!a.active && " · pasif"}</div>
                  </div>
                ))}
              </div>
            </Card>
          ))}
          {!groups.length && <Empty text="Hesap yok" />}
          <label className="check muted small"><input type="checkbox" checked={showPassive} onChange={(e) => setShowPassive(e.target.checked)} /> Pasif hesapları da göster</label>
        </div>
      ))}
      {tab === "tx" && (
        <Card pad={false}>
          {tx.loading && !tx.data ? <Loading /> : !tx.data?.length ? <Empty /> : (
            <table className="tbl"><thead><tr><th>Tarih</th><th>Hesap</th><th>Tür</th><th>Cari / kategori</th><th>Fatura</th><th>Açıklama</th><th className="num">Tutar</th><th /></tr></thead>
              <tbody>{tx.data.map((t) => {
                const plus = ["collection", "income", "transfer_in"].includes(t.kind);
                return (
                  <tr key={t.id}><td className="nowrap">{date(t.date)}</td><td>{t.account}</td><td><Badge color={KIND_COLOR[t.kind]}>{t.kind_label}</Badge></td>
                    <td>{t.contact || <span className="muted">{t.category || "–"}</span>}</td>
                    <td>{t.invoice_id ? <a className="link" onClick={() => nav(`/fatura/${t.invoice_id}`)}>{t.invoice}</a> : <span className="muted">–</span>}</td>
                    <td className="muted">{t.description}{t.ref_no && <span className="small"> · {t.ref_no}</span>}</td>
                    <td className={`num ${plus ? "down" : "up"}`} style={{ fontWeight: 600 }}>{plus ? "+" : "−"}{money(t.amount, t.currency)}</td>
                    <td style={{ width: 40 }}>{write && <button className="btn ghost icon sm" title="Sil" onClick={() => delTx(t)}><Trash2 size={14} /></button>}</td></tr>
                );
              })}</tbody></table>
          )}
        </Card>
      )}
      {form && <AccountForm initial={form} onClose={() => setForm(null)} onSaved={(a) => { setForm(null); reload(); if (!form.id) nav(`/finans/hesap/${a.id}`); }} />}
      {transfer && <TransferModal accounts={accs.data || []} onClose={() => setTransfer(false)} onSaved={() => { setTransfer(false); reload(); }} />}
      {txKind && <TxModal initial={{ kind: txKind }} onClose={() => setTxKind(null)} onSaved={() => { setTxKind(null); reload(); }} />}
    </>
  );
}

// ---- hesap detayi: ekstre + toplu giris ------------------------------------------------------------
type Row = { date: string; contact_id: number | null; contact_label: string; invoice_id: string; category: string; description: string;
  ref_no: string; in: number | null; out: number | null };
const emptyRow = (d: string): Row => ({ date: d, contact_id: null, contact_label: "", invoice_id: "", category: "", description: "", ref_no: "", in: null, out: null });
const rowKind = (r: Row) => (r.in ? (r.contact_id ? "collection" : "income") : r.out ? (r.contact_id ? "payment" : "expense") : "");
const KIND_LABEL: Record<string, string> = { collection: "Tahsilat", income: "Gelir", payment: "Ödeme", expense: "Gider" };

export function AccountDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const run = useRun();
  const toast = useToast();
  const { can, lookupOptions } = useSession();
  const write = can("finance", true);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const st = useLoad<any>(() => api.get(`/finance/accounts/${id}/statement`, { date_from: from, date_to: to, q: dq }), [id, from, to, dq]);
  const accs = useLoad<any[]>(() => api.get("/finance/accounts/balances"), []);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [openInv, setOpenInv] = useState<Record<number, any[]>>({});
  const [edit, setEdit] = useState(false);
  const [transfer, setTransfer] = useState(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => { setRows(null); }, [id]);
  const a = st.data?.account;
  const cur = a?.currency || "";
  const categories = useMemo(() => {
    const seen = new Set<string>();
    return [...lookupOptions("expense_categories"), ...lookupOptions("income_categories")].filter((o) => !seen.has(o.value) && seen.add(o.value));
  }, [lookupOptions]);

  const startEntry = () => setRows(Array.from({ length: 6 }, () => emptyRow(today())));
  const setRow = (i: number, p: Partial<Row>) => setRows((rs) => rs!.map((r, j) => (j === i ? { ...r, ...p } : r)));
  const loadInv = async (cid: number) => {
    if (openInv[cid]) return;
    const list = await api.get(`/finance/open-invoices/${cid}`, { currency: cur }).catch(() => []);
    setOpenInv((m) => ({ ...m, [cid]: list }));
  };
  const filled = (rows || []).filter((r) => r.in || r.out);
  const gin = filled.reduce((s, r) => s + (r.in || 0), 0), gout = filled.reduce((s, r) => s + (r.out || 0), 0);
  const saveBulk = async () => {
    if (!filled.length) return toast("Tutar girilmiş satır yok", "error");
    if (filled.some((r) => r.in && r.out)) return toast("Bir satırda hem giriş hem çıkış olamaz", "error");
    setSaving(true);
    const body = { rows: filled.map((r) => ({ date: r.date, kind: rowKind(r), contact_id: r.contact_id, invoice_id: r.invoice_id ? Number(r.invoice_id) : null,
      category: r.category, description: r.description, ref_no: r.ref_no, amount: r.in || r.out })) };
    const r = await run(() => api.post(`/finance/accounts/${id}/bulk`, body));
    setSaving(false);
    if (r) { toast(`${r.count} hareket kaydedildi`, "success"); setRows(null); setOpenInv({}); st.reload(); accs.reload(); }
  };
  const delTx = async (t: any) => {
    if (!(await confirmBox(`${date(t.date)} · ${t.kind_label} · ${money(t.in || t.out, cur)} silinsin mi?${t.counter_account ? ` Virmanın ${t.counter_account} hesabındaki kaydı da silinir.` : ""}`))) return;
    if (await run(() => api.del(`/finance/transactions/${t.id}`), "Hareket silindi")) { st.reload(); accs.reload(); }
  };
  const copyIban = () => { navigator.clipboard?.writeText(a.iban); toast("IBAN kopyalandı", "success"); };

  if (!st.data) return <Loading />;
  return (
    <>
      <PageHead
        title={<span className="row" style={{ gap: 12 }}><button className="btn ghost icon no-print" onClick={() => nav("/finans")}><ArrowLeft /></button>
          {a.name} <Badge color="blue">{cur}</Badge>{!a.active && <Badge>Pasif</Badge>}</span>}
        sub={<span className="row" style={{ gap: 14 }}>
          {a.kind === "cash" ? "Kasa" : [a.bank_name, a.branch && `${a.branch} şubesi`, a.account_no && `Hesap no ${a.account_no}`].filter(Boolean).join(" · ")}
          {a.iban && <span className="mono">IBAN {a.iban} <button className="btn ghost icon sm no-print" title="Kopyala" onClick={copyIban}><Copy size={14} /></button></span>}
          {a.swift && <span className="mono">SWIFT {a.swift}</span>}
        </span>}
        actions={<>
          {write && !rows && <button className="btn primary" onClick={startEntry}><ListPlus /> Hareket gir</button>}
          {write && <button className="btn" onClick={() => setTransfer(true)}><ArrowLeftRight /> Virman</button>}
          {write && <button className="btn" onClick={() => setEdit(true)}><Pencil /> Hesabı düzenle</button>}
          <button className="btn" onClick={() => window.print()}><Printer /> Yazdır</button>
        </>} />

      <div className="grid g4" style={{ marginBottom: 22 }}>
        <div className="card stat"><div className="stat-label">{from ? `Devir (${date(from)} öncesi)` : `Açılış bakiyesi${a.opening_date ? ` · ${date(a.opening_date)}` : ""}`}</div><div className="stat-value">{money(st.data.opening, cur)}</div></div>
        <div className="card stat"><div className="stat-label">Giriş</div><div className="stat-value down">+{money(st.data.total_in, cur)}</div></div>
        <div className="card stat"><div className="stat-label">Çıkış</div><div className="stat-value up">−{money(st.data.total_out, cur)}</div></div>
        <div className="card stat"><div className="stat-label">{to ? `Bakiye (${date(to)})` : "Güncel bakiye"}</div><div className={`stat-value ${st.data.closing < 0 ? "up" : ""}`}>{money(st.data.closing, cur)}</div></div>
      </div>

      {rows && (
        <Card title="Hareket gir" className="no-print"
          sub="Banka dökümündeki satırları girin. Cari seçilirse giriş tahsilat, çıkış ödeme olur; cari yoksa gelir/gider olarak kaydedilir. Fatura seçilirse fatura kapanır."
          actions={<button className="btn ghost icon" title="Kapat" onClick={() => setRows(null)}><X /></button>} pad={false}>
          <div className="table-wrap">
            <table className="tbl inv-lines bank-grid" style={{ tableLayout: "fixed", minWidth: 1080 }}>
              <thead><tr>
                <th style={{ width: 136 }}>Tarih</th><th style={{ width: "17%" }}>Cari</th><th style={{ width: "13%" }}>Fatura</th><th style={{ width: "12%" }}>Kategori / tür</th>
                <th>Açıklama</th><th style={{ width: 92 }}>Dekont no</th><th className="num" style={{ width: 108 }}>Giriş</th><th className="num" style={{ width: 108 }}>Çıkış</th>
                <th style={{ width: 36 }} />
              </tr></thead>
              <tbody>{rows.map((r, i) => {
                const k = rowKind(r);
                const invs = (r.contact_id && openInv[r.contact_id]) || [];
                const wanted = r.in ? "sales" : r.out ? "purchase" : null;
                const invOpts = invs.filter((x: any) => !wanted || x.kind === wanted)
                  .map((x: any) => ({ value: String(x.id), label: `${x.number} · kalan ${money(x.remaining, x.currency)}` }));
                return (
                  <tr key={i}>
                    <td><input type="date" className="input" value={r.date} onChange={(e) => {
                      const d = e.target.value;
                      setRows((rs) => rs!.map((x, j) => (j === i || (j > i && !x.in && !x.out && x.date === r.date) ? { ...x, date: d } : x)));
                    }} /></td>
                    <td><SearchSelect value={r.contact_id} label={r.contact_label} search={searchContacts} placeholder="Cari (isteğe bağlı)"
                      onPick={(c) => { setRow(i, { contact_id: Number(c.id), contact_label: c.label, invoice_id: "" }); loadInv(Number(c.id)); }}
                      onClear={() => setRow(i, { contact_id: null, contact_label: "", invoice_id: "" })} /></td>
                    <td>{r.contact_id ? <Select value={r.invoice_id} placeholder={invOpts.length ? "Bağlama" : "Açık fatura yok"} options={invOpts}
                      onChange={(v) => { const inv = invs.find((x: any) => String(x.id) === v); setRow(i, { invoice_id: v, ...(inv && !r.in && !r.out ? (inv.kind === "sales" ? { in: inv.remaining } : { out: inv.remaining }) : {}) }); }} />
                      : <span className="muted small">–</span>}</td>
                    <td>{r.contact_id ? (k ? <Badge color={KIND_COLOR[k]}>{KIND_LABEL[k]}</Badge> : <span className="muted small">Tahsilat / ödeme</span>)
                      : <Combo value={r.category} onChange={(v) => setRow(i, { category: v })} options={categories} placeholder={k ? `${KIND_LABEL[k]} türü` : "Ör. Banka masrafı"} />}</td>
                    <td><input className="input" value={r.description} onChange={(e) => setRow(i, { description: e.target.value })} /></td>
                    <td><input className="input" value={r.ref_no} onChange={(e) => setRow(i, { ref_no: e.target.value })} /></td>
                    <td><NumInput dec={2} value={r.in} onChange={(v) => setRow(i, { in: v, ...(v ? { out: null } : {}) })} /></td>
                    <td><NumInput dec={2} value={r.out} onChange={(v) => setRow(i, { out: v, ...(v ? { in: null } : {}) })} /></td>
                    <td><button className="btn ghost icon sm" tabIndex={-1} title="Satırı sil" onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 size={14} /></button></td>
                  </tr>
                );
              })}</tbody>
            </table>
          </div>
          <div className="card-body row between" style={{ borderTop: "1px solid var(--border)" }}>
            <button className="btn" onClick={() => setRows([...rows, ...Array.from({ length: 5 }, () => emptyRow(rows[rows.length - 1]?.date || today()))])}><Plus /> 5 satır ekle</button>
            <div className="row" style={{ gap: 22 }}>
              <span className="muted">{filled.length} satır · giriş <b className="down">{money(gin, cur)}</b> · çıkış <b className="up">{money(gout, cur)}</b> · yeni bakiye <b>{money(st.data.closing + gin - gout, cur)}</b></span>
              <button className="btn primary" disabled={saving} onClick={saveBulk}><Save /> {saving ? "Kaydediliyor…" : "Hepsini kaydet"}</button>
            </div>
          </div>
        </Card>
      )}
      {rows && <div style={{ height: 22 }} />}

      <Card title="Hesap ekstresi" pad={false} actions={<div className="row no-print">
        <SearchBox value={q} onChange={setQ} placeholder="Cari, açıklama, dekont…" />
        <input type="date" className="input" style={{ width: 160 }} value={from} onChange={(e) => setFrom(e.target.value)} title="Başlangıç" />
        <span className="muted">–</span>
        <input type="date" className="input" style={{ width: 160 }} value={to} onChange={(e) => setTo(e.target.value)} title="Bitiş" />
      </div>}>
        {!st.data.rows.length ? (
          <Empty text={q || from || to ? "Bu filtrede hareket yok" : "Henüz hareket yok"}>
            {write && !rows && !q && <button className="btn" style={{ marginTop: 12 }} onClick={startEntry}><ListPlus /> Banka dökümünden hareket girin</button>}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Tarih</th><th>Tür</th><th>Cari / karşı hesap</th><th>Fatura</th><th>Açıklama</th><th className="num">Giriş</th><th className="num">Çıkış</th><th className="num">Bakiye</th><th className="no-print" /></tr></thead>
              <tbody>{st.data.rows.map((t: any) => (
                <tr key={t.id}>
                  <td className="nowrap">{date(t.date)}</td>
                  <td><Badge color={KIND_COLOR[t.kind]}>{t.kind_label}</Badge></td>
                  <td>{t.contact_id ? <Link className="link" to={`/cari-hesaplar/${t.contact_id}`}>{t.contact}</Link> : t.counter_account || <span className="muted">{t.category || "–"}</span>}</td>
                  <td>{t.invoice_id ? <Link className="link" to={`/fatura/${t.invoice_id}`}>{t.invoice}</Link> : <span className="muted">–</span>}</td>
                  <td>{t.description}{(t.ref_no || (t.contact_id && t.category)) && <div className="muted small">{[t.category && t.contact_id ? t.category : "", t.ref_no && `Dekont ${t.ref_no}`].filter(Boolean).join(" · ")}</div>}</td>
                  <td className="num down">{t.in ? money(t.in, cur) : ""}</td>
                  <td className="num up">{t.out ? money(t.out, cur) : ""}</td>
                  <td className={`num ${t.balance < 0 ? "up" : ""}`} style={{ fontWeight: 600 }}>{money(t.balance, cur)}</td>
                  <td className="no-print" style={{ width: 40 }}>{write && <button className="btn ghost icon sm" title="Sil" onClick={() => delTx(t)}><Trash2 size={14} /></button>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      {!a.iban && a.kind === "bank" && write && <div style={{ marginTop: 18 }} className="no-print"><Alert>Bu hesabın IBAN / hesap no bilgisi girilmemiş. "Hesabı düzenle" ile ekleyebilirsiniz.</Alert></div>}
      {edit && <AccountForm initial={{ ...a, opening_date: a.opening_date || "" }} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); st.reload(); accs.reload(); }} />}
      {transfer && <TransferModal accounts={accs.data || []} from={a.id} onClose={() => setTransfer(false)} onSaved={() => { setTransfer(false); st.reload(); accs.reload(); }} />}
    </>
  );
}
