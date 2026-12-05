import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, ArrowDownToLine, FileDown, Plus, Receipt, Save, Trash2, Truck, XCircle } from "lucide-react";
import { api, openFile } from "../api";
import { date, money, num, today } from "../format";
import { useSession } from "../session";
import {
  Alert, Badge, Card, Empty, Field, Loading, Modal, NumInput, PageHead, Select, Seg, Tabs, confirmBox, useLoad, useRun, type Option,
} from "../components/ui";
import { ResourceList, refOptions } from "../components/Resource";
import { CURRENCIES, VAT_MODES } from "./quoteMeta";

const ORDER_COLOR: Record<string, string> = { open: "blue", delivered: "teal", received: "teal", invoiced: "green", cancelled: "red" };

// ---- Siparis listesi ---------------------------------------------------------------------------
export function Orders({ kind }: { kind: "sales" | "purchase" }) {
  const nav = useNavigate();
  const { can } = useSession();
  const [status, setStatus] = useState("");
  const list = useLoad<any[]>(() => api.get("/orders", { kind, status }), [kind, status]);
  const perm = kind === "sales" ? "sales" : "purchasing";
  return (
    <>
      <PageHead title={kind === "sales" ? "Satış Siparişleri" : "Satın Alma Siparişleri"}
        sub={kind === "sales" ? "Teklif → sipariş → sevk (stoktan düşer) → fatura (cari borç) akışı." : "Sipariş → mal kabul (stoğa girer) → fatura (cari alacak)."}
        actions={can(perm, true) && <button className="btn primary" onClick={() => nav(`/siparis/yeni?tur=${kind}`)}><Plus /> Yeni sipariş</button>} />
      <Card pad={false} actions={<Seg value={status} onChange={setStatus}
        items={[["", "Tümü"], ["open", "Açık"], [kind === "sales" ? "delivered" : "received", kind === "sales" ? "Sevk edildi" : "Teslim alındı"], ["invoiced", "Faturalandı"], ["cancelled", "İptal"]]} />}>
        {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty text="Sipariş yok" /> : (
          <table className="tbl">
            <thead><tr><th>No</th><th>Tarih</th><th>{kind === "sales" ? "Müşteri" : "Tedarikçi"}</th><th>Durum</th><th className="num">Tutar</th></tr></thead>
            <tbody>
              {list.data.map((o) => (
                <tr key={o.id} className="click" onClick={() => nav(`/siparis/${o.id}`)}>
                  <td style={{ fontWeight: 650 }}>{o.number}</td><td>{date(o.date)}</td><td>{o.contact}</td>
                  <td><Badge color={ORDER_COLOR[o.status]}>{o.status_label}</Badge></td>
                  <td className="num" style={{ fontWeight: 600 }}>{money(o.grand_total, o.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}

// ---- Siparis duzenleme -------------------------------------------------------------------------
export function OrderEditor() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const run = useRun();
  const { can } = useSession();
  const [o, setO] = useState<any>(null);
  const [contacts, setContacts] = useState<Option[]>([]);
  const [products, setProducts] = useState<any[]>([]);
  const [warehouses, setWarehouses] = useState<Option[]>([]);

  useEffect(() => {
    (async () => {
      if (id) setO(await api.get(`/orders/${id}`));
      else setO({ kind: sp.get("tur") || "sales", date: today(), currency: "EUR", vat_mode: "exportExempt", vat_rate: 20, status: "open", notes: "",
        lines: [{ product_id: null, description: "", quantity: null, unit: "KG", unit_price: null, price_basis: 1000 }] });
      const all = await Promise.all(["copper_products", "trade_products", "raw_materials", "stock_products"].map((r) => api.get(`/resources/${r}`, { limit: 5000 })));
      setProducts(all.flatMap((x) => x.items));
      setWarehouses(await refOptions("warehouses"));
    })().catch((e) => run(() => Promise.reject(e)));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (o) refOptions("contacts", { type: [o.kind === "sales" ? "customer" : "supplier", "both"] }).then(setContacts);
  }, [o?.kind]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!o) return <Loading />;
  const perm = o.kind === "sales" ? "sales" : "purchasing";
  const editable = can(perm, true) && o.status === "open";
  const set = (p: any) => setO({ ...o, ...p });
  const setLine = (i: number, p: any) => set({ lines: o.lines.map((l: any, j: number) => (j === i ? { ...l, ...p } : l)) });
  const lineTotal = (l: any) => ((l.quantity || 0) / (l.price_basis || 1)) * (l.unit_price || 0);
  const sub = o.lines.reduce((s: number, l: any) => s + lineTotal(l), 0);
  const vat = o.vat_mode === "domestic" ? (sub * o.vat_rate) / 100 : 0;

  const save = async () => {
    const r = await run(() => (o.id ? api.put(`/orders/${o.id}`, o) : api.post("/orders", o)), "Sipariş kaydedildi");
    if (r) { setO(r); if (!o.id) nav(`/siparis/${r.id}`, { replace: true }); }
  };
  const act = async (path: string, msg: string, question: string) => {
    if (!(await confirmBox(question))) return;
    const r = await run(() => api.post(`/orders/${o.id}/${path}`, { warehouse_id: o.warehouse_id }), msg);
    if (r?.invoice_id) nav(`/fatura/${r.invoice_id}`);
    else if (r) setO(r);
  };

  return (
    <>
      <PageHead
        title={<span className="row"><button className="btn ghost icon" onClick={() => nav(-1)}><ArrowLeft /></button>
          {o.id ? o.number : o.kind === "sales" ? "Yeni satış siparişi" : "Yeni satın alma siparişi"}
          {o.id && <Badge color={ORDER_COLOR[o.status]}>{o.status_label}</Badge>}</span>}
        actions={<>
          {o.id && <button className="btn" onClick={() => openFile(`/pdf/order/${o.id}`)}><FileDown /> PDF</button>}
          {o.id && o.status === "open" && can(perm, true) && can("stock", true) && (
            <button className="btn" onClick={() => act("fulfil", "Stok hareketi işlendi", o.kind === "sales" ? "Sipariş sevk edilsin mi? Ürünler stoktan düşülür." : "Mal kabul yapılsın mı? Ürünler stoğa eklenir.")}>
              {o.kind === "sales" ? <><Truck /> Sevk et</> : <><ArrowDownToLine /> Teslim al</>}</button>
          )}
          {o.id && ["open", "delivered", "received"].includes(o.status) && can(perm, true) && (
            <button className="btn" onClick={() => act("invoice", "Fatura oluşturuldu", "Siparişten fatura oluşturulsun mu? Cari hesaba işlenir; numarayı ve tarihi fatura ekranında düzeltebilirsiniz.")}><Receipt /> Faturalandır</button>
          )}
          {o.id && o.status === "open" && can(perm, true) && <button className="btn danger" onClick={() => act("cancel", "İptal edildi", "Sipariş iptal edilsin mi?")}><XCircle /> İptal</button>}
          {editable && <button className="btn primary" onClick={save}><Save /> Kaydet</button>}
        </>} />
      <div className="stack">
        {o.notes && o.quote_id && <Alert>{o.notes}</Alert>}
        <Card title="Sipariş bilgileri">
          <div className="form-grid" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
            <Field label={o.kind === "sales" ? "Müşteri" : "Tedarikçi"} required><Select value={o.contact_id ?? ""} options={contacts} onChange={(v) => set({ contact_id: v ? Number(v) : null })} /></Field>
            <Field label="Tarih"><input type="date" className="input" value={o.date} onChange={(e) => set({ date: e.target.value })} /></Field>
            <Field label="Depo"><Select value={o.warehouse_id ?? ""} options={warehouses} placeholder="Varsayılan depo" onChange={(v) => set({ warehouse_id: v ? Number(v) : null })} /></Field>
            <Field label="Para birimi"><Select allowEmpty={false} value={o.currency} options={CURRENCIES} onChange={(v) => set({ currency: v })} /></Field>
            <Field label="KDV"><Select allowEmpty={false} value={o.vat_mode} options={VAT_MODES} onChange={(v) => set({ vat_mode: v })} /></Field>
            {o.vat_mode === "domestic" && <Field label="KDV oranı"><NumInput value={o.vat_rate} onChange={(v) => set({ vat_rate: v ?? 0 })} /></Field>}
          </div>
        </Card>
        <Card title="Kalemler" pad={false} actions={editable && <button className="btn" onClick={() => set({ lines: [...o.lines, { product_id: null, description: "", quantity: null, unit: "KG", unit_price: null, price_basis: 1000 }] })}><Plus /> Satır</button>}>
          <table className="tbl lines">
            <thead><tr><th>Ürün</th><th>Açıklama</th><th className="num" style={{ width: 130 }}>Miktar</th><th style={{ width: 100 }}>Birim</th><th style={{ width: 130 }}>Fiyat bazı</th><th className="num" style={{ width: 140 }}>Birim fiyat</th><th className="num" style={{ width: 140 }}>Tutar</th>{o.id && <th className="num">Teslim</th>}<th /></tr></thead>
            <tbody>
              {o.lines.map((l: any, i: number) => (
                <tr key={i}>
                  <td><Select className="sm" value={l.product_id ?? ""} options={products.map((p) => ({ value: String(p.id), label: p.name }))}
                    onChange={(v) => { const p = products.find((x) => String(x.id) === v); setLine(i, { product_id: v ? Number(v) : null, description: l.description || p?.name || "" }); }} /></td>
                  <td><input className="input sm" value={l.description} onChange={(e) => setLine(i, { description: e.target.value })} /></td>
                  <td><NumInput className="sm" value={l.quantity} onChange={(v) => setLine(i, { quantity: v })} /></td>
                  <td><input className="input sm" value={l.unit} onChange={(e) => setLine(i, { unit: e.target.value })} /></td>
                  <td><Select className="sm" allowEmpty={false} value={String(l.price_basis)} onChange={(v) => setLine(i, { price_basis: Number(v) })}
                    options={[{ value: "1000", label: "1000 birim (TON)" }, { value: "1", label: "Birim başına" }]} /></td>
                  <td><NumInput className="sm" value={l.unit_price} onChange={(v) => setLine(i, { unit_price: v })} /></td>
                  <td className="num" style={{ fontWeight: 600 }}>{num(lineTotal(l), 2)}</td>
                  {o.id && <td className="num">{num(l.delivered, 2)}</td>}
                  <td>{editable && o.lines.length > 1 && <button className="btn ghost icon sm" onClick={() => set({ lines: o.lines.filter((_: any, j: number) => j !== i) })}><Trash2 size={15} /></button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="card-body totals" style={{ borderTop: "1px solid var(--border)" }}>
            <span className="muted">Ara toplam</span><span className="right">{money(sub, o.currency)}</span>
            <span className="muted">KDV</span><span className="right">{money(vat, o.currency)}</span>
            <span className="grand">Genel toplam</span><span className="grand right">{money(sub + vat, o.currency)}</span>
          </div>
        </Card>
      </div>
    </>
  );
}

// ---- Stok --------------------------------------------------------------------------------------
export function Stock() {
  const { can } = useSession();
  const run = useRun();
  const [tab, setTab] = useState<"levels" | "moves" | "products" | "warehouses">("levels");
  const levels = useLoad<any[]>(() => (tab === "levels" ? api.get("/stock/levels") : Promise.resolve([])), [tab]);
  const moves = useLoad<any[]>(() => (tab === "moves" ? api.get("/stock/movements") : Promise.resolve([])), [tab]);
  const [mv, setMv] = useState<any>(null);
  const [opts, setOpts] = useState<{ products: Option[]; wh: Option[] }>({ products: [], wh: [] });
  const openMove = async () => {
    const all = await Promise.all(["stock_products", "copper_products", "raw_materials", "trade_products"].map((r) => api.get(`/resources/${r}`, { limit: 5000 })));
    setOpts({ products: all.flatMap((x) => x.items).map((p: any) => ({ value: String(p.id), label: p.name })), wh: await refOptions("warehouses") });
    setMv({ kind: "in", quantity: null, product_id: "", warehouse_id: "", to_warehouse_id: "", note: "", date: today() });
  };
  const saveMove = async () => {
    if (await run(() => api.post("/stock/movements", { ...mv, product_id: Number(mv.product_id), warehouse_id: Number(mv.warehouse_id), to_warehouse_id: mv.to_warehouse_id ? Number(mv.to_warehouse_id) : null }), "Stok hareketi kaydedildi")) {
      setMv(null); levels.reload(); moves.reload();
    }
  };
  const KIND: Record<string, string> = { in: "Giriş", out: "Çıkış", adjust: "Sayım farkı", transfer: "Transfer", sale: "Satış sevki", purchase: "Mal kabul" };
  return (
    <>
      <PageHead title="Stok" sub="Depo bazında stok durumu ve hareketler." actions={can("stock", true) && <button className="btn primary" onClick={openMove}><Plus /> Stok hareketi</button>} />
      <Tabs value={tab} onChange={setTab} items={[["levels", "Stok durumu"], ["moves", "Hareketler"], ["products", "Stok kartları"], ["warehouses", "Depolar"]]} />
      {tab === "levels" && (
        <Card pad={false}>
          {levels.loading ? <Loading /> : !levels.data?.length ? <Empty text="Stok hareketi yok" /> : (
            <table className="tbl"><thead><tr><th>Ürün</th><th>Tür</th><th>Depolar</th><th className="num">Min.</th><th className="num">Toplam</th></tr></thead>
              <tbody>{levels.data.map((x) => (
                <tr key={x.product_id}><td style={{ fontWeight: 600 }}>{x.name}</td><td><Badge>{x.module}</Badge></td>
                  <td className="small muted">{Object.entries(x.warehouses).map(([w, q]) => `${w}: ${num(q, 2)}`).join(" · ")}</td>
                  <td className="num">{num(x.min_stock, 0)}</td>
                  <td className="num" style={{ fontWeight: 650 }}>{x.low ? <Badge color="amber">{num(x.total, 2)} {x.unit}</Badge> : `${num(x.total, 2)} ${x.unit}`}</td></tr>
              ))}</tbody></table>
          )}
        </Card>
      )}
      {tab === "moves" && (
        <Card pad={false}>
          {moves.loading ? <Loading /> : !moves.data?.length ? <Empty /> : (
            <table className="tbl"><thead><tr><th>Tarih</th><th>Ürün</th><th>Depo</th><th>Tür</th><th>Not</th><th>Kullanıcı</th><th className="num">Miktar</th></tr></thead>
              <tbody>{moves.data.map((m) => (
                <tr key={m.id}><td>{date(m.date)}</td><td>{m.product}</td><td>{m.warehouse}</td><td><Badge>{KIND[m.kind] || m.kind}</Badge></td>
                  <td className="muted">{m.note}</td><td className="muted">{m.username}</td>
                  <td className={`num ${m.quantity < 0 ? "up" : "down"}`} style={{ fontWeight: 600 }}>{m.quantity > 0 ? "+" : ""}{num(m.quantity, 2)}</td></tr>
              ))}</tbody></table>
          )}
        </Card>
      )}
      {tab === "products" && <ResourceList resource="stock_products" />}
      {tab === "warehouses" && <ResourceList resource="warehouses" />}
      {mv && (
        <Modal title="Stok hareketi" onClose={() => setMv(null)} footer={<><button className="btn" onClick={() => setMv(null)}>Vazgeç</button><button className="btn primary" onClick={saveMove}>Kaydet</button></>}>
          <div className="form-grid">
            <Field label="Tür" className="span2"><Seg value={mv.kind} onChange={(v) => setMv({ ...mv, kind: v })} items={[["in", "Giriş"], ["out", "Çıkış"], ["adjust", "Sayım farkı"], ["transfer", "Transfer"]]} /></Field>
            <Field label="Ürün" className="span2"><Select value={mv.product_id} options={opts.products} onChange={(v) => setMv({ ...mv, product_id: v })} /></Field>
            <Field label={mv.kind === "transfer" ? "Çıkış deposu" : "Depo"}><Select value={mv.warehouse_id} options={opts.wh} onChange={(v) => setMv({ ...mv, warehouse_id: v })} /></Field>
            {mv.kind === "transfer" ? <Field label="Giriş deposu"><Select value={mv.to_warehouse_id} options={opts.wh} onChange={(v) => setMv({ ...mv, to_warehouse_id: v })} /></Field>
              : <Field label="Tarih"><input type="date" className="input" value={mv.date} onChange={(e) => setMv({ ...mv, date: e.target.value })} /></Field>}
            <Field label="Miktar" hint={mv.kind === "adjust" ? "Eksi değer stoktan düşer" : undefined}><NumInput value={mv.quantity} onChange={(v) => setMv({ ...mv, quantity: v })} /></Field>
            <Field label="Not"><input className="input" value={mv.note} onChange={(e) => setMv({ ...mv, note: e.target.value })} /></Field>
          </div>
        </Modal>
      )}
    </>
  );
}
