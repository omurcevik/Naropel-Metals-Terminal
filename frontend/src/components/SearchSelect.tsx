import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown, Plus, X } from "lucide-react";

export type SSItem = { id: number | string; label: string; sub?: ReactNode; data?: any };

/**
 * Aranabilir secim kutusu. Yazdikca `search` ile sonuc getirir; listede yoksa `onCreate` ile yenisi olusturulur.
 * Menu `position: fixed` ile acilir, boylece kaydirilabilen tablolarin icinde de kesilmez.
 * Klavye: asagi/yukari ok, Enter secer, Esc kapatir.
 */
export function SearchSelect({ value, label, search, onPick, onClear, onCreate, createLabel = "Yeni oluştur", placeholder = "Ara…",
  className = "", autoFocus, inputRef }: {
  value: number | string | null | undefined; label: string; search: (q: string) => Promise<SSItem[]> | SSItem[];
  onPick: (item: SSItem) => void; onClear?: () => void; onCreate?: (text: string) => void; createLabel?: string;
  placeholder?: string; className?: string; autoFocus?: boolean; inputRef?: React.RefObject<HTMLInputElement | null>;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [items, setItems] = useState<SSItem[]>([]);
  const [hi, setHi] = useState(0);
  const [loading, setLoading] = useState(false);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const own = useRef<HTMLInputElement>(null);
  const ref = inputRef || own;
  const seq = useRef(0);

  useEffect(() => {
    if (!open) return;
    const my = ++seq.current;
    setLoading(true);
    const t = setTimeout(async () => {
      try {
        const r = await search(q);
        if (my === seq.current) { setItems(r); setHi(0); }
      } finally {
        if (my === seq.current) setLoading(false);
      }
    }, 180);
    return () => clearTimeout(t);
  }, [q, open]); // eslint-disable-line react-hooks/exhaustive-deps

  useLayoutEffect(() => {
    if (!open) return;
    const place = () => ref.current && setRect(ref.current.getBoundingClientRect());
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => { window.removeEventListener("scroll", place, true); window.removeEventListener("resize", place); };
  }, [open, ref]);

  const pick = (it: SSItem) => { onPick(it); setOpen(false); setQ(""); };
  const create = () => { onCreate?.(q.trim()); setOpen(false); setQ(""); };
  const total = items.length + (onCreate ? 1 : 0);
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); if (!open) setOpen(true); else setHi((h) => Math.min(h + 1, total - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
    else if (e.key === "Enter" && open) {
      e.preventDefault();
      if (loading) return; // sonuclar gelmeden Enter yanlislikla "yeni olustur"u secmesin
      if (hi < items.length) items[hi] && pick(items[hi]);
      else if (onCreate) create();
    } else if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false); setQ(""); }
  };
  const below = rect ? window.innerHeight - rect.bottom > 300 : true;
  return (
    <div className={`ss ${className}`}>
      <input ref={ref} className="input" autoFocus={autoFocus} placeholder={open && label ? label : placeholder}
        value={open ? q : label} onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onFocus={() => { setOpen(true); setQ(""); }} onBlur={() => setTimeout(() => { setOpen(false); setQ(""); }, 160)}
        onKeyDown={onKey} />
      {value && onClear && !open ? (
        <button type="button" className="ss-btn" tabIndex={-1} title="Temizle" onMouseDown={(e) => { e.preventDefault(); onClear(); }}><X size={14} /></button>
      ) : <span className="ss-btn" aria-hidden><ChevronDown size={14} /></span>}
      {open && rect && (
        <div className="ss-menu" style={{ left: rect.left, width: Math.max(rect.width, 320),
          ...(below ? { top: rect.bottom + 4 } : { bottom: window.innerHeight - rect.top + 4 }) }}
          onMouseDown={(e) => e.preventDefault()}>
          {items.map((it, i) => (
            <div key={it.id} className={`ss-item ${i === hi ? "hi" : ""} ${it.id === value ? "cur" : ""}`}
              onMouseEnter={() => setHi(i)} onClick={() => pick(it)}>
              <div>{it.label}</div>{it.sub && <div className="ss-sub">{it.sub}</div>}
            </div>
          ))}
          {!items.length && <div className="ss-empty">{loading ? "Aranıyor…" : q ? "Sonuç yok" : "Aramak için yazın"}</div>}
          {onCreate && (
            <div className={`ss-item ss-create ${hi === items.length ? "hi" : ""}`} onMouseEnter={() => setHi(items.length)} onClick={create}>
              <Plus size={15} /> {createLabel}{q.trim() ? `: "${q.trim()}"` : ""}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
