import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, FileText, PiggyBank, Trophy, Truck, Wallet } from "lucide-react";
import { api } from "../api";
import { date, money, num } from "../format";
import { Badge, Card, Empty, Loading, PageHead, Seg, Select, useLoad } from "../components/ui";
import { useSession } from "../session";
import { MODULE_LABEL, STATUS_COLOR } from "./quoteMeta";

const MONTH_NAMES = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const MONTHS = Array.from({ length: 24 }, (_, i) => {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() - i);
  return { value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`, label: `${MONTH_NAMES[d.getMonth()]} ${d.getFullYear()}` };
});

export default function Dashboard() {
  const { me } = useSession();
  const nav = useNavigate();
  const [cur, setCur] = useState("EUR");
  const [month, setMonth] = useState("");
  const d = useLoad<any>(() => api.get("/dashboard", { currency: cur, month }), [cur, month]);
  const s = d.data?.stats;
  const hour = new Date().getHours();
  return (
    <>
      <PageHead title={`${hour < 12 ? "Günaydın" : hour < 18 ? "İyi günler" : "İyi akşamlar"}, ${me?.full_name || me?.username}`}
        sub="İşlerin genel görünümü"
        actions={<>
          <Select value={month} onChange={setMonth} placeholder="Tüm zamanlar" options={MONTHS} />
          <Seg value={cur} onChange={setCur} items={[["EUR", "EUR"], ["USD", "USD"], ["TRY", "TL"]]} />
        </>} />
      {d.loading && !d.data ? <Loading /> : d.error ? <Card><Empty text={d.error} /></Card> : s && (
        <div className="stack">
          <div className="grid g4">
            <Stat icon={<FileText size={18} />} label="Toplam teklif" value={money(s.total, cur, 0)} sub={`${s.count} teklif · ${s.pending_count} bekleyen`} />
            <Stat icon={<Trophy size={18} />} label="Kazanılan" value={money(s.won, cur, 0)} sub={`${s.won_count} teklif · ${s.lost_count} olumsuz`} />
            <Stat icon={<PiggyBank size={18} />} label="Ticaret kârı (kazanılan)" value={money(s.trade_profit, cur, 0)} sub={`${s.trade_won_count} ticaret teklifi`} />
            {d.data.receivable !== undefined
              ? <Stat icon={<Wallet size={18} />} label="Alacak / Borç" value={money(d.data.receivable, cur, 0)} sub={`Borç: ${money(d.data.payable, cur, 0)}`} />
              : <Stat icon={<Truck size={18} />} label="Açık siparişler" value={num(d.data.open_orders ?? 0, 0)} sub="Sevk bekleyen" />}
          </div>
          <div className="grid g3" style={{ gridTemplateColumns: "2fr 1fr" }}>
            <Card title="Son teklifler" pad={false} actions={<Link to="/ticaret/teklifler" className="btn sm">Tümü</Link>}>
              {!d.data.recent.length ? <Empty text="Henüz teklif yok" /> : (
                <table className="tbl">
                  <thead><tr><th>No</th><th>Tür</th><th>Müşteri</th><th>Durum</th><th className="num">Tutar</th></tr></thead>
                  <tbody>
                    {d.data.recent.map((q: any) => (
                      <tr key={q.id} className="click" onClick={() => nav(`/teklif/${q.id}`)}>
                        <td style={{ fontWeight: 600 }}>{q.number}</td>
                        <td><Badge color="blue">{MODULE_LABEL[q.module]}</Badge></td>
                        <td>{q.customer || "–"}</td>
                        <td><Badge color={STATUS_COLOR[q.status]}>{({ draft: "Taslak", sent: "Gönderildi", won: "Kazanıldı", lost: "Olumsuz" } as any)[q.status]}</Badge></td>
                        <td className="num">{money(q.total, q.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
            <div className="stack">
              <Card title="Piyasa">
                <dl className="kv">
                  <dt>LME Bakır</dt><dd><b>{num(d.data.lme?.perTon, 2)}</b> {d.data.lme?.currency || "USD"}/ton</dd>
                  <dt>USD / TL</dt><dd>{num(d.data.rates?.usdTry, 4)}</dd>
                  <dt>EUR / TL</dt><dd>{num(d.data.rates?.eurTry, 4)}</dd>
                  <dt>EUR / USD</dt><dd>{num(d.data.rates?.eurUsd, 4)}</dd>
                  <dt>Güncelleme</dt><dd className="muted small">{date(d.data.lme?.updatedAt)}</dd>
                </dl>
              </Card>
              {d.data.accounts && (
                <Card title="Kasa ve bankalar" pad={false}>
                  <table className="tbl"><tbody>
                    {d.data.accounts.map((a: any) => <tr key={a.id}><td>{a.name}</td><td className="num">{money(a.balance, a.currency)}</td></tr>)}
                  </tbody></table>
                </Card>
              )}
              {d.data.low_stock?.length > 0 && (
                <Card title={<span className="row"><AlertTriangle size={18} color="#b7791f" /> Kritik stok</span>} pad={false}>
                  <table className="tbl"><tbody>
                    {d.data.low_stock.map((x: any) => <tr key={x.product_id}><td>{x.name}</td><td className="num">{num(x.total, 2)} / {num(x.min_stock, 0)} {x.unit}</td></tr>)}
                  </tbody></table>
                </Card>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function Stat({ icon, label, value, sub }: { icon: React.ReactNode; label: string; value: string; sub?: string }) {
  return (
    <div className="card stat">
      <div className="stat-label"><span className="stat-icon">{icon}</span>{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}
