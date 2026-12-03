import { useState } from "react";
import { Plus, Save } from "lucide-react";
import { api } from "../api";
import { dateTime } from "../format";
import { useSession } from "../session";
import { Alert, Badge, Card, Drawer, Empty, Field, Loading, PageHead, SearchBox, Select, Tabs, useDebounced, useLoad, useRun } from "../components/ui";

export default function Users() {
  const [tab, setTab] = useState<"users" | "roles" | "logs" | "me">("users");
  const { can } = useSession();
  return (
    <>
      <PageHead title="Kullanıcılar ve Loglar" sub="Kullanıcılar, roller ve modül bazlı yetkiler; yapılan tüm işlemlerin kaydı." />
      <Tabs value={tab} onChange={setTab} items={[...(can("users") ? [["users", "Kullanıcılar"], ["roles", "Roller ve yetkiler"], ["logs", "İşlem kayıtları"]] as const : []), ["me", "Şifremi değiştir"]] as any} />
      {tab === "users" && <UserList />}
      {tab === "roles" && <Roles />}
      {tab === "logs" && <Logs />}
      {tab === "me" && <MyPassword />}
    </>
  );
}

function UserList() {
  const run = useRun();
  const users = useLoad<any[]>(() => api.get("/users"), []);
  const roles = useLoad<any[]>(() => api.get("/roles"), []);
  const [edit, setEdit] = useState<any>(null);
  const save = async () => {
    const body = { ...edit, role_id: edit.role_id ? Number(edit.role_id) : null };
    if (await run(() => (edit.id ? api.put(`/users/${edit.id}`, body) : api.post("/users", body)), "Kullanıcı kaydedildi")) { setEdit(null); users.reload(); }
  };
  return (
    <Card pad={false} actions={<button className="btn primary" onClick={() => setEdit({ username: "", full_name: "", email: "", password: "", role_id: "", active: true })}><Plus /> Yeni kullanıcı</button>}>
      {!users.data ? <Loading /> : (
        <table className="tbl">
          <thead><tr><th>Kullanıcı</th><th>Ad soyad</th><th>Rol</th><th>Durum</th><th>Son giriş</th></tr></thead>
          <tbody>{users.data.map((u) => (
            <tr key={u.id} className="click" onClick={() => setEdit({ ...u, password: "" })}>
              <td style={{ fontWeight: 600 }}>{u.username}</td><td>{u.full_name}</td><td>{u.role}</td>
              <td>{u.active ? <Badge color="green">Aktif</Badge> : <Badge>Pasif</Badge>} {!u.has_password && <Badge color="amber">Şifre yok</Badge>}</td>
              <td className="muted">{dateTime(u.last_login_at)}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
      {edit && (
        <Drawer title={edit.id ? edit.username : "Yeni kullanıcı"} onClose={() => setEdit(null)}
          footer={<><button className="btn" onClick={() => setEdit(null)}>Vazgeç</button><button className="btn primary" onClick={save}>Kaydet</button></>}>
          <div className="form-grid">
            {!edit.id && <Field label="Kullanıcı adı" required hint="Türkçe karakterler otomatik dönüştürülür (ömür → omur)"><input className="input" value={edit.username} onChange={(e) => setEdit({ ...edit, username: e.target.value })} /></Field>}
            <Field label="Ad soyad"><input className="input" value={edit.full_name} onChange={(e) => setEdit({ ...edit, full_name: e.target.value })} /></Field>
            <Field label="E-posta"><input className="input" value={edit.email || ""} onChange={(e) => setEdit({ ...edit, email: e.target.value })} /></Field>
            <Field label="Rol"><Select value={edit.role_id ?? ""} onChange={(v) => setEdit({ ...edit, role_id: v })} options={(roles.data || []).map((r) => ({ value: String(r.id), label: r.name }))} /></Field>
            <Field label={edit.id ? "Yeni şifre" : "Şifre"} required={!edit.id} hint={edit.id ? "Boş bırakılırsa değişmez" : "En az 6 karakter"}>
              <input className="input" type="password" value={edit.password} onChange={(e) => setEdit({ ...edit, password: e.target.value })} autoComplete="new-password" />
            </Field>
            <Field label="Durum"><label className="check"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Aktif</label></Field>
          </div>
        </Drawer>
      )}
    </Card>
  );
}

const LEVELS = [{ value: "none", label: "Yok" }, { value: "read", label: "Görüntüle" }, { value: "write", label: "Düzenle" }];

function Roles() {
  const run = useRun();
  const roles = useLoad<any[]>(() => api.get("/roles"), []);
  const modules = useLoad<Record<string, string>>(() => api.get("/modules"), []);
  const [list, setList] = useState<any[] | null>(null);
  const data = list || roles.data;
  if (!data || !modules.data) return <Loading />;
  const set = (i: number, p: any) => setList(data.map((r, j) => (j === i ? { ...r, ...p } : r)));
  const save = async (r: any) => { if (await run(() => api.post("/roles", r), "Rol kaydedildi")) { setList(null); roles.reload(); } };
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="btn" onClick={() => setList([...data, { name: "Yeni rol", is_admin: false, permissions: {} }])}><Plus /> Yeni rol</button>
      </div>
      <Card pad={false}>
        <div className="table-wrap">
          <table className="tbl compact">
            <thead><tr><th>Rol</th><th>Yönetici</th>{Object.values(modules.data).map((m) => <th key={m} style={{ minWidth: 120 }}>{m}</th>)}<th /></tr></thead>
            <tbody>
              {data.map((r, i) => (
                <tr key={r.id ?? `n${i}`}>
                  <td><input className="input sm" value={r.name} onChange={(e) => set(i, { name: e.target.value })} /></td>
                  <td><input type="checkbox" checked={r.is_admin} onChange={(e) => set(i, { is_admin: e.target.checked })} /></td>
                  {Object.keys(modules.data!).map((m) => (
                    <td key={m}>{r.is_admin ? <Badge color="green">Tam</Badge> : (
                      <Select className="sm" allowEmpty={false} value={r.permissions?.[m] || "none"} options={LEVELS}
                        onChange={(v) => set(i, { permissions: { ...r.permissions, [m]: v } })} />
                    )}</td>
                  ))}
                  <td><button className="btn sm primary" onClick={() => save(r)}><Save size={14} /> Kaydet</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Logs() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const logs = useLoad<any[]>(() => api.get("/logs", { q: dq }), [dq]);
  return (
    <Card pad={false} actions={<SearchBox value={q} onChange={setQ} placeholder="Kullanıcı, işlem veya mesaj ara…" />}>
      {!logs.data ? <Loading /> : !logs.data.length ? <Empty /> : (
        <table className="tbl compact">
          <thead><tr><th>Zaman</th><th>Kullanıcı</th><th>İşlem</th><th>Kayıt</th><th>Açıklama</th></tr></thead>
          <tbody>{logs.data.map((l) => (
            <tr key={l.id}><td className="nowrap">{dateTime(l.at)}</td><td>{l.username}</td><td><Badge>{l.action}</Badge></td>
              <td className="muted">{l.entity} {l.entity_id}</td><td>{l.message}</td></tr>
          ))}</tbody>
        </table>
      )}
    </Card>
  );
}

function MyPassword() {
  const run = useRun();
  const [f, setF] = useState({ old_password: "", new_password: "", again: "" });
  const save = async () => {
    if (f.new_password !== f.again) return run(() => Promise.reject(new Error("Yeni şifreler aynı değil")));
    if (await run(() => api.post("/auth/change-password", f), "Şifreniz değiştirildi")) setF({ old_password: "", new_password: "", again: "" });
  };
  return (
    <Card title="Şifremi değiştir">
      <div className="stack" style={{ maxWidth: 420 }}>
        <Alert>Şifreniz en az 6 karakter olmalıdır.</Alert>
        <Field label="Mevcut şifre"><input type="password" className="input" value={f.old_password} onChange={(e) => setF({ ...f, old_password: e.target.value })} /></Field>
        <Field label="Yeni şifre"><input type="password" className="input" value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
        <Field label="Yeni şifre (tekrar)"><input type="password" className="input" value={f.again} onChange={(e) => setF({ ...f, again: e.target.value })} /></Field>
        <button className="btn primary" onClick={save}>Şifreyi değiştir</button>
      </div>
    </Card>
  );
}
