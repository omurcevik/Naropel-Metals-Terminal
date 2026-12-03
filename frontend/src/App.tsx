import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ConfirmHost, Loading, ToastProvider } from "./components/ui";
import { SessionProvider, useSession } from "./session";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Contacts from "./pages/Contacts";
import Products from "./pages/Products";
import Recipes from "./pages/Recipes";
import Quotes from "./pages/Quotes";
import QuoteEditor from "./pages/QuoteEditor";
import { CableCosts, Escalation, PriceLists, Sheets } from "./pages/Cable";
import { Finance, OrderEditor, Orders, Stock } from "./pages/Operations";
import Settings from "./pages/Settings";
import PdfDesigner from "./pages/PdfDesigner";
import Users from "./pages/Users";

function Gate() {
  const { me, ready } = useSession();
  if (!ready) return <div className="center-screen"><Loading /></div>;
  if (!me) return <Login />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="cariler" element={<Contacts />} />
        <Route path="ticaret/teklifler" element={<Quotes />} />
        <Route path="ticaret/urunler" element={<Products />} />
        <Route path="ticaret/receteler" element={<Recipes />} />
        <Route path="kablo/teklifler" element={<Quotes cable />} />
        <Route path="kablo/maliyet" element={<CableCosts />} />
        <Route path="kablo/eskalasyon" element={<Escalation />} />
        <Route path="kablo/fiyat-listeleri" element={<PriceLists />} />
        <Route path="kablo/hesap" element={<Sheets />} />
        <Route path="teklif/yeni" element={<QuoteEditor />} />
        <Route path="teklif/:id" element={<QuoteEditor />} />
        <Route path="satis" element={<Orders kind="sales" />} />
        <Route path="satinalma" element={<Orders kind="purchase" />} />
        <Route path="siparis/yeni" element={<OrderEditor />} />
        <Route path="siparis/:id" element={<OrderEditor />} />
        <Route path="stok" element={<Stock />} />
        <Route path="finans" element={<Finance />} />
        <Route path="ayarlar" element={<Settings />} />
        <Route path="pdf-tasarim" element={<PdfDesigner />} />
        <Route path="kullanicilar" element={<Users />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <SessionProvider>
          <Gate />
          <ConfirmHost />
        </SessionProvider>
      </ToastProvider>
    </BrowserRouter>
  );
}
