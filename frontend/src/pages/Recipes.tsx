import { useEffect, useState } from "react";
import { FlaskConical, Plus, Trash2, X } from "lucide-react";
import { api } from "../api";
import { num } from "../format";
import { useSession } from "../session";
import { Badge, Card, Drawer, Empty, Field, Loading, NumInput, PageHead, SearchBox, Select, Seg, confirmBox, useDebounced, useLoad, useRun, type Option } from "../components/ui";

const blank = () => ({ name: "", shore: null, density: null, wastage_percent: 0, extra_cost_per_kg: 0, extra_cost_currency: "USD", notes: "", properties: [] as string[], items: [{ raw_id: "", amount_kg: null }] });

export default function Recipes() {
  const { can } = useSession();
  const run = useRun();
  const [cur, setCur] = useState("EUR");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const list = useLoad<any[]>(() => api.get("/recipes", { currency: cur, q: dq }), [cur, dq]);
  const [edit, setEdit] = useState<any>(null);
  const [raws, setRaws] = useState<any[]>([]);
  const [prop, setProp] = useState("");
  useEffect(() => { api.get("/resources/raw_materials", { limit: 5000 }).then((r) => setRaws(r.items)); }, []);
  const rawOpts: Option[] = raws.map((r) => ({ value: String(r.id), label: `${r.name} (${num(r.price_per_kg, 3)} ${r.currency}/kg)` }));
  const writable = can("trade", true);
  const total = edit ? edit.items.reduce((s: number, i: any) => s + (i.amount_kg || 0), 0) : 0;

  const save = async () => {
    const body = { ...edit, items: edit.items.filter((i: any) => i.raw_id).map((i: any) => ({ raw_id: Number(i.raw_id), amount_kg: i.amount_kg })) };
    const r = await run(() => (edit.id ? api.put(`/recipes/${edit.id}`, body) : api.post("/recipes", body)), "Reçete kaydedildi");
    if (r) { setEdit(null); list.reload(); }
  };
  const remove = async () => {
    if (!(await confirmBox(`"${edit.name}" reçetesi silinsin mi?`))) return;
    if (await run(() => api.del(`/recipes/${edit.id}`), "Silindi")) { setEdit(null); list.reload(); }
  };
  const setItem = (i: number, patch: any) => setEdit({ ...edit, items: edit.items.map((x: any, j: number) => (j === i ? { ...x, ...patch } : x)) });

  return (
    <>
      <PageHead title="Reçeteler" sub="Granül reçeteleri: hammadde oranları, fire ve ek maliyetle kg maliyeti hesaplanır."
        actions={<>
          <Seg value={cur} onChange={setCur} items={[["EUR", "EUR"], ["USD", "USD"], ["TRY", "TL"]]} />
          {writable && <button className="btn primary" onClick={() => setEdit(blank())}><Plus /> Yeni reçete</button>}
        </>} />
      <Card pad={false} actions={<SearchBox value={q} onChange={setQ} placeholder="Reçete veya özellik ara…" />}>
        {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty text="Henüz reçete yok" /> : (
          <table className="tbl">
            <thead><tr><th>Reçete</th><th>Özellikler</th><th className="num">Shore</th><th className="num">Toplam kg</th><th className="num">Fire %</th><th className="num">Maliyet ({cur}/kg)</th><th className="num">{cur}/ton</th></tr></thead>
            <tbody>
              {list.data.map((r) => (
                <tr key={r.id} className="click" onClick={() => setEdit({ ...r, items: r.items.map((i: any) => ({ raw_id: String(i.raw_id), amount_kg: i.amount_kg })) })}>
                  <td style={{ fontWeight: 600 }}><FlaskConical size={15} className="muted" style={{ verticalAlign: -2 }} /> {r.name}</td>
                  <td><div className="chip-row">{r.properties.map((p: string) => <Badge key={p} color="teal">{p}</Badge>)}</div></td>
                  <td className="num">{num(r.shore, 0)}</td>
                  <td className="num">{num(r.total_kg, 2)}</td>
                  <td className="num">{num(r.wastage_percent, 2)}</td>
                  <td className="num" style={{ fontWeight: 600 }}>{num(r.cost_per_kg, 4)}</td>
                  <td className="num">{num(r.cost_per_kg != null ? r.cost_per_kg * 1000 : null, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {edit && (
        <Drawer width={820} title={edit.id ? edit.name : "Yeni reçete"} onClose={() => setEdit(null)}
          footer={<>
            {edit.id && writable && <button className="btn danger" style={{ marginRight: "auto" }} onClick={remove}><Trash2 /> Sil</button>}
            <button className="btn" onClick={() => setEdit(null)}>Vazgeç</button>
            {writable && <button className="btn primary" onClick={save}>Kaydet</button>}
          </>}>
          <div className="stack">
            <div className="form-grid">
              <Field label="Reçete adı" required className="span2"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
              <Field label="Shore"><NumInput value={edit.shore} onChange={(v) => setEdit({ ...edit, shore: v })} /></Field>
              <Field label="Yoğunluk"><NumInput value={edit.density} onChange={(v) => setEdit({ ...edit, density: v })} /></Field>
              <Field label="Fire (%)"><NumInput value={edit.wastage_percent} onChange={(v) => setEdit({ ...edit, wastage_percent: v })} /></Field>
              <Field label="Ek maliyet (kg başına)">
                <div className="row" style={{ flexWrap: "nowrap" }}>
                  <NumInput value={edit.extra_cost_per_kg} onChange={(v) => setEdit({ ...edit, extra_cost_per_kg: v })} />
                  <Select allowEmpty={false} className="" value={edit.extra_cost_currency} onChange={(v) => setEdit({ ...edit, extra_cost_currency: v })}
                    options={["USD", "EUR", "TRY"].map((c) => ({ value: c, label: c }))} />
                </div>
              </Field>
              <Field label="Özellikler (etiket)" className="span2">
                <div className="chip-row" style={{ marginBottom: 8 }}>
                  {edit.properties.map((p: string) => (
                    <span key={p} className="badge teal">{p}<X size={13} style={{ cursor: "pointer" }} onClick={() => setEdit({ ...edit, properties: edit.properties.filter((x: string) => x !== p) })} /></span>
                  ))}
                </div>
                <input className="input" value={prop} placeholder="Yazıp Enter'a basın (ör. UV dayanımlı)" onChange={(e) => setProp(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && prop.trim()) { e.preventDefault(); setEdit({ ...edit, properties: [...edit.properties, prop.trim()] }); setProp(""); } }} />
              </Field>
            </div>
            <Card title="Hammaddeler" sub={`Toplam ${num(total, 2)} kg`} pad={false}
              actions={<button className="btn sm" onClick={() => setEdit({ ...edit, items: [...edit.items, { raw_id: "", amount_kg: null }] })}><Plus /> Ekle</button>}>
              <table className="tbl lines">
                <thead><tr><th>Hammadde</th><th className="num" style={{ width: 140 }}>Miktar (kg)</th><th className="num" style={{ width: 90 }}>Oran</th><th /></tr></thead>
                <tbody>
                  {edit.items.map((it: any, i: number) => (
                    <tr key={i}>
                      <td><Select value={it.raw_id} options={rawOpts} placeholder="Hammadde seçin" onChange={(v) => setItem(i, { raw_id: v })} /></td>
                      <td><NumInput value={it.amount_kg} onChange={(v) => setItem(i, { amount_kg: v })} /></td>
                      <td className="num">{total ? num(((it.amount_kg || 0) / total) * 100, 1) + "%" : "–"}</td>
                      <td><button className="btn ghost icon sm" onClick={() => setEdit({ ...edit, items: edit.items.filter((_: any, j: number) => j !== i) })}><Trash2 size={15} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Field label="Notlar"><textarea className="input" value={edit.notes || ""} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
            {edit.cost_per_kg != null && <div className="muted">Kayıtlı maliyet: <b>{num(edit.cost_per_kg, 4)} {cur}/kg</b> (kaydettikten sonra güncellenir)</div>}
          </div>
        </Drawer>
      )}
    </>
  );
}
