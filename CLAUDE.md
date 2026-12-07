# Naropel ERP — çalışma kuralları

Kullanıcı Türkçe konuşur; yanıtlar Türkçe. Geliştirme dalı: `claude/yeni-yazilim-projesi-e3tb8g`.

## Kredi tasarrufu (kullanıcının açık isteği)

- **Onaylanmış modülleri yeniden inceleme.** Yeni bir ekleme yalnızca ilgili dosyaları okur; aşağıdaki "onaylı" listesindeki
  yapıları baştan taramaz, yeniden test etmez, ekran görüntüsünü yeniden almaz.
- Dosyanın tamamını okuma; `grep` ile ilgili bölümü bul, sadece o aralığı oku. Proje haritası aşağıda.
- Tarayıcı/ekran görüntüsü yalnızca yeni ya da değişen ekran için ve gerektiğinde alınır.
- Testler: `cd backend && .venv/bin/python -m pytest -q` (birkaç saniye, ucuz) + `cd frontend && npm run build`.
  Bunlar onaylı yapıların bozulmadığını zaten gösterir; ayrıca elle yeniden doğrulama yapma.
- Onaylı bir yapıyı değiştirmek gerekirse önce kullanıcıya sor.

## Onaylı modüller (dokunma, yeniden inceleme)

| Modül | Dosyalar |
|---|---|
| Excel uyumlu hesap motoru (Excel ile birebir doğrulandı) | `backend/app/calc/` |
| Kablo maliyet, eskalasyon, fiyat listesi | `backend/app/cable.py`, `backend/app/routers/cable.py`, `frontend/src/pages/Cable.tsx` |
| Giriş, roller, ayarlar, listeler, form alanları | `backend/app/security.py`, `routers/core.py`, `resources.py`, `pages/Settings.tsx`, `pages/Users.tsx` |
| Teklifler (Bakır/Granül/Al-Sat/Kablo), reçeteler | `routers/quotes.py`, `pages/Quotes.tsx`, `pages/QuoteEditor.tsx`, `pages/Recipes.tsx` |
| PDF motoru ve tasarımcı | `backend/app/pdf.py`, `routers/pdfs.py`, `pages/PdfDesigner.tsx` |
| Firebase aktarımı | `backend/app/importer.py`, `tools/` |
| Faturalar, cari hesaplar | `routers/invoices.py`, `pages/Invoices.tsx` |
| Kasa ve bankalar | `routers/banks.py`, `pages/Banks.tsx` |
| Sipariş, stok | `routers/operations.py`, `pages/Operations.tsx` |
| Arayüz bileşenleri ve tasarım | `frontend/src/components/`, `frontend/src/styles.css` |

## Proje haritası

- Backend: FastAPI + SQLAlchemy (SQLite). Modeller `backend/app/models.py`; yeni kolonlar `seed.migrate()` ile var olan
  veritabanına otomatik eklenir. Router'lar `backend/app/main.py` içinde kayıtlı.
- Frontend: React + TS + Vite, UI kütüphanesi yok. Rotalar `frontend/src/App.tsx`, menü `components/Layout.tsx`,
  ortak bileşenler `components/ui.tsx` (Card, Field, NumInput, Select, Modal…), aranabilir seçim `components/SearchSelect.tsx`,
  şemaya dayalı listeler/formlar `components/Resource.tsx`.
- Muhasebe kuralı: cari bakiye = borç − alacak; satış faturası ve ödeme borç, alış faturası ve tahsilat alacak yazar.

## Gizlilik

`data/` (müşteri verisi, Excel, veritabanı) asla commit edilmez. Gerçek IBAN, müşteri adı, şifre koda/teste yazılmaz.
