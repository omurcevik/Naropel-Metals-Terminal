import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { date, num } from "../format";
import { useSession } from "../session";
import {
  Badge, Card, Combo, Drawer, Empty, Field, Loading, NumInput, SearchBox, Select, confirmBox, useDebounced, useLoad, useRun,
  type Option,
} from "./ui";

export type FieldDef = {
  key: string; label: string; type: string; required?: boolean; list?: boolean; width?: number; section?: string; hint?: string;
  hidden?: boolean; options?: (string | [string, string])[]; list_key?: string; ref?: string; ref_filter?: Record<string, string[]>;
  default?: unknown; builtin?: boolean;
};
export type Schema = { key: string; title: string; module: string; fields: FieldDef[] };

const refCache: Record<string, Promise<Option[]>> = {};
export function refOptions(ref: string, filter?: Record<string, string[]>): Promise<Option[]> {
  const ft = filter?.type?.join(",") || "";
  const k = `${ref}|${ft}`;
  if (!refCache[k]) {
    refCache[k] = api.get(`/resources/${ref}`, { limit: 5000, filter_type: ft }).then((r) =>
      r.items.map((x: any) => ({ value: String(x.id), label: x.company || x.name || `#${x.id}` })));
    setTimeout(() => delete refCache[k], 30_000);
  }
  return refCache[k];
}
export const clearRefCache = () => Object.keys(refCache).forEach((k) => delete refCache[k]);

function useRefOptions(f: FieldDef) {
  const [opts, setOpts] = useState<Option[]>([]);
  useEffect(() => {
    if (f.type === "ref" && f.ref) refOptions(f.ref, f.ref_filter).then(setOpts).catch(() => setOpts([]));
  }, [f.type, f.ref, f.ref_filter]);
  return opts;
}

/** Ekranda duzenlenebilen tanim listesinden secim; listede yoksa tek tikla eklenir. */
export function LookupInput({ listKey, value, onChange, placeholder }: { listKey: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  const { lookupOptions, reloadLookups, can } = useSession();
  const run = useRun();
  const opts = lookupOptions(listKey);
  const missing = !!value && !opts.some((o) => o.value === value);
  return (
    <div>
      <Combo value={value} onChange={onChange} options={opts} placeholder={placeholder} />
      {missing && can("settings", true) && (
        <button type="button" className="btn ghost sm" style={{ marginTop: 4, color: "var(--primary)" }} title={`"${value}" değerini seçenek listesine ekle`}
          onClick={() => run(async () => { await api.post(`/lookups/${listKey}`, { value }); await reloadLookups(); }, `"${value}" listeye eklendi`)}>
          <Plus /> Listeye ekle
        </button>
      )}
    </div>
  );
}

export function FieldInput({ f, value, onChange }: { f: FieldDef; value: any; onChange: (v: any) => void }) {
  const refOpts = useRefOptions(f);
  switch (f.type) {
    case "textarea":
      return <textarea className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value)} />;
    case "number":
      return <NumInput value={value ?? null} onChange={onChange} />;
    case "bool":
      return <label className="check"><input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} /> Evet</label>;
    case "select":
      return <Select value={value ?? ""} onChange={onChange}
        options={(f.options || []).map((o) => (Array.isArray(o) ? { value: o[0], label: o[1] } : { value: o, label: o }))} />;
    case "date":
      return <input type="date" className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)} />;
    case "lookup":
      return <LookupInput listKey={f.list_key || ""} value={value ?? ""} onChange={onChange} />;
    case "ref":
      return <Select value={value ?? ""} onChange={(v) => onChange(v ? Number(v) : null)} options={refOpts} />;
    default:
      return <input className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value)} />;
  }
}

export function DynamicForm({ schema, value, onChange }: { schema: Schema; value: Record<string, any>; onChange: (v: Record<string, any>) => void }) {
  const fields = schema.fields.filter((f) => !f.hidden);
  const out: ReactNode[] = [];
  let section = "";
  for (const f of fields) {
    if (f.section && f.section !== section) {
      section = f.section;
      out.push(<div key={"s-" + section} className="form-section">{section}</div>);
    }
    out.push(
      <Field key={f.key} label={f.label} required={f.required} hint={f.hint} className={(f.width || 1) > 1 || f.type === "textarea" ? "span2" : ""}>
        <FieldInput f={f} value={value[f.key]} onChange={(v) => onChange({ ...value, [f.key]: v })} />
      </Field>,
    );
  }
  return <div className="form-grid">{out}</div>;
}

