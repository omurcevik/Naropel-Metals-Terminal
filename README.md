# Naropel ERP

Naropel için web tabanlı ERP. Tek firma, iki iş kolu:

- **Kablo:** Excel hesap kitabından (`YD_Mamul_Teklif_Formu`) ürün maliyetleri, kablo teklifleri, eskalasyon (LME Cu/Al, plastik hammadde, kur, vade) ve fiyat listesi / bülten.
- **Ticaret:** Bakır, Granül (reçeteli) ve Al-Sat teklifleri ile proformalar.

Ortak modüller: cariler, satış ve satın alma siparişleri, stok, finans (kasa/banka, cari bakiye), kullanıcılar/roller, işlem kayıtları, ayarlar ve sürükle-bırak PDF tasarımcısı.

Kapsam ve kararlar için: [`docs/TASARIM.md`](docs/TASARIM.md)

## Yapı

| Klasör | İçerik |
|---|---|
| `backend/` | Python FastAPI + SQLAlchemy (SQLite). `app/calc/` Excel uyumlu hesap motoru, `app/cable.py` kablo maliyeti, `app/pdf.py` PDF oluşturucu |
| `frontend/` | React + TypeScript (Vite). Arayüz bileşenleri `src/components`, ekranlar `src/pages` |
| `tools/` | Veri aktarım araçları (`erp_import.py`, `firebase_export.py`, `validate_excel.py`) |
| `data/` | **Yerel veri** (veritabanı, Excel dosyaları, Firebase dökümü). Müşteri bilgisi içerdiği için depoya girmez |

## Kurulum

Gereken: Python 3.11+, Node.js 20+.

```bash
# Backend
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
```

## Ortam değişkenleri

| Değişken | Açıklama |
|---|---|
| `NAROPEL_DB` | Veritabanı adresi. Varsayılan `sqlite:///data/naropel.db` |
| `NAROPEL_SECRET` | Oturum (JWT) imza anahtarı. **Canlıda mutlaka sabit ve gizli bir değer verin**; verilmezse her açılışta oturumlar düşer |
| `NAROPEL_ADMIN_PASSWORD` | İlk kurulumda oluşturulan `admin` kullanıcısının şifresi. Verilmezse rastgele bir şifre üretilip konsola yazılır |
| `NAROPEL_TOKEN_DAYS` | Oturumun açık kalacağı gün sayısı (varsayılan 30) |
| `NAROPEL_FRONTEND` | Derlenmiş arayüz klasörü (varsayılan `frontend/dist`) |

Şifreleri ve anahtarları dosyaya yazmayın; ortam değişkeni olarak verin.

## Çalıştırma

**Geliştirme** (iki terminal; arayüz değişiklikleri anında yansır):

```bash
cd backend && NAROPEL_SECRET=gelistirme NAROPEL_ADMIN_PASSWORD='...' .venv/bin/uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev          # http://localhost:5173
```

**Canlı / tek sunucu:** arayüzü derleyin; backend `frontend/dist` klasörünü kendisi sunar.

```bash
cd frontend && npm run build
cd ../backend && NAROPEL_SECRET='...' .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
# http://sunucu:8000
```

## Veri aktarımı

```bash
# 1) NAROPEL SATIS (Firebase) verilerini salt-okunur JSON'a al
FB_USER=... FB_PASS=... python tools/firebase_export.py data/firebase_export.json

# 2) ERP veritabanına aktar (tekrar çalıştırılabilir: var olan kayıtlar güncellenir)
python tools/erp_import.py firebase data/firebase_export.json

# 3) Kablo hesap kitabını yükle (ekrandan da yapılabilir: Kablo > Hesap Sayfaları > Excel'den içe aktar)
python tools/erp_import.py kablo data/excel/YD_Mamul_Teklif_Formu_v13.xlsm "YD Mamul v13"
```

Aktarılan kullanıcılar **pasif ve şifresiz** gelir; Kullanıcılar ekranından şifre verip aktifleştirin.
Eski uygulamaya hiçbir şey yazılmaz.

## Testler

```bash
cd backend && .venv/bin/python -m pytest -q      # API ve kablo motoru testleri
cd frontend && npm run typecheck                 # TypeScript kontrolü
python tools/validate_excel.py data/excel/...    # hesap motorunu Excel değerleriyle karşılaştırır
```

## Esneklik: ekrandan değiştirilebilenler

- **Ayarlar > Listeler:** teslim şekilleri (EXW, FCA, …), ödeme şartları, birimler, ambalaj, menşe vb. Formlarda listede olmayan bir değer yazınca "Listeye ekle" ile kalıcı hale gelir.
- **Ayarlar > Form alanları:** cari ve ürün formlarına yeni alan ekleme, sıralama, gizleme.
- **Ayarlar > Numaralandırma:** teklif / sipariş numara önekleri ve sayaçları.
- **PDF Tasarımı:** logo, görsel, metin, çizgi, kutu ve kalem tablosunu sürükleyip bırakın; `{customer.company}` gibi alanlar belge verisiyle dolar. Birden çok şablon, belge türü başına varsayılan, fabrika ayarına dönüş.
- **Kablo > Hesap Sayfaları:** Excel kitabındaki hücreler ekrandan düzenlenir; tüm değişiklikler kim/ne zaman/eski-yeni değer ile kaydedilir.
- **Kullanıcılar > Roller:** modül başına yok / görüntüle / düzenle yetkisi.
