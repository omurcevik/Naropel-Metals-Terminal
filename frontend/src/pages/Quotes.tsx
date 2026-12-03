import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import { api } from "../api";
import { date, money, num } from "../format";
import { Badge, Card, Empty, Loading, PageHead, SearchBox, Seg, useDebounced, useLoad } from "../components/ui";
import { useSession } from "../session";
import { MODULE_LABEL, STATUS_COLOR, STATUS_LABEL } from "./quoteMeta";

export default function Quotes({ cable = false }: { cable?: boolean }) {
  const nav = useNavigate();
  const { can } = useSession();
  const [module, setModule] = useState(cable ? "cable" : "");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const list = useLoad<any[]>(async () => {
    const items: any[] = await api.get("/quotes", { module: cable ? "cable" : module, status, q: dq });
    return cable || module ? items : items.filter((x) => x.module !== "cable");
  }, [module, status, dq, cable]);
  const writable = can(cable ? "cable" : "trade", true);
  return (
    <>
      <PageHead title={cable ? "Kablo Teklifleri" : "Ticaret Teklifleri"}
        sub={cable ? "Maliyetler kablo hesap kitabından, seçilen senaryo ve vadeye göre gelir." : "Bakır, granül ve al-sat teklifleri ve proformalar."}
        actions={writable && (cable
          ? <button className="btn primary" onClick={() => nav("/teklif/yeni?modul=cable")}><Plus /> Yeni kablo teklifi</button>
          : <>
            <button className="btn primary" onClick={() => nav("/teklif/yeni?modul=copper")}><Plus /> Bakır</button>
            <button className="btn primary" onClick={() => nav("/teklif/yeni?modul=granule")}><Plus /> Granül</button>
            <button className="btn primary" onClick={() => nav("/teklif/yeni?modul=trade")}><Plus /> Al-Sat</button>
          </>)} />
      <Card pad={false} actions={<>
        {!cable && <Seg value={module} onChange={setModule} items={[["", "Tümü"], ["copper", "Bakır"], ["granule", "Granül"], ["trade", "Al-Sat"]]} />}
        <Seg value={status} onChange={setStatus} items={[["", "Tüm durumlar"], ["draft,sent", "Açık"], ["won", "Kazanılan"], ["lost", "Olumsuz"]]} />
        <SearchBox value={q} onChange={setQ} placeholder="No veya müşteri ara…" />
      </>}>
        {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty text="Teklif bulunamadı" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>No</th><th>Tarih</th>{!cable && <th>Tür</th>}<th>Müşteri</th><th>Durum</th><th className="num">Ağırlık</th><th className="num">Kâr</th><th className="num">Tutar</th></tr></thead>
              <tbody>
                {list.data.map((x) => (
                  <tr key={x.id} className="click" onClick={() => nav(`/teklif/${x.id}`)}>
                    <td style={{ fontWeight: 650 }}>{x.number}</td>
                    <td>{date(x.date)}</td>
                    {!cable && <td><Badge color="blue">{MODULE_LABEL[x.module]}</Badge></td>}
                    <td>{x.customer?.company || "–"}</td>
                    <td><Badge color={STATUS_COLOR[x.status]}>{STATUS_LABEL[x.status]}</Badge></td>
                    <td className="num">{num(x.weight_kg, 0)} kg</td>
                    <td className="num">{money(x.profit, x.currency)}</td>
                    <td className="num" style={{ fontWeight: 600 }}>{money(x.grand_total, x.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
