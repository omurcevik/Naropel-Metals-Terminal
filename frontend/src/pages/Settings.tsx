import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Eye, EyeOff, ImagePlus, Plus, RefreshCw, Save, Trash2 } from "lucide-react";
import { api } from "../api";
import { dateTime, num } from "../format";
import { useSession } from "../session";
import { Alert, Badge, Card, Field, Loading, NumInput, PageHead, Select, Tabs, confirmBox, useLoad, useRun } from "../components/ui";
import type { FieldDef } from "../components/Resource";
import { CURRENCIES, VAT_MODES } from "./quoteMeta";

type Tab = "company" | "lists" | "forms" | "numbers" | "banks" | "market" | "defaults";

export default function Settings() {
  const [tab, setTab] = useState<Tab>("company");
  return (
    <>
      <PageHead title="Ayarlar ve Tanımlar" sub="Listeleri, form alanlarını, numaralandırmayı ve firma bilgilerini buradan yönetin. Değişiklikler anında tüm ekranlara yansır." />
      <Tabs value={tab} onChange={setTab} items={[["company", "Firma"], ["lists", "Listeler"], ["forms", "Form alanları"], ["numbers", "Numaralandırma"],
        ["banks", "Banka hesapları"], ["market", "Kur ve LME"], ["defaults", "Teklif varsayılanları"]]} />
      {tab === "company" && <Company />}
      {tab === "lists" && <Lists />}
      {tab === "forms" && <Forms />}
      {tab === "numbers" && <Numbers />}
      {tab === "banks" && <Banks />}
      {tab === "market" && <Market />}
      {tab === "defaults" && <Defaults />}
    </>
  );
}

function useSetting(key: string) {
  const { settings, reloadSettings } = useSession();
  const run = useRun();
  const [v, setV] = useState<any>(settings[key] || {});
  useEffect(() => setV(settings[key] || {}), [settings, key]);
  const save = async (value = v) => { if (await run(() => api.put(`/settings/${key}`, value), "Kaydedildi")) await reloadSettings(); };
  return [v, setV, save] as const;
}

function Company() {
  const [c, setC, save] = useSetting("company");
  const run = useRun();
  const ref = useRef<HTMLInputElement>(null);
  const upload = async (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    const r = await run(() => api.post("/files", fd), "Logo yüklendi");
    if (r) { const n = { ...c, logo_file_id: r.id }; setC(n); save(n); }
  };
  const F = (k: string, label: string, span = false) => (
    <Field label={label} className={span ? "span2" : ""}><input className="input" value={c[k] || ""} onChange={(e) => setC({ ...c, [k]: e.target.value })} /></Field>
  );
  return (
    <div className="grid" style={{ gridTemplateColumns: "2fr 1fr", alignItems: "start" }}>
      <Card title="Firma bilgileri" sub="PDF belgelerinde {seller.*} alanları olarak kullanılır" actions={<button className="btn primary" onClick={() => save()}><Save /> Kaydet</button>}>
        <div className="form-grid">
          {F("name", "Firma unvanı", true)}{F("address", "Adres", true)}{F("city", "Şehir")}{F("country", "Ülke")}
          {F("phone", "Telefon")}{F("email", "E-posta")}{F("web", "Web")}{F("contact_person", "Yetkili")}
          {F("tax_office", "Vergi dairesi")}{F("tax_no", "Vergi no")}{F("vat_no", "VAT no")}
        </div>
      </Card>
      <Card title="Logo">
        <div className="stack" style={{ alignItems: "center" }}>
          {c.logo_file_id ? <img src={`/api/files/${c.logo_file_id}`} style={{ maxWidth: "100%", maxHeight: 140 }} /> : <div className="muted">Logo yok</div>}
          <input ref={ref} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <button className="btn" onClick={() => ref.current?.click()}><ImagePlus /> Logo yükle</button>
        </div>
      </Card>
    </div>
  );
}

