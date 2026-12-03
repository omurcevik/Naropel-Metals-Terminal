import { useState } from "react";
import { useSession } from "../session";
import { Alert, Field } from "../components/ui";

export default function Login() {
  const { login } = useSession();
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await login(u, p);
    } catch (x) {
      setErr((x as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="login-wrap">
      <div className="login-hero">
        <div className="brand" style={{ padding: 0 }}>
          <div className="brand-logo">N</div>
          <div className="brand-name">Naropel ERP</div>
        </div>
        <div>
          <h1>Kablo maliyetinden teklife, siparişten tahsilata tek ekran.</h1>
          <p>Bakır, granül ve al-sat ticareti; kablo maliyet hesabı, eskalasyon ve fiyat listeleri; stok, satın alma ve finans.</p>
        </div>
        <div className="small" style={{ color: "#8ea3c0" }}>© Naropel</div>
      </div>
      <div className="login-form">
        <form className="login-card stack" onSubmit={submit}>
          <div>
            <h1>Giriş yap</h1>
            <p className="muted">Kullanıcı adınız ve şifrenizle devam edin.</p>
          </div>
          {err && <Alert kind="error">{err}</Alert>}
          <Field label="Kullanıcı adı"><input className="input" autoFocus value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" /></Field>
          <Field label="Şifre"><input className="input" type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" /></Field>
          <button className="btn primary" style={{ height: 46 }} disabled={busy || !u || !p}>{busy ? "Giriş yapılıyor…" : "Giriş yap"}</button>
        </form>
      </div>
    </div>
  );
}
