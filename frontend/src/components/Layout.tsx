import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  BarChart3, BookOpen, Landmark, Boxes, Receipt, ReceiptText, Cable, Calculator, ClipboardList, Coins, FileText, FlaskConical, Gauge, LayoutDashboard, LogOut,
  Package, Palette, Settings, ShoppingCart, Sheet, TrendingUp, Truck, Users,
} from "lucide-react";
import type { ReactNode } from "react";
import { useSession } from "../session";
import { num } from "../format";

type Item = { to: string; label: string; icon: ReactNode; module: string }; // module: "a|b" -> herhangi birine yetki yeter
const GROUPS: { title: string; items: Item[] }[] = [
  { title: "Genel", items: [
    { to: "/", label: "Ana Ekran", icon: <LayoutDashboard />, module: "dashboard" },
    { to: "/cariler", label: "Cariler", icon: <Users />, module: "contacts" },
  ] },
  { title: "Ticaret", items: [
    { to: "/ticaret/teklifler", label: "Teklifler", icon: <FileText />, module: "trade" },
    { to: "/ticaret/urunler", label: "Ürünler ve Hammaddeler", icon: <Package />, module: "trade" },
    { to: "/ticaret/receteler", label: "Reçeteler (Granül)", icon: <FlaskConical />, module: "trade" },
  ] },
  { title: "Kablo", items: [
    { to: "/kablo/teklifler", label: "Kablo Teklifleri", icon: <Cable />, module: "cable" },
    { to: "/kablo/maliyet", label: "Ürün Maliyetleri", icon: <Calculator />, module: "cable" },
    { to: "/kablo/eskalasyon", label: "Eskalasyon", icon: <TrendingUp />, module: "cable" },
    { to: "/kablo/fiyat-listeleri", label: "Fiyat Listeleri", icon: <ClipboardList />, module: "cable" },
    { to: "/kablo/hesap", label: "Hesap Sayfaları", icon: <Sheet />, module: "cable" },
  ] },
  { title: "Muhasebe", items: [
    { to: "/faturalar/satis", label: "Satış Faturaları", icon: <Receipt />, module: "finance|sales" },
    { to: "/faturalar/alis", label: "Alış Faturaları", icon: <ReceiptText />, module: "finance|purchasing" },
    { to: "/cari-hesaplar", label: "Cari Hesaplar", icon: <BookOpen />, module: "finance" },
    { to: "/finans", label: "Kasa ve Bankalar", icon: <Landmark />, module: "finance" },
  ] },
  { title: "Operasyon", items: [
    { to: "/satis", label: "Satış Siparişleri", icon: <Truck />, module: "sales" },
    { to: "/satinalma", label: "Satın Alma", icon: <ShoppingCart />, module: "purchasing" },
    { to: "/stok", label: "Stok", icon: <Boxes />, module: "stock" },
  ] },
  { title: "Yönetim", items: [
    { to: "/ayarlar", label: "Ayarlar ve Tanımlar", icon: <Settings />, module: "settings" },
    { to: "/pdf-tasarim", label: "PDF Tasarımı", icon: <Palette />, module: "settings" },
    { to: "/kullanicilar", label: "Kullanıcılar ve Loglar", icon: <Gauge />, module: "users" },
  ] },
];

export default function Layout() {
  const { me, can, logout, settings } = useSession();
  const nav = useNavigate();
  const lme = settings.lme || {};
  const rates = settings.rates || {};
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-logo">N</div>
          <div>
            <div className="brand-name">Naropel ERP</div>
            <div className="brand-sub">{settings.company?.name || "Kablo · Ticaret"}</div>
          </div>
        </div>
        <nav className="nav">
          {GROUPS.map((g) => {
            const items = g.items.filter((i) => i.module.split("|").some((m) => can(m)));
            if (!items.length) return null;
            return (
              <div key={g.title} style={{ display: "contents" }}>
                <div className="nav-group">{g.title}</div>
                {items.map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.to === "/"}>{i.icon}{i.label}</NavLink>
                ))}
              </div>
            );
          })}
        </nav>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="ticker">
            <span><BarChart3 size={14} style={{ verticalAlign: -2 }} /> LME Cu <b>{num(lme.perTon, 2)} {lme.currency || "USD"}</b></span>
            <span><Coins size={14} style={{ verticalAlign: -2 }} /> USD/TL <b>{num(rates.manualUsdTry || rates.usdTry, 4)}</b></span>
            <span>EUR/TL <b>{num(rates.manualEurTry || rates.eurTry, 4)}</b></span>
          </div>
          <div className="spacer" />
          <div className="row">
            <div style={{ textAlign: "right" }}>
              <div style={{ fontWeight: 600 }}>{me?.full_name || me?.username}</div>
              <div className="muted small">{me?.role}</div>
            </div>
            <button className="btn ghost icon" title="Çıkış" onClick={() => { logout(); nav("/"); }}><LogOut /></button>
          </div>
        </header>
        <main className="content"><Outlet /></main>
      </div>
    </div>
  );
}