function Lists() {
  const { lookups, reloadLookups, can } = useSession();
  const run = useRun();
  const keys = Object.keys(lookups);
  const [key, setKey] = useState(keys[0] || "incoterms");
  const [nv, setNv] = useState({ value: "", label: "" });
  const items = lookups[key]?.items || [];
  const writable = can("settings", true);
  const add = async () => {
    if (await run(() => api.post(`/lookups/${key}`, nv), "Eklendi")) { setNv({ value: "", label: "" }); reloadLookups(); }
  };
  const update = async (id: number, patch: any) => { if (await run(() => api.put(`/lookups/item/${id}`, patch))) reloadLookups(); };
  const remove = async (id: number, v: string) => { if (await confirmBox(`"${v}" listeden silinsin mi?`) && (await run(() => api.del(`/lookups/item/${id}`), "Silindi"))) reloadLookups(); };
  const move = async (i: number, d: number) => {
    const ids = items.map((x) => x.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    if (await run(() => api.post(`/lookups/${key}/reorder`, { ids }))) reloadLookups();
  };
  return (
    <div className="grid" style={{ gridTemplateColumns: "280px 1fr", alignItems: "start" }}>
      <Card pad={false} title="Listeler">
        <table className="tbl"><tbody>
          {keys.map((k) => (
            <tr key={k} className="click" onClick={() => setKey(k)} style={k === key ? { background: "var(--primary-50)" } : undefined}>
              <td style={{ fontWeight: k === key ? 650 : 500 }}>{lookups[k].title}</td><td className="num muted">{lookups[k].items.length}</td>
            </tr>
          ))}
        </tbody></table>
      </Card>
      <Card pad={false} title={lookups[key]?.title} sub="Formlarda açılır listede görünür. Pasif yapılanlar listede çıkmaz ama eski kayıtlarda korunur.">
        <table className="tbl">
          <thead><tr><th>Değer</th><th>Açıklama</th><th>Durum</th><th /></tr></thead>
          <tbody>
            {items.map((x, i) => (
              <tr key={x.id}>
                <td style={{ fontWeight: 600 }}>{x.value}</td>
                <td>{writable ? <input className="input sm" defaultValue={x.label} onBlur={(e) => e.target.value !== x.label && update(x.id, { label: e.target.value })} /> : x.label}</td>
                <td>{x.active ? <Badge color="green">Aktif</Badge> : <Badge>Pasif</Badge>}</td>
                <td className="right nowrap">{writable && <>
                  <button className="btn ghost icon sm" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={15} /></button>
                  <button className="btn ghost icon sm" disabled={i === items.length - 1} onClick={() => move(i, 1)}><ArrowDown size={15} /></button>
                  <button className="btn ghost icon sm" title={x.active ? "Pasif yap" : "Aktif yap"} onClick={() => update(x.id, { active: !x.active })}>{x.active ? <EyeOff size={15} /> : <Eye size={15} />}</button>
                  <button className="btn ghost icon sm" onClick={() => remove(x.id, x.value)}><Trash2 size={15} /></button>
                </>}</td>
              </tr>
            ))}
            {writable && (
              <tr>
                <td><input className="input sm" placeholder="Yeni değer (ör. EXW)" value={nv.value} onChange={(e) => setNv({ ...nv, value: e.target.value })} onKeyDown={(e) => e.key === "Enter" && nv.value && add()} /></td>
                <td><input className="input sm" placeholder="Açıklama (isteğe bağlı)" value={nv.label} onChange={(e) => setNv({ ...nv, label: e.target.value })} onKeyDown={(e) => e.key === "Enter" && nv.value && add()} /></td>
                <td colSpan={2}><button className="btn sm primary" disabled={!nv.value} onClick={add}><Plus size={15} /> Ekle</button></td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

const TYPES = [["text", "Metin"], ["textarea", "Uzun metin"], ["number", "Sayı"], ["bool", "Evet/Hayır"], ["lookup", "Listeden seçim"], ["select", "Sabit seçenek"]];

function Forms() {
  const run = useRun();
  const { lookups } = useSession();
  const forms = useLoad<any[]>(() => api.get("/forms"), []);
  const [key, setKey] = useState("contacts");
  const schema = useLoad<any>(() => api.get(`/resources/${key}/schema`), [key]);
  const [fields, setFields] = useState<FieldDef[]>([]);
  useEffect(() => { if (schema.data) setFields(schema.data.fields); }, [schema.data]);
  const set = (i: number, p: Partial<FieldDef>) => setFields(fields.map((f, j) => (j === i ? { ...f, ...p } : f)));
  const move = (i: number, d: number) => { const n = [...fields]; [n[i], n[i + d]] = [n[i + d], n[i]]; setFields(n); };
  const save = async () => {
    const overrides = fields.filter((f) => f.builtin !== false).map((f, i) => ({ key: f.key, label: f.label, hidden: !!f.hidden, required: !!f.required, list: !!f.list, order: fields.indexOf(f) ?? i, width: f.width, section: f.section }));
    const custom = fields.filter((f) => f.builtin === false).map((f) => ({ key: f.key, label: f.label, type: f.type, hidden: !!f.hidden, required: !!f.required, list: !!f.list,
      order: fields.indexOf(f), width: f.width || 1, section: f.section || "Ek Bilgiler", list_key: f.list_key, options: f.options }));
    if (await run(() => api.put(`/forms/${key}`, { fields: overrides, custom }), "Form ayarları kaydedildi")) schema.reload();
  };
  const addCustom = () => {
    const n = fields.filter((f) => f.builtin === false).length + 1;
    setFields([...fields, { key: `ozel_${n}_${Date.now() % 10000}`, label: "Yeni alan", type: "text", builtin: false, section: "Ek Bilgiler", width: 1 }]);
  };
  return (
    <div className="grid" style={{ gridTemplateColumns: "260px 1fr", alignItems: "start" }}>
      <Card pad={false} title="Formlar">
        <table className="tbl"><tbody>
          {forms.data?.map((f) => (
            <tr key={f.key} className="click" onClick={() => setKey(f.key)} style={f.key === key ? { background: "var(--primary-50)" } : undefined}><td style={{ fontWeight: f.key === key ? 650 : 500 }}>{f.title}</td></tr>
          ))}
        </tbody></table>
      </Card>
      <Card pad={false} title={schema.data?.title} sub="Alan adını değiştirin, gizleyin, zorunlu yapın, listede gösterin, sıralayın veya yeni alan ekleyin."
        actions={<><button className="btn" onClick={addCustom}><Plus /> Özel alan</button><button className="btn primary" onClick={save}><Save /> Kaydet</button></>}>
        {!schema.data ? <Loading /> : (
          <table className="tbl compact">
            <thead><tr><th style={{ width: 70 }}>Sıra</th><th>Etiket</th><th>Tür</th><th>Bölüm</th><th>Gizli</th><th>Zorunlu</th><th>Listede</th><th>Geniş</th><th /></tr></thead>
            <tbody>
              {fields.map((f, i) => (
                <tr key={f.key}>
                  <td className="nowrap">
                    <button className="btn ghost icon sm" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={14} /></button>
                    <button className="btn ghost icon sm" disabled={i === fields.length - 1} onClick={() => move(i, 1)}><ArrowDown size={14} /></button>
                  </td>
                  <td><input className="input sm" value={f.label} onChange={(e) => set(i, { label: e.target.value })} />{f.builtin === false && <span className="muted small">özel alan</span>}</td>
                  <td>{f.builtin === false ? (
                    <div className="stack" style={{ gap: 4 }}>
                      <Select className="sm" allowEmpty={false} value={f.type} onChange={(v) => set(i, { type: v })} options={TYPES.map(([value, label]) => ({ value, label }))} />
                      {f.type === "lookup" && <Select className="sm" value={f.list_key || ""} onChange={(v) => set(i, { list_key: v })} options={Object.entries(lookups).map(([k, x]) => ({ value: k, label: x.title }))} />}
                      {f.type === "select" && <input className="input sm" placeholder="Seçenekler, virgülle" value={(f.options || []).join(",")} onChange={(e) => set(i, { options: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />}
                    </div>
                  ) : <span className="muted small">{TYPES.find((t) => t[0] === f.type)?.[1] || f.type}</span>}</td>
                  <td><input className="input sm" value={f.section || ""} onChange={(e) => set(i, { section: e.target.value })} /></td>
                  <td><input type="checkbox" checked={!!f.hidden} disabled={["name", "company"].includes(f.key)} onChange={(e) => set(i, { hidden: e.target.checked })} /></td>
                  <td><input type="checkbox" checked={!!f.required} onChange={(e) => set(i, { required: e.target.checked })} /></td>
                  <td><input type="checkbox" checked={!!f.list} onChange={(e) => set(i, { list: e.target.checked })} /></td>
                  <td><input type="checkbox" checked={(f.width || 1) > 1} onChange={(e) => set(i, { width: e.target.checked ? 2 : 1 })} /></td>
                  <td>{f.builtin === false && <button className="btn ghost icon sm" onClick={() => setFields(fields.filter((_, j) => j !== i))}><Trash2 size={14} /></button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}

const SEQ_LABEL: Record<string, string> = { quote: "Ticaret teklifi / proforma", cable_quote: "Kablo teklifi", order: "Satış siparişi", purchase: "Satın alma siparişi" };
function Numbers() {
  const [s, setS, save] = useSetting("sequences");
  return (
    <Card title="Belge numaraları" sub="Ön ek ve son kullanılan numara. Bir sonraki belge 'son numara + 1' alır." actions={<button className="btn primary" onClick={() => save()}><Save /> Kaydet</button>} pad={false}>
      <table className="tbl">
        <thead><tr><th>Belge</th><th>Ön ek</th><th>Son numara</th><th>Sıradaki</th></tr></thead>
        <tbody>
          {Object.entries(s).map(([k, v]: any) => (
            <tr key={k}><td style={{ fontWeight: 600 }}>{SEQ_LABEL[k] || k}</td>
              <td><input className="input sm" value={v.prefix} onChange={(e) => setS({ ...s, [k]: { ...v, prefix: e.target.value } })} /></td>
              <td><NumInput className="sm" dec={0} value={v.last} onChange={(x) => setS({ ...s, [k]: { ...v, last: x ?? 0 } })} /></td>
              <td><Badge color="blue">{v.prefix}{(v.last || 0) + 1}</Badge></td></tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function Banks() {
  const [b, setB, save] = useSetting("bank_accounts");
  const items: any[] = b.items || [];
  const set = (i: number, p: any) => setB({ items: items.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  return (
    <Card title="Banka hesapları" sub="PDF'te teklif para birimine uyan hesap {bank.*} alanlarıyla basılır." pad={false}
      actions={<><button className="btn" onClick={() => setB({ items: [...items, { currency: "EUR", bank_name: "", iban: "", swift: "" }] })}><Plus /> Hesap</button>
        <button className="btn primary" onClick={() => save()}><Save /> Kaydet</button></>}>
      <table className="tbl">
        <thead><tr><th>Para birimi</th><th>Banka</th><th>IBAN</th><th>SWIFT</th><th /></tr></thead>
        <tbody>
          {items.map((x, i) => (
            <tr key={i}>
              <td style={{ width: 130 }}><Select allowEmpty={false} className="sm" value={x.currency} options={CURRENCIES} onChange={(v) => set(i, { currency: v })} /></td>
              <td><input className="input sm" value={x.bank_name} onChange={(e) => set(i, { bank_name: e.target.value })} /></td>
              <td><input className="input sm" value={x.iban} onChange={(e) => set(i, { iban: e.target.value })} /></td>
              <td><input className="input sm" value={x.swift} onChange={(e) => set(i, { swift: e.target.value })} /></td>
              <td><button className="btn ghost icon sm" onClick={() => setB({ items: items.filter((_, j) => j !== i) })}><Trash2 size={15} /></button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function Market() {
  const [r, setR, saveR] = useSetting("rates");
  const [l, setL, saveL] = useSetting("lme");
  const { reloadSettings } = useSession();
  const run = useRun();
  const fetchRates = async () => { if (await run(() => api.post("/settings/rates/fetch"), "Kurlar güncellendi")) reloadSettings(); };
  const hist = Object.entries(l.history || {}).sort().reverse().slice(0, 12) as [string, number][];
  return (
    <div className="grid g2" style={{ alignItems: "start" }}>
      <Card title="Döviz kurları" sub={`Kaynak: ${r.source || "elle"} · ${dateTime(r.fetchedAt || r.updatedAt)}`}
        actions={<><button className="btn" onClick={fetchRates}><RefreshCw /> TCMB'den çek</button><button className="btn primary" onClick={() => saveR()}><Save /> Kaydet</button></>}>
        <div className="form-grid">
          <Field label="USD / TL"><NumInput value={r.usdTry} onChange={(v) => setR({ ...r, usdTry: v })} /></Field>
          <Field label="EUR / TL"><NumInput value={r.eurTry} onChange={(v) => setR({ ...r, eurTry: v })} /></Field>
          <Field label="Elle USD / TL" hint="Doluysa hesaplarda bu kullanılır"><NumInput value={r.manualUsdTry} onChange={(v) => setR({ ...r, manualUsdTry: v })} /></Field>
          <Field label="Elle EUR / TL"><NumInput value={r.manualEurTry} onChange={(v) => setR({ ...r, manualEurTry: v })} /></Field>
        </div>
      </Card>
      <Card title="LME bakır (ticaret)" sub="Bakır tekliflerinde maliyet = LME + ürün primi. Kablo maliyetindeki LME, Eskalasyon ekranından yönetilir."
        actions={<button className="btn primary" onClick={() => saveL()}><Save /> Kaydet</button>}>
        <div className="form-grid">
          <Field label="LME ($/ton)"><NumInput value={l.perTon} onChange={(v) => setL({ ...l, perTon: v })} /></Field>
          <Field label="Varsayılan prim ($/ton)"><NumInput value={l.defaultPremiumPerTon} onChange={(v) => setL({ ...l, defaultPremiumPerTon: v })} /></Field>
        </div>
        {hist.length > 0 && (
          <table className="tbl compact" style={{ marginTop: 18 }}><tbody>
            {hist.map(([d, v]) => <tr key={d}><td>{d}</td><td className="num">{num(v, 2)}</td></tr>)}
          </tbody></table>
        )}
      </Card>
    </div>
  );
}

function Defaults() {
  const [d, setD, save] = useSetting("quote_defaults");
  const [t, setT, saveT] = useSetting("shipment_templates");
  const ship = d.shipment || {};
  const setShip = (k: string, v: any) => setD({ ...d, shipment: { ...ship, [k]: v } });
  const templates: any[] = t.items || [];
  return (
    <div className="grid g2" style={{ alignItems: "start" }}>
      <Card title="Yeni teklif varsayılanları" actions={<button className="btn primary" onClick={() => save()}><Save /> Kaydet</button>}>
        <div className="form-grid">
          <Field label="Para birimi"><Select allowEmpty={false} value={d.currency} options={CURRENCIES} onChange={(v) => setD({ ...d, currency: v })} /></Field>
          <Field label="KDV modu"><Select allowEmpty={false} value={d.vat_mode} options={VAT_MODES} onChange={(v) => setD({ ...d, vat_mode: v })} /></Field>
          <Field label="KDV oranı"><NumInput value={d.vat_rate} onChange={(v) => setD({ ...d, vat_rate: v })} /></Field>
          <Field label="Teslim şekli"><input className="input" value={ship.delivery_term || ""} onChange={(e) => setShip("delivery_term", e.target.value)} /></Field>
          <Field label="Yükleme yeri"><input className="input" value={ship.place_of_loading || ""} onChange={(e) => setShip("place_of_loading", e.target.value)} /></Field>
          <Field label="Menşei"><input className="input" value={ship.origin || ""} onChange={(e) => setShip("origin", e.target.value)} /></Field>
          <Field label="Ödeme şartı"><input className="input" value={ship.payment_term || ""} onChange={(e) => setShip("payment_term", e.target.value)} /></Field>
          <Field label="KDV notu" className="span2"><textarea className="input" value={ship.vat_note || ""} onChange={(e) => setShip("vat_note", e.target.value)} /></Field>
        </div>
      </Card>
      <Card title="Sevkiyat şablonları" sub="Teklifte tek tıkla sevkiyat bilgilerini doldurur" pad={false}
        actions={<><button className="btn" onClick={() => setT({ items: [...templates, { name: "Yeni şablon", info: { ...ship } }] })}><Plus /> Şablon</button>
          <button className="btn primary" onClick={() => saveT()}><Save /> Kaydet</button></>}>
        {!templates.length ? <div className="card-body"><Alert>Henüz şablon yok.</Alert></div> : (
          <table className="tbl"><tbody>
            {templates.map((x, i) => (
              <tr key={i}>
                <td><input className="input sm" value={x.name} onChange={(e) => setT({ items: templates.map((y, j) => (j === i ? { ...y, name: e.target.value } : y)) })} />
                  <div className="muted small" style={{ marginTop: 4 }}>{x.info?.delivery_term} · {x.info?.place_of_loading} · {x.info?.payment_term}</div></td>
                <td className="right"><button className="btn ghost icon sm" onClick={() => setT({ items: templates.filter((_, j) => j !== i) })}><Trash2 size={15} /></button></td>
              </tr>
            ))}
          </tbody></table>
        )}
      </Card>
    </div>
  );
}
