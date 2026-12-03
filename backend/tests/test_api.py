def test_login_fail(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "yanlis"})
    assert r.status_code == 401


def test_me_and_lookups(client):
    me = client.get("/api/auth/me").json()
    assert me["is_admin"]
    lk = client.get("/api/lookups").json()
    assert any(x["value"] == "EXW" for x in lk["incoterms"]["items"])
    # kullanici yeni teslim sekli ekleyebilir
    r = client.post("/api/lookups/incoterms", json={"value": "FOB Gebze", "label": "FOB - Gebze"})
    assert r.status_code == 200, r.text


def test_contact_and_custom_field(client):
    r = client.put("/api/forms/contacts", json={"fields": [{"key": "phone", "label": "Telefon No"}],
                                               "custom": [{"key": "sector", "label": "Sektör", "type": "text"}]})
    assert r.status_code == 200, r.text
    sch = client.get("/api/resources/contacts/schema").json()
    assert any(f["key"] == "sector" for f in sch["fields"])
    r = client.post("/api/resources/contacts", json={"company": "Test GmbH", "type": "customer", "sector": "Enerji",
                                                    "country": "Germany"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["sector"] == "Enerji"
    assert client.get("/api/resources/contacts", params={"q": "test"}).json()["total"] == 1


def _contact(client):
    return client.get("/api/resources/contacts").json()["items"][0]["id"]


def test_copper_quote_flow(client):
    client.put("/api/settings/lme", json={"perTon": 10000, "defaultPremiumPerTon": 250})
    p = client.post("/api/resources/copper_products", json={"name": "Katot", "premium_per_ton": 300}).json()
    cost = client.get("/api/quotes/cost", params={"module": "copper", "product_id": p["id"], "currency": "USD"}).json()
    assert round(cost["unit_cost"]) == 10300
    body = {"module": "copper", "customer_id": _contact(client), "currency": "USD", "vat_mode": "exportExempt",
            "lines": [{"product_id": p["id"], "description": "Katot", "quantity": 2000, "unit": "KG",
                       "unit_cost": 10300, "margin_type": "amountPerTon", "margin_value": 200}]}
    r = client.post("/api/quotes", json=body)
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["number"] == "NRP-1"
    assert q["subtotal"] == 21000.0 and q["profit"] == 400.0
    pdf = client.get(f"/api/pdf/quote/{q['id']}")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    o = client.post(f"/api/quotes/{q['id']}/to-order").json()
    o = client.get(f"/api/orders/{o['order_id']}").json()
    assert o["lines"][0]["line_total"] == 21000.0
    client.post(f"/api/orders/{o['id']}/fulfil")
    lv = client.get("/api/stock/levels").json()
    assert any(x["product_id"] == p["id"] and x["total"] == -2000 for x in lv)
    inv = client.post(f"/api/orders/{o['id']}/invoice").json()
    assert inv["status"] == "invoiced"
    bal = client.get("/api/finance/contact-balances").json()
    assert bal[0]["balance"] == 21000.0
    acc = client.get("/api/finance/accounts/balances").json()
    usd = next(a for a in acc if a["currency"] == "USD")
    client.post("/api/finance/transactions", json={"kind": "collection", "account_id": usd["id"],
                                                   "contact_id": _contact(client), "amount": 21000})
    assert client.get("/api/finance/contact-balances").json() == []
    dash = client.get("/api/dashboard", params={"currency": "USD"}).json()
    assert dash["stats"]["won_count"] == 1


def test_recipe(client):
    raw = client.post("/api/resources/raw_materials", json={"name": "PVC", "price_per_kg": 1.2, "currency": "EUR"}).json()
    raw2 = client.post("/api/resources/raw_materials", json={"name": "DOTP", "price_per_kg": 1.6, "currency": "EUR"}).json()
    r = client.post("/api/recipes", json={"name": "Granül 70A", "wastage_percent": 2, "extra_cost_per_kg": 0.1,
                                          "extra_cost_currency": "EUR",
                                          "items": [{"raw_id": raw["id"], "amount_kg": 60}, {"raw_id": raw2["id"], "amount_kg": 40}]})
    assert r.status_code == 200, r.text
    assert r.json()["total_kg"] == 100


def test_pdf_templates(client):
    ts = client.get("/api/pdf/templates").json()
    assert {t["doc_type"] for t in ts} == {"quote", "cable_quote", "order"}
    t = ts[0]
    t["elements"].append({"id": "note", "type": "text", "x": 15, "y": 270, "w": 100, "h": 6, "text": "Teşekkürler!"})
    assert client.put(f"/api/pdf/templates/{t['id']}", json=t).status_code == 200
    r = client.post("/api/pdf/preview", json={"template": t})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
