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
import { OrderEditor, Orders, Stock } from "./pages/Operations";
import { AccountDetail, Banks } from "./pages/Banks";
import Settings from "./pages/Settings";
import PdfDesigner from "./pages/PdfDesigner";
import Users from "./pages/Users";
import { ContactAccounts, InvoiceEditor, Invoices, Statement } from "./pages/Invoices";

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
        <Route path="faturalar/satis" element={<Invoices key="s" kind="sales" />} />
        <Route path="faturalar/alis" element={<Invoices key="p" kind="purchase" />} />
        <Route path="fatura/yeni" element={<InvoiceEditor />} />
        <Route path="fatura/:id" element={<InvoiceEditor />} />
        <Route path="cari-hesaplar" element={<ContactAccounts />} />
        <Route path="cari-hesaplar/:id" element={<Statement />} />
        <Route path="stok" element={<Stock />} />
        <Route path="finans" element={<Banks />} />
        <Route path="finans/hesap/:id" element={<AccountDetail />} />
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