export function displayValue(f: FieldDef, v: any, refLabels?: Record<string, string>) {
  if (v === null || v === undefined || v === "") return <span className="muted">–</span>;
  if (f.type === "bool") return v ? <Badge color="green">Evet</Badge> : <Badge>Hayır</Badge>;
  if (f.type === "number") return num(v, 4, 0);
  if (f.type === "date") return date(v);
  if (f.type === "select") {
    const o = (f.options || []).find((o) => (Array.isArray(o) ? o[0] : o) === v);
    return Array.isArray(o) ? o[1] : String(v);
  }
  if (f.type === "ref") return refLabels?.[String(v)] || `#${v}`;
  return String(v);
}

/** Genel kayit sayfasi: arama + liste + yan pencerede form. */
export function ResourceList({ resource, title, sub, extraFilter, onRowClick, renderExtra }: {
  resource: string; title?: string; sub?: ReactNode; extraFilter?: ReactNode; onRowClick?: (row: any) => void;
  renderExtra?: (row: any) => ReactNode;
}) {
  const { can } = useSession();
  const run = useRun();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [typeFilter, setTypeFilter] = useState("");
  const schema = useLoad<Schema>(() => api.get(`/resources/${resource}/schema`), [resource]);
  const list = useLoad<{ items: any[]; total: number }>(() => api.get(`/resources/${resource}`, { q: dq, filter_type: typeFilter }), [resource, dq, typeFilter]);
  const [edit, setEdit] = useState<Record<string, any> | null>(null);
  const [refLabels, setRefLabels] = useState<Record<string, Record<string, string>>>({});
  const writable = schema.data ? can(schema.data.module, true) : false;

  const cols = useMemo(() => (schema.data?.fields || []).filter((f) => f.list && !f.hidden), [schema.data]);
  useEffect(() => {
    cols.filter((f) => f.type === "ref" && f.ref).forEach((f) =>
      refOptions(f.ref!, f.ref_filter).then((o) => setRefLabels((x) => ({ ...x, [f.key]: Object.fromEntries(o.map((i) => [i.value, i.label])) }))));
  }, [cols]);

  const openNew = () => {
    const d: Record<string, any> = {};
    schema.data?.fields.forEach((f) => f.default !== undefined && (d[f.key] = f.default));
    setEdit(d);
  };
  const save = async () => {
    if (!edit) return;
    const r = await run(() => (edit.id ? api.put(`/resources/${resource}/${edit.id}`, edit) : api.post(`/resources/${resource}`, edit)), "Kaydedildi");
    if (r) { setEdit(null); clearRefCache(); list.reload(); }
  };
  const remove = async () => {
    if (!edit?.id || !(await confirmBox("Bu kaydı silmek istediğinize emin misiniz?"))) return;
    if (await run(() => api.del(`/resources/${resource}/${edit.id}`), "Silindi")) { setEdit(null); clearRefCache(); list.reload(); }
  };
  const hasType = schema.data?.fields.some((f) => f.key === "type" && f.type === "select");

  return (
    <Card pad={false} title={title || schema.data?.title} sub={sub ?? (list.data ? `${list.data.total} kayıt` : "")}
      actions={<>
        {hasType && (
          <Select value={typeFilter} onChange={setTypeFilter} placeholder="Tümü"
            options={[{ value: "customer,both", label: "Müşteriler" }, { value: "supplier,both", label: "Tedarikçiler" }]} />
        )}
        {extraFilter}
        <SearchBox value={q} onChange={setQ} />
        {writable && <button className="btn primary" onClick={openNew}><Plus /> Yeni</button>}
      </>}>
      {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? <Empty text={q ? "Aramaya uygun kayıt yok" : "Henüz kayıt yok"} /> : (
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr>{cols.map((c) => <th key={c.key} className={c.type === "number" ? "num" : ""}>{c.label}</th>)}{renderExtra && <th />}<th /></tr></thead>
            <tbody>
              {list.data.items.map((row) => (
                <tr key={row.id} className="click" onClick={() => (onRowClick ? onRowClick(row) : setEdit({ ...row }))}>
                  {cols.map((c, i) => (
                    <td key={c.key} className={c.type === "number" ? "num" : ""} style={i === 0 ? { fontWeight: 600 } : undefined}>
                      {displayValue(c, row[c.key], refLabels[c.key])}
                    </td>
                  ))}
                  {renderExtra && <td>{renderExtra(row)}</td>}
                  <td className="right"><Pencil size={16} className="muted" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {edit && schema.data && (
        <Drawer title={edit.id ? "Kaydı Düzenle" : `Yeni ${schema.data.title}`} onClose={() => setEdit(null)}
          footer={<>
            {edit.id && writable && <button className="btn danger" style={{ marginRight: "auto" }} onClick={remove}><Trash2 /> Sil</button>}
            <button className="btn" onClick={() => setEdit(null)}>Vazgeç</button>
            {writable && <button className="btn primary" onClick={save}>Kaydet</button>}
          </>}>
          <DynamicForm schema={schema.data} value={edit} onChange={setEdit} />
        </Drawer>
      )}
    </Card>
  );
}
