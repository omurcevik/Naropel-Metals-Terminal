# Naropel ERP — Tasarım Kararları

Bu belge, Naropel ERP'nin kapsamını ve alınan kararları özetler. Her geliştirme adımında güncellenir.

## Kapsam ve kararlar

| Konu | Karar |
|---|---|
| Platform | Web uygulaması: Python FastAPI + SQLAlchemy (SQLite → PostgreSQL'e geçilebilir), React + TypeScript |
| Firma yapısı | Tek firma, ayrı modüller: **Kablo** (üretim maliyeti + teklif) ve **Ticaret** (Bakır / Granül / Al-Sat) |
| Kullanıcılar | Kullanıcı adı + şifre, rol bazlı yetki (modül başına yok / okuma / yazma). Türkçe karakterli kullanıcı adları normalize edilir (ömür = omur) |
| Esneklik | Listeler (teslim şekilleri, ödeme şartları, …), form alanları ve PDF şablonları veritabanında ayar olarak tutulur; ekrandan değiştirilir |
| PDF | Sürükle-bırak PDF tasarımcısı: logo/görsel/metin/tablo, `{alan}` yer tutucuları, çoklu şablon |
| Uygulama içi asistan | İkinci aşama. Ayarlar veri olarak tutulduğu için asistan aynı ayarları değiştirecek |
| Veri taşıma | NAROPEL SATIS (Firebase) verileri salt-okunur aktarılır (`tools/firebase_export.py`) |
| Eskalasyon | LME Cu/Al, plastik hammadde ve vade/ödeme iskontosu; **toplu fiyat güncelleme** olarak (fiyat listesi, bülten, açık teklifler) |
| İlk teslimat | Tüm modüllerin iskeleti, sonra derinleştirme |

## Modüller

1. **Genel:** Ana ekran, cariler, kurlar/LME, tanımlar, kullanıcılar, loglar
2. **Kablo:** Hesap sayfaları (parametreler, tablolar), maliyet şablonları, ürün dizaynları, maliyet hesaplama, fiyat listesi/bülten, kablo teklifi, eskalasyon
3. **Ticaret:** Bakır (LME + prim), Granül (hammadde + reçete), Al-Sat teklifleri ve proforma
4. **Satış sonrası:** Teklif → sipariş → sevk (stoktan düşüm) → fatura → tahsilat
5. **Stok, Satın Alma, Finans:** Depolar, hareketler; satın alma siparişi → mal kabul; kasa/banka, cari bakiye

## Kablo maliyet motoru (Excel'den çıkarılan mantık)

Kaynak: `YD-Mamul_Teklif_Formu` (.xlsm, 21 sayfa, ~330 bin formül). Hesap zinciri:

1. **Dizayn:** ürün kodu → damar sayısı × kesit, iletken sınıfı, izole/dolgu/zırh/kılıf malzemeleri
2. **Geometri:** `İletken_Veri` (kalite+kesit+sınıf) → tel sayısı, tel çapı, iletken çapı, izole kalınlığı;
   izole çapı = iletken çapı + 2×izole; büküm çapı = `BÜKÜM` katsayısı × izole çapı;
   dolgu (`Dolgu Şartnamesi`), zırh, dış kılıf kalınlığı (ör. `max(1,8; 0,035×D+1)×0,8`)
3. **Ağırlık (kg/km):** her katman için halka alanı × özgül ağırlık (× 1,01 pay)
4. **Hammadde maliyeti:** iletken = (LME + kesit primi + tedarikçi primi) × kg × (1+fire);
   plastikler = granül fiyatı (plastikhane reçetesinden) × kg × (1+fire)
5. **Senaryolar:** RR, AR (RR2), AA (açık) bakır alım senaryoları
6. **Ek giderler:** vade, üretim finansmanı, mavi/beyaz yaka işçilik (dk/m), enerji (kWh/m), GYG
7. **Satış:** ürün grubu marjı (`Marj`), ödeme koşulu iskontoları, liste fiyatları (L7000, L13200, …)

Ölçüm: S1 2.730 ürün / 277 şablon, Y2 409 / 58, E2 447 / 25. Kullanılan Excel fonksiyonları:
VLOOKUP, IF, CONCATENATE, IFERROR, MATCH, SUM, PI, ROUNDUP, IFNA, RIGHT, COLUMN, ROUND, SUMIFS,
OR, ROUNDDOWN, LEFT, INDEX, MAX, SUMPRODUCT, MID, SQRT, ABS, HLOOKUP, LEN.

### Motor tasarımı

- ERP içinde **Excel uyumlu hesap motoru** (`backend/app/calc/`): formül ayrıştırıcı + değerlendirici,
  yukarıdaki fonksiyonlar, aralık/sayfa referansları, tanımlı adlar, hızlı VLOOKUP/MATCH (indeksli).
- Parametre ve tablo sayfaları ERP'de **hesap sayfası** olarak durur (hücre + formül, düzenlenebilir).
- Ürün maliyet satırları **şablon formüllerle** hesaplanır; şablonlar ekrandan düzenlenebilir.
- Doğrulama: Excel'in kaydettiği değerlerle hücre hücre karşılaştırma raporu.

## Durum (ilk teslimat)

| Modül | Durum |
|---|---|
| Giriş, roller, kullanıcılar, işlem kayıtları | Hazır |
| Ayarlar: listeler, form alanları, numaralandırma, banka, kur/LME, teklif varsayılanları | Hazır |
| Cariler, ürünler / hammaddeler, reçeteler | Hazır |
| Ticaret teklifleri (Bakır / Granül / Al-Sat), PDF, kopyala, siparişe çevir | Hazır |
| Kablo: hesap kitabı içe aktarma, hücre düzenleme + değişiklik geçmişi, ürün maliyetleri | Hazır, Excel ile birebir doğrulandı |
| Kablo teklifi (ürün seçici, senaryo, vade, ambalaj/nakliye %) | Hazır |
| Eskalasyon: etki analizi, fiyat listesi yayınlama, açık tekliflerin yeniden fiyatlanması, Excel bülten | Hazır |
| Satış / satın alma siparişi → sevk / mal kabul → fatura → tahsilat / ödeme | Hazır (temel akış) |
| Stok seviyeleri ve hareketleri | Hazır (temel akış) |
| Faturalar (satış/alış): satır bazlı KDV ve iskonto, vade, stok etkisi, girişte ödeme, iptal | Hazır |
| Cari hesaplar: bakiye, vadesi geçmiş, dönem ekstresi (devirli), açılış bakiyesi, cari fiş | Hazır |
| Kasa ve bankalar: banka/şube/hesap no/IBAN, hesap ekstresi, banka dökümünden toplu giriş, fatura eşleme, virman (dövizli) | Hazır |
| PDF tasarımcısı (sürükle-bırak, yer tutucular, çoklu şablon) | Hazır |
| Uygulama içi asistan | İkinci aşama |

### Kablo teklif maliyeti formülü

```
teklif maliyeti = senaryo maliyeti (RR / AR / AA)
                × (1 + ambalaj %) × (1 + nakliye %)
                × (1 + ödeme koşulu katsayısı)          ← Payment_Rules
                × (1 + işçilik + enerji + stok finansmanı + 0,02)
stok finansmanı = (1 + işçilik + enerji) × STOK_FİNANS_GÜN × USD alış aylık oranı / 30
liste fiyatı    = teklif maliyeti / (1 − marj)
```

## Gizlilik

`data/` klasörü (Firebase verisi, Excel dosyaları, müşteri fihristi) depoya girmez.
