import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Info, Inbox, Search, X } from "lucide-react";

// ---- Bildirimler -----------------------------------------------------------------------------
type Toast = { id: number; text: string; kind: "info" | "error" | "success" };
const ToastCtx = createContext<(text: string, kind?: Toast["kind"]) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, kind: Toast["kind"] = "info") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, text, kind }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "error" ? 6000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/** Hata yakalayip bildirim gosteren yardimci. */
export function useRun() {
  const toast = useToast();
  return useCallback(
    async <T,>(fn: () => Promise<T>, success?: string): Promise<T | undefined> => {
      try {
        const r = await fn();
        if (success) toast(success, "success");
        return r;
      } catch (e) {
        toast((e as Error).message || "İşlem başarısız", "error");
        return undefined;
      }
    },
    [toast],
  );
}

// ---- Veri yukleme ----------------------------------------------------------------------------
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | undefined>();
  const [error, setError] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  const reload = useCallback(() => {
    const my = ++seq.current;
    setLoading(true);
    fn()
      .then((d) => my === seq.current && (setData(d), setError("")))
      .catch((e) => my === seq.current && setError(e.message))
      .finally(() => my === seq.current && setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(reload, [reload]);
  return { data, error, loading, reload, setData };
}

export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

// ---- Yerlesim parcalari ----------------------------------------------------------------------
export function PageHead({ title, sub, actions }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Card({ title, sub, actions, children, pad = true, className = "" }:
  { title?: ReactNode; sub?: ReactNode; actions?: ReactNode; children?: ReactNode; pad?: boolean; className?: string }) {
  return (
    <div className={`card ${className}`}>
      {(title || actions) && (
        <div className="card-head">
          <div>
            {title && <h3>{title}</h3>}
            {sub && <p>{sub}</p>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {pad ? <div className="card-body">{children}</div> : children}
    </div>
  );
}

export const Loading = ({ text = "Yükleniyor…" }: { text?: string }) => (
  <div className="loading"><div className="spinner" />{text}</div>
);

export const Empty = ({ text = "Kayıt yok", children }: { text?: string; children?: ReactNode }) => (
  <div className="empty"><Inbox /><div>{text}</div>{children && <div style={{ marginTop: 14 }}>{children}</div>}</div>
);

export function Alert({ kind = "info", children }: { kind?: "info" | "warn" | "error"; children: ReactNode }) {
  return <div className={`alert ${kind}`}>{kind === "info" ? <Info /> : <AlertTriangle />}<div>{children}</div></div>;
}

export function Badge({ color = "", children }: { color?: string; children: ReactNode }) {
  return <span className={`badge ${color}`}>{children}</span>;
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: [T, ReactNode][] }) {
  return (
    <div className="tabs">
      {items.map(([k, label]) => (
        <button key={k} className={`tab ${value === k ? "active" : ""}`} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function Seg<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: [T, ReactNode][] }) {
  return (
    <div className="seg">
      {items.map(([k, label]) => (
        <button key={k} type="button" className={value === k ? "active" : ""} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function SearchBox({ value, onChange, placeholder = "Ara…" }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  return (
    <div className="search">
      <Search />
      <input className="input" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

// ---- Pencereler ------------------------------------------------------------------------------
export function Drawer({ title, onClose, children, footer, width }:
  { title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number }) {
  useEsc(onClose);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="drawer" style={width ? { width: `min(${width}px, 100vw)` } : undefined}>
        <div className="dialog-head"><h2>{title}</h2><button className="btn ghost icon" onClick={onClose}><X /></button></div>
        <div className="dialog-body">{children}</div>
        {footer && <div className="dialog-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide }:
  { title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEsc(onClose);
  return (
    <div className="overlay center" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? "wide" : ""}`}>
        <div className="dialog-head"><h2>{title}</h2><button className="btn ghost icon" onClick={onClose}><X /></button></div>
        <div className="dialog-body">{children}</div>
        {footer && <div className="dialog-foot">{footer}</div>}
      </div>
    </div>
  );
}

function useEsc(fn: () => void) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && fn();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [fn]);
}

/** Onay penceresi (Promise tabanli). */
let confirmHandler: ((msg: string) => Promise<boolean>) | null = null;
export const confirmBox = (msg: string) => (confirmHandler ? confirmHandler(msg) : Promise.resolve(window.confirm(msg)));
export function ConfirmHost() {
  const [state, setState] = useState<{ msg: string; resolve: (b: boolean) => void } | null>(null);
  useEffect(() => {
    confirmHandler = (msg) => new Promise((resolve) => setState({ msg, resolve }));
    return () => { confirmHandler = null; };
  }, []);
  if (!state) return null;
  const done = (b: boolean) => { state.resolve(b); setState(null); };
  return (
    <Modal title="Onay" onClose={() => done(false)}
      footer={<><button className="btn" onClick={() => done(false)}>Vazgeç</button><button className="btn primary" onClick={() => done(true)}>Evet</button></>}>
      <p style={{ margin: 0, lineHeight: 1.6 }}>{state.msg}</p>
    </Modal>
  );
}

// ---- Form alanlari ---------------------------------------------------------------------------
export function Field({ label, required, hint, children, className = "" }:
  { label?: ReactNode; required?: boolean; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={`field ${className}`}>
      {label && <label>{label}{required && <span className="req"> *</span>}</label>}
      {children}
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

/** Turkce ondalik destekli sayi kutusu: yazarken metin, odak kaybinda sayi. */
export function NumInput({ value, onChange, dec = 4, className = "", placeholder, disabled }:
  { value: number | null | undefined; onChange: (v: number | null) => void; dec?: number; className?: string; placeholder?: string; disabled?: boolean }) {
  const fmt = (v: number | null | undefined) =>
    v === null || v === undefined || Number.isNaN(v) ? "" : new Intl.NumberFormat("tr-TR", { maximumFractionDigits: dec, useGrouping: false }).format(v);
  const [text, setText] = useState(fmt(value));
  const focused = useRef(false);
  useEffect(() => { if (!focused.current) setText(fmt(value)); }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <input className={`input num ${className}`} value={text} placeholder={placeholder} disabled={disabled} inputMode="decimal"
      onFocus={() => (focused.current = true)}
      onChange={(e) => {
        setText(e.target.value);
        const t = e.target.value.trim().replace(/\s/g, "");
        if (t === "") return onChange(null);
        const norm = /^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(t) ? t.replace(/\./g, "").replace(",", ".") : t.replace(",", ".");
        const n = Number(norm);
        if (Number.isFinite(n)) onChange(n);
      }}
      onBlur={() => { focused.current = false; setText(fmt(value)); }} />
  );
}

export type Option = { value: string; label: string };
export function Select({ value, onChange, options, placeholder, className = "", allowEmpty = true }:
  { value: string | number | null | undefined; onChange: (v: string) => void; options: Option[]; placeholder?: string; className?: string; allowEmpty?: boolean }) {
  return (
    <select className={`input ${className}`} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
      {allowEmpty && <option value="">{placeholder || "Seçiniz"}</option>}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

/** Serbest yazilabilir + listeden secilebilir kutu (datalist). */
let dlSeq = 0;
export function Combo({ value, onChange, options, placeholder, className = "" }:
  { value: string; onChange: (v: string) => void; options: Option[]; placeholder?: string; className?: string }) {
  const [id] = useState(() => `dl${++dlSeq}`);
  return (
    <>
      <input className={`input ${className}`} list={id} value={value ?? ""} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      <datalist id={id}>{options.map((o) => <option key={o.value} value={o.value}>{o.label !== o.value ? o.label : undefined}</option>)}</datalist>
    </>
  );
}
