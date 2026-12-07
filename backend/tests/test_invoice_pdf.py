"""Satis faturasi PDF ciktisi."""


def test_sales_invoice_pdf(client):
    cid = client.post("/api/resources/contacts", json={"company": "PDF Müşteri Ltd", "type": "customer",
                                                       "default_currency": "EUR"}).json()["id"]
    r = client.post("/api/invoices", json={
        "kind": "sales", "date": "2024-03-01", "contact_id": cid, "currency": "EUR", "payment_term": "Settled",
        "shipment": {"place_of_loading": "Istanbul", "delivery_term": "FCA - Gebze", "origin": "TURKEY",
                     "gross_weight_kg": "1.020", "vat_note": "VAT not charged", "bogus": "x", "packing": ""},
        "lines": [{"description": "Copper Rod 8mm", "quantity": "1.000", "unit": "KG", "unit_price": "11,5", "vat_rate": 0}]})
    assert r.status_code == 200, r.text
    inv = r.json()
    ship = client.get(f"/api/invoices/{inv['id']}").json()["shipment"]
    assert ship == {"place_of_loading": "Istanbul", "delivery_term": "FCA - Gebze", "origin": "TURKEY",
                    "gross_weight_kg": "1.020", "vat_note": "VAT not charged"}
    # sevkiyat gonderilmeden kaydedilirse eski bilgiler korunur
    body = client.get(f"/api/invoices/{inv['id']}").json()
    body.pop("shipment")
    assert client.put(f"/api/invoices/{inv['id']}", json=body).status_code == 200
    assert client.get(f"/api/invoices/{inv['id']}").json()["shipment"]["origin"] == "TURKEY"
    assert "invoice" in client.get("/api/pdf/meta").json()["doc_types"]
    r = client.get(f"/api/pdf/invoice/{inv['id']}")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    # alis faturasinin PDF'i yok
    sup = client.post("/api/resources/contacts", json={"company": "PDF Tedarikçi", "type": "supplier"}).json()["id"]
    p = client.post("/api/invoices", json={"kind": "purchase", "number": "X-1", "date": "2024-03-01", "contact_id": sup,
                                           "currency": "EUR", "lines": [{"description": "x", "quantity": "1", "unit_price": "1"}]})
    assert p.status_code == 200, p.text
    assert client.get(f"/api/pdf/invoice/{p.json()['id']}").status_code == 404
