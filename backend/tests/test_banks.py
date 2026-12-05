"""Kasa/banka hesaplari: yeni banka, toplu hareket, virman, ekstre, silme korumasi, PDF banka bilgisi."""


def _contact(client, name):
    return client.post("/api/resources/contacts", json={"company": name, "type": "both"}).json()["id"]


def test_bank_accounts_bulk_transfer_and_statement(client):
    # yeni banka hesabi: hesap no, sube, acilis bakiyesi
    r = client.post("/api/resources/accounts", json={
        "name": "Deneme Bank EUR", "kind": "bank", "currency": "EUR", "bank_name": "Deneme Bank", "branch": "Merkez",
        "account_no": "123456", "iban": "XX00 0000 0000 0000", "opening_balance": 1000, "opening_date": "2024-01-01",
        "show_on_documents": False})
    assert r.status_code == 200, r.text
    eur = r.json()
    assert eur["account_no"] == "123456" and eur["opening_date"] == "2024-01-01"
    usd = client.post("/api/resources/accounts", json={"name": "Deneme Bank USD", "kind": "bank", "currency": "USD",
                                                       "bank_name": "Deneme Bank"}).json()
    cid = _contact(client, "Banka Test Cari")

    # cariye acik satis faturasi -> banka dokumunden tahsilat ile kapanir
    inv = client.post("/api/invoices", json={"kind": "sales", "number": "BT-1", "date": "2024-01-05", "contact_id": cid,
                                             "currency": "EUR", "lines": [{"description": "Mal", "quantity": 1, "unit_price": 500}]}).json()
    rows = [
        {"date": "2024-01-10", "kind": "collection", "contact_id": cid, "amount": "500", "invoice_id": inv["id"], "ref_no": "D-1"},
        {"date": "2024-01-11", "kind": "expense", "category": "Banka masrafı", "amount": "12,50", "description": "EFT ücreti"},
        {"date": "2024-01-12", "kind": "income", "category": "Faiz geliri", "amount": 3},
        {"date": "2024-01-12", "kind": "expense", "amount": ""},  # bos satir yok sayilir
    ]
    r = client.post(f"/api/finance/accounts/{eur['id']}/bulk", json={"rows": rows})
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 3
    assert client.get(f"/api/invoices/{inv['id']}").json()["status"] == "paid"

    # hatali satir varsa hicbiri kaydedilmez, satir no bildirilir
    r = client.post(f"/api/finance/accounts/{eur['id']}/bulk", json={"rows": [
        {"date": "2024-01-13", "kind": "expense", "amount": 1}, {"date": "2024-01-13", "kind": "payment", "amount": 5}]})
    assert r.status_code == 422 and r.json()["detail"].startswith("2. satır")

    # virman: farkli para birimi -> karsi tutar zorunlu
    r = client.post("/api/finance/transfers", json={"from_account_id": eur["id"], "to_account_id": usd["id"], "amount": 100, "date": "2024-01-15"})
    assert r.status_code == 422
    r = client.post("/api/finance/transfers", json={"from_account_id": eur["id"], "to_account_id": usd["id"], "amount": 100,
                                                    "to_amount": 108.5, "date": "2024-01-15"})
    assert r.status_code == 200, r.text

    st = client.get(f"/api/finance/accounts/{eur['id']}/statement").json()
    assert st["opening"] == 1000 and st["total_in"] == 503 and st["total_out"] == 112.5 and st["closing"] == 1390.5
    assert st["rows"][-1]["counter_account"] == "Deneme Bank USD"
    # donem filtresi: 12 Ocak'tan itibaren devir = 1000 + 500 - 12,5
    st2 = client.get(f"/api/finance/accounts/{eur['id']}/statement", params={"date_from": "2024-01-12"}).json()
    assert st2["opening"] == 1487.5 and len(st2["rows"]) == 2
    bal = {a["id"]: a for a in client.get("/api/finance/accounts/balances").json()}
    assert bal[usd["id"]]["balance"] == 108.5 and bal[eur["id"]]["account_no"] == "123456"

    # virmanin bir ayagi silinince digeri de silinir
    tid = st["rows"][-1]["id"]
    assert client.delete(f"/api/finance/transactions/{tid}").status_code == 200
    bal = {a["id"]: a for a in client.get("/api/finance/accounts/balances").json()}
    assert bal[usd["id"]]["balance"] == 0 and bal[eur["id"]]["balance"] == 1490.5

    # hareketi olan hesap ve cari silinemez
    assert client.delete(f"/api/resources/accounts/{eur['id']}").status_code == 422
    assert client.delete(f"/api/resources/contacts/{cid}").status_code == 422
    assert client.delete(f"/api/resources/accounts/{usd['id']}").status_code == 200


def test_pdf_uses_accounts_marked_for_documents(client):
    from app.db import SessionLocal
    from app.routers.pdfs import document_banks
    client.post("/api/resources/accounts", json={"name": "Belge Bank GBP", "kind": "bank", "currency": "GBP",
                                                 "bank_name": "Belge Bank", "iban": "GB00 TEST", "show_on_documents": True})
    with SessionLocal() as db:
        banks = document_banks(db)
    assert any(b["iban"] == "GB00 TEST" and b["currency"] == "GBP" for b in banks)
    assert all(b["iban"] != "XX00 0000 0000 0000" for b in banks)  # isaretsiz hesap basilmaz
