"""Kablo modulu: Excel kitabinin ice aktarilmasi, maliyet, eskalasyon ve fiyat listesi (sentetik kitapla)."""
import io

import openpyxl
from openpyxl.workbook.defined_name import DefinedName


def make_book() -> bytes:
    wb = openpyxl.Workbook()
    h = wb.active
    h.title = "Hammadde"
    h["B5"], h["C5"], h["D5"], h["E5"] = "LME CU", "=D5+E5", 10000, 0
    h["B7"], h["C7"], h["D7"], h["E7"] = "USD", "=D7*(1+E7)", 40, 0
    h["B8"], h["C8"], h["D8"], h["E8"] = "EURO", "=D8*(1+E8)", 50, 0
    h["F24"] = 0.013
    h["C101"] = 30
    h["AI6"], h["AI7"] = "PVC", 1000
    h["B32"], h["D32"], h["E32"] = "Payment Terms", "Maliyeti", "Açıklama"
    h["B33"], h["D33"], h["E33"] = "CASH", 0, "Peşin"
    h["B34"], h["D34"], h["E34"] = 30, 0.02, "Invoice + 30 days"
    wb.defined_names["Payment_Rules"] = DefinedName("Payment_Rules", attr_text="Hammadde!$B$32:$F$34")
    wb.defined_names["LME_CU"] = DefinedName("LME_CU", attr_text="Hammadde!$C$5")
    s = wb.create_sheet("S1_Maliyet")
    heads = {1: "İndeks", 3: "ÜRÜN", 5: "Kesit", 6: "Genel Toplam", 7: "İletken Ağırlık", 8: "^Teklif MaliyetiRR",
             9: "^Teklif MaliyetiRR2", 10: "^Teklif MaliyetiAA", 11: "Mavi Yaka İşçilik Oranı", 12: "Enerji Oranı"}
    for c, v in heads.items():
        s.cell(1, c, v)
    for i, (code, sec, cu, total) in enumerate([("NYY1,5", 1.5, 15, 60), ("NYY2,5", 2.5, 25, 80)]):
        r = 6 + i
        s.cell(r, 1, code)
        s.cell(r, 3, "NYY")
        s.cell(r, 5, sec)
        s.cell(r, 6, total)
        s.cell(r, 7, cu)
        # metre basina USD: bakir (LME+500)*kg/km/1e6 + PVC*(toplam-bakir)/1e6
        s.cell(r, 8, f"=(LME_CU+500)*G{r}/1000000+Hammadde!$AI$7*(F{r}-G{r})/1000000")
        s.cell(r, 9, f"=H{r}*0.95")
        s.cell(r, 10, f"=H{r}*1.05")
        s.cell(r, 11, 0.05)
        s.cell(r, 12, 0.01)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_cable_flow(client):
    r = client.post("/api/cable/import", files={"file": ("test.xlsx", make_book())}, data={"name": "Test Kitap"})
    assert r.status_code == 200, r.text
    assert r.json()["loaded"]
    pr = client.get("/api/cable/params").json()
    vals = {p["key"]: p["value"] for p in pr["params"]}
    assert vals["lme_cu"] == 10000 and vals["plastik_ai"] == 1000
    assert [x["key"] for x in pr["payment_rules"]] == ["CASH", "30"]

    items = client.get("/api/cable/products").json()["items"]
    assert len(items) == 2
    p = items[0]
    base = 10500 * 15 / 1e6 + 1000 * 45 / 1e6
    assert abs(p["costs"]["RR"] - base) < 1e-12
    # teklif maliyeti: base * (1+vade) * (1 + iscilik + enerji + stok fin + ek)
    lc = client.post("/api/cable/line-cost", json={"key": "S1:NYY1,5", "payment_rule": "30", "currency": "EUR"}).json()
    stock = (1 + 0.06) * 30 * 0.013 / 30
    expected_usd = base * 1.02 * (1 + 0.06 + stock + 0.02)
    assert abs(lc["unit_cost_usd"] - expected_usd) < 1e-12
    assert abs(lc["unit_cost"] - expected_usd * 40 / 50) < 1e-12

    cid = client.post("/api/resources/contacts", json={"company": "Kablo Alıcı", "type": "customer"}).json()["id"]
    q = client.post("/api/quotes", json={
        "module": "cable", "customer_id": cid, "currency": "EUR",
        "lines": [{"cable_key": "S1:NYY1,5", "description": "NYY 1,5", "quantity": 1000, "unit": "M",
                   "unit_cost": lc["unit_cost"], "margin_type": "onSales", "margin_value": 20,
                   "extra": {"scenario": "RR", "payment_rule": "30", "weight_kg_km": lc["weight_kg_km"]}}]}).json()
    assert q["number"].startswith("NRK-")
    assert abs(q["subtotal"] - round(1000 * lc["unit_cost"] / 0.8, 2)) < 0.011

    pv = client.post("/api/cable/escalation/preview", json={"overrides": {"lme_cu": 11000}}).json()
    assert pv["count"] == 2 and pv["avg_change_pct"] > 0
    assert client.get("/api/cable/params").json()["params"][0]["value"] == 10000  # onizleme kalici degil

    pub = client.post("/api/cable/escalation/publish",
                      json={"overrides": {"lme_cu": 11000}, "name": "Ocak", "reprice_quotes": True}).json()
    assert pub["price_list"]["version"] == 1
    assert pub["repriced_quotes"][0]["new_total"] > q["subtotal"]
    assert client.get("/api/cable/params").json()["params"][0]["value"] == 11000
    items = client.get(f"/api/cable/price-lists/{pub['price_list']['id']}/items").json()
    assert len(items) == 2
    x = client.get(f"/api/cable/price-lists/{pub['price_list']['id']}/export", params={"currency": "EUR"})
    assert x.status_code == 200 and x.content[:2] == b"PK"

    # hucre duzenleme (Turkce sayi bicimi) ve degisiklik gecmisi
    r = client.put("/api/cable/sheets/Hammadde/cells", json={"cells": [{"ref": "AI7", "value": "1.100,5"}], "reason": "PVC"})
    assert r.status_code == 200, r.text
    win = client.get("/api/cable/sheets/Hammadde", params={"r1": 7, "r2": 7, "c1": 35, "c2": 35}).json()
    assert win["cells"][0][2] == 1100.5
    assert client.get("/api/cable/changes").json()[0]["new"] == "1100.5"
