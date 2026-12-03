const cache: Record<string, Intl.NumberFormat> = {};
function nf(min: number, max: number) {
  const k = `${min}-${max}`;
  return (cache[k] ||= new Intl.NumberFormat("tr-TR", { minimumFractionDigits: min, maximumFractionDigits: max }));
}

export const num = (v: unknown, dec = 2, minDec = dec) =>
  v === null || v === undefined || v === "" || Number.isNaN(Number(v)) ? "–" : nf(minDec, dec).format(Number(v));
export const money = (v: unknown, cur = "", dec = 2) => (v === null || v === undefined ? "–" : `${num(v, dec)}${cur ? " " + cur : ""}`);
export const pct = (v: unknown, dec = 2) => (v === null || v === undefined ? "–" : `%${num(v, dec)}`);
export const date = (iso?: string | null) => {
  if (!iso) return "–";
  const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso);
  return d.toLocaleDateString("tr-TR");
};
export const dateTime = (iso?: string | null) => (iso ? new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleString("tr-TR") : "–");

/** "1.234,56" veya "1234.56" -> sayi */
export function parseNum(s: string | number | null | undefined): number | null {
  if (s === null || s === undefined || s === "") return null;
  if (typeof s === "number") return s;
  let t = s.trim().replace(/\s/g, "");
  if (/^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(t)) t = t.replace(/\./g, "").replace(",", ".");
  else t = t.replace(",", ".");
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}

export const today = () => new Date().toISOString().slice(0, 10);
