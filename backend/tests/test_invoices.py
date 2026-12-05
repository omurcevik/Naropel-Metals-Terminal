"""Fatura girisi ve cari muhasebe."""


def _new_contact(client, name, type_="customer", currency="EUR"):
    r = client.post("/api/resources/contacts", json={"company": name, "type": type_, "default_currency": currency})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _accounts(client):
    return {a["name"]: a for a in client.get("/api/resources/accounts").json()["items"]}


def test_sales_invoice_ledger_stock_and_payment(client):
    cid = _new_contact(client, "Fatura Müşteri AŞ")
    card = client.post("/api/resources/stock_products", json={"name": "Granül PVC 70", "code": "GR-70", "unit": "KG"}).json()
    # yeni stok karti fatura satiri aramasinda gorunur
    found = client.get("/api/products/search", params={"q": "GR-70"}).json()
    assert found and found[0]["id"] == card["id"]
    # stoga giris (alis faturasi, TON cinsinden -> KG'ye cevrilir)
    sup = _new_contact(client, "Tedarikçi Ltd", "supplier")
    r = client.post("/api/invoices", json={
        "kind": "purchase", "number": "A-2024-001", "date": "2024-01-10", "contact_id": sup, "currency": "EUR",
        "stock_effect": True,
        "lines": [{"product_id": card["id"], "quantity": "2", "unit": "TON", "unit_price": "1.000,50", "vat_rate": 20}]})
    assert r.status_code == 200, r.text
    pinv = r.json()
    assert pinv["subtotal"] == 2001.0 and pinv["vat_total"] == 400.2 and pinv["grand_total"] == 2401.2
    # ayni tedarikciden ayni numara ikinci kez girilemez
    r = client.post("/api/invoices", json={"kind": "purchase", "number": "A-2024-001", "contact_id": sup,
                                           "lines": [{"description": "x", "quantity": 1, "unit_price": 1}]})
    assert r.status_code == 409
    # alis faturasinda numara zorunlu
    r = client.post("/api/invoices", json={"kind": "purchase", "contact_id": sup,
                                           "lines": [{"description": "x", "quantity": 1, "unit_price": 1}]})
    assert r.status_code == 422

    # satis faturasi: numara bos -> otomatik, iskonto + KDV, stoktan dusum
    r = client.post("/api/invoices", json={
        "kind": "sales", "date": "2024-02-01", "due_date": "2024-03-02", "contact_id": cid, "currency": "EUR",
        "stock_effect": True,
        "lines": [{"product_id": card["id"], "quantity": 500, "unit": "KG", "unit_price": 2.5, "discount_percent": 10,
                   "vat_rate": 20},
                  {"description": "Nakliye", "quantity": 1, "unit": "ADET", "unit_price": 100, "vat_rate": 20}]})
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["number"].startswith("FTR-")
    assert inv["subtotal"] == 1225.0 and inv["discount_total"] == 125.0
    assert inv["vat_total"] == 245.0 and inv["grand_total"] == 1470.0
    assert inv["status"] == "open" and inv["overdue"] is True  # vade gecmis

    levels = {x["product_id"]: x for x in client.get("/api/stock/levels").json()}
    assert levels[card["id"]]["total"] == 1500  # 2000 giris - 500 cikis

    # kismi tahsilat faturaya baglanir
    eur = _accounts(client)["Banka EUR"]
    r = client.post("/api/finance/transactions", json={"kind": "collection", "account_id": eur["id"], "contact_id": cid,
                                                       "amount": 470, "invoice_id": inv["id"], "date": "2024-02-15"})
    assert r.status_code == 200, r.text
    got = client.get(f"/api/invoices/{inv['id']}").json()
    assert got["status"] == "partial" and got["remaining"] == 1000.0 and len(got["payments"]) == 1
    # yanlis yon: satis faturasi odemeyle kapatilamaz
    r = client.post("/api/finance/transactions", json={"kind": "payment", "account_id": eur["id"], "contact_id": cid,
                                                       "amount": 1, "invoice_id": inv["id"]})
    assert r.status_code == 422
    # odemesi olan fatura silinemez
    assert client.delete(f"/api/invoices/{inv['id']}").status_code == 422

    # duzenleme: miktar degisir -> cari ve stok yeniden hesaplanir
    body = {**got, "lines": [{**got["lines"][0], "quantity": 1000}, got["lines"][1]]}
    r = client.put(f"/api/invoices/{inv['id']}", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["grand_total"] == 2820.0
    levels = {x["product_id"]: x for x in client.get("/api/stock/levels").json()}
    assert levels[card["id"]]["total"] == 1000

    st = client.get(f"/api/finance/statement/{cid}").json()
    eur_sum = next(s for s in st["summary"] if s["currency"] == "EUR")
    assert eur_sum["debit"] == 2820.0 and eur_sum["credit"] == 470.0 and eur_sum["closing"] == 2350.0
    assert [r["ref_type"] for r in st["rows"]] == ["invoice", "tx"]

    summ = {x["contact_id"]: x for x in client.get("/api/finance/contacts-summary").json()}
    b = summ[cid]["balances"][0]
    assert b["balance"] == 2350.0 and b["overdue"] == 2350.0
    assert summ[sup]["balances"][0]["balance"] == -2401.2

    # acik faturalar (tahsilat eslestirme)
    opens = client.get(f"/api/finance/open-invoices/{cid}").json()
    assert [o["id"] for o in opens] == [inv["id"]]


def test_payment_on_entry_opening_balance_and_period(client):
    cid = _new_contact(client, "Eski Müşteri", currency="USD")
    usd = _accounts(client)["Banka USD"]
    # acilis bakiyesi (devir)
    r = client.post("/api/finance/ledger-entries", json={"kind": "opening", "contact_id": cid, "currency": "USD",
                                                         "date": "2023-12-31", "debit": 1000})
    assert r.status_code == 200, r.text
    opening_id = r.json()["id"]
    # borc ve alacak ayni anda girilemez
    assert client.post("/api/finance/ledger-entries", json={"contact_id": cid, "debit": 1, "credit": 1}).status_code == 422
    # eski fatura: girerken tamamen odendi olarak isaretle
    r = client.post("/api/invoices", json={
        "kind": "sales", "number": "2024/015", "date": "2024-03-05", "contact_id": cid, "currency": "USD",
        "lines": [{"description": "Bakır katot", "quantity": 1000, "unit": "KG", "unit_price": 9.5}],
        "payment": {"account_id": usd["id"], "amount": 9500, "date": "2024-03-20"}})
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["status"] == "paid" and inv["remaining"] == 0
    # hesap para birimi farkli ise reddedilir
    eur = _accounts(client)["Banka EUR"]
    r = client.post("/api/invoices", json={
        "kind": "sales", "number": "2024/016", "contact_id": cid, "currency": "USD",
        "lines": [{"description": "x", "quantity": 1, "unit_price": 1}], "payment": {"account_id": eur["id"], "amount": 1}})
    assert r.status_code == 422

    # donem ekstresi: 2024-03-10 sonrasi -> devir = 1000 + 9500
    st = client.get(f"/api/finance/statement/{cid}", params={"date_from": "2024-03-10"}).json()
    s = st["summary"][0]
    assert s["opening"] == 10500.0 and s["credit"] == 9500.0 and s["closing"] == 1000.0
    # manuel kayit silinebilir, fatura kaydi ekstreden silinemez
    inv_row = client.get(f"/api/finance/statement/{cid}").json()["rows"][1]
    assert inv_row["ref_type"] == "invoice" and not inv_row["deletable"]
    assert client.delete(f"/api/finance/ledger-entries/{inv_row['id']}").status_code == 422
    assert client.delete(f"/api/finance/ledger-entries/{opening_id}").status_code == 200

    # odeme silinince fatura tekrar acik olur; sonra iptal edilebilir ve cariden duser
    tx = client.get(f"/api/invoices/{inv['id']}").json()["payments"][0]
    assert client.delete(f"/api/finance/transactions/{tx['id']}").status_code == 200
    assert client.get(f"/api/invoices/{inv['id']}").json()["status"] == "open"
    r = client.post(f"/api/invoices/{inv['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.get(f"/api/finance/statement/{cid}").json()["rows"] == []
    lst = client.get("/api/invoices", params={"kind": "sales", "q": "Eski Müşteri"}).json()
    assert lst["items"][0]["status"] == "cancelled" and "USD" not in lst["totals"]
