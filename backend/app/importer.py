"""NAROPEL SATIS (Firebase) disa aktarimini ERP veritabanina aktarir.

Tekrar calistirilabilir: kayitlar legacy_id ile eslenir, var olanlar guncellenir.
Kullanicilar sifresiz ve PASIF aktarilir; yonetici sifre belirleyip aktif eder.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Contact, Product, Quote, QuoteLine, RecipeItem, Role, Setting, User
from .security import normalize_username

SHIPMENT_KEYS = {"placeOfLoading": "place_of_loading", "origin": "origin", "validityNote": "validity_note",
                 "deliveryTerm": "delivery_term", "netWeightKg": "net_weight_kg", "grossWeightKg": "gross_weight_kg",
                 "bankInfo": "bank_info", "paymentTerm": "payment_term", "vatNote": "vat_note", "extraNote": "extra_note"}


def _date(ms) -> dt.date:
    try:
        return dt.datetime.fromtimestamp(int(ms) / 1000, dt.timezone.utc).date()
    except (TypeError, ValueError):
        return dt.date.today()


def _ship(s: dict | None) -> dict:
    return {SHIPMENT_KEYS.get(k, k): v for k, v in (s or {}).items()}


def _setting(db: Session, key: str) -> dict:
    s = db.get(Setting, key)
    return dict(s.value) if s else {}


def _put(db: Session, key: str, value: dict):
    s = db.get(Setting, key) or Setting(key=key)
    s.value = value
    db.add(s)


def _upsert(db: Session, model, legacy_id: str, **fields):
    obj = db.scalar(select(model).where(model.legacy_id == legacy_id))
    created = obj is None
    if created:
        obj = model(legacy_id=legacy_id)
        db.add(obj)
    for k, v in fields.items():
        setattr(obj, k, v)
    return obj, created


def import_firebase(db: Session, data: dict) -> dict:
    stats: dict[str, list[int]] = {}

    def count(kind, created):
        s = stats.setdefault(kind, [0, 0])
        s[0 if created else 1] += 1

    # -- cariler --
    contacts = {}
    for c in data.get("contacts", []):
        obj, new = _upsert(db, Contact, c["_id"], company=(c.get("company") or "").strip() or "(adsız)",
                           type=c.get("type") or "customer", contact_person=c.get("contactPerson") or "",
                           email=c.get("email") or "", phone=c.get("phone") or "", address=c.get("address") or "",
                           city=c.get("city") or "", country=c.get("country") or "", tax_no=c.get("taxNo") or "",
                           vat_no=c.get("vatNo") or "", default_currency=c.get("defaultCurrency") or "EUR",
                           vat_mode=c.get("vatMode") or "exportExempt", payment_term=c.get("paymentTerm") or "",
                           delivery_term=c.get("deliveryTerm") or "", notes=c.get("notes") or "")
        contacts[c["_id"]] = obj
        count("cariler", new)
    db.flush()

    def supplier(sid):
        o = contacts.get(sid or "")
        return o.id if o else None

    # -- urunler --
    products = {}
    for r in data.get("rawMaterials", []):
        obj, new = _upsert(db, Product, r["_id"], module="raw", name=r.get("name") or "", spec=r.get("spec") or "",
                           origin=r.get("origin") or "", price_per_kg=r.get("pricePerKg"), currency=r.get("currency") or "USD",
                           notes=r.get("notes") or "", supplier_id=supplier(r.get("supplierId")), unit="kg")
        products[r["_id"]] = obj
        count("hammaddeler", new)
    for r in data.get("copperProducts", []):
        obj, new = _upsert(db, Product, r["_id"], module="copper", name=r.get("name") or "", category=r.get("category") or "",
                           spec=r.get("spec") or "", premium_per_ton=r.get("premiumPerTon"),
                           packing_size=r.get("packingSize") or "", produce_time=r.get("produceTime") or "",
                           notes=r.get("notes") or "", supplier_id=supplier(r.get("supplierId")), unit="kg")
        products[r["_id"]] = obj
        count("bakır ürünleri", new)
    db.flush()
    for r in data.get("tradeProducts", []):
        link = products.get(r.get("rawMaterialId") or "")
        obj, new = _upsert(db, Product, r["_id"], module="trade", name=r.get("name") or "", spec=r.get("spec") or "",
                           origin=r.get("origin") or "", price_per_kg=r.get("manualPricePerKg"),
                           currency=r.get("manualCurrency") or "USD", link_product_id=link.id if link else None,
                           notes=r.get("notes") or "", supplier_id=supplier(r.get("supplierId")), unit="kg")
        products[r["_id"]] = obj
        count("al-sat ürünleri", new)
    for r in data.get("recipes", []):
        obj, new = _upsert(db, Product, r["_id"], module="granule", name=r.get("name") or "", shore=r.get("shore"),
                           density=r.get("density") or None, wastage_percent=r.get("wastagePercent") or 0,
                           extra_cost_per_kg=r.get("extraCostPerKg") or 0,
                           extra_cost_currency=r.get("extraCostCurrency") or "USD", notes=r.get("notes") or "",
                           extra={"properties": r.get("properties") or []}, unit="kg")
        db.flush()
        obj.recipe_items.clear()
        db.flush()
        for i, it in enumerate(r.get("items") or []):
            raw = products.get(it.get("rawMaterialId") or "")
            if raw:
                obj.recipe_items.append(RecipeItem(raw_id=raw.id, amount_kg=float(it.get("amountKg") or 0), sort=i))
        products[r["_id"]] = obj
        count("reçeteler", new)
    db.flush()

    # -- teklifler --
    for q in data.get("quotes", []):
        cust = contacts.get(q.get("customerId") or "")
        obj, new = _upsert(
            db, Quote, q["_id"], module=q.get("module") or "copper", number=q.get("proformaNo") or q["_id"],
            date=_date(q.get("dateMillis") or q.get("createdAtMillis")), status=q.get("status") or "draft",
            currency=q.get("currency") or "EUR", vat_mode=q.get("vatMode") or "exportExempt",
            vat_rate=float(q.get("vatRatePercent") or 20), customer_id=cust.id if cust else None,
            customer={"company": q.get("customerName") or "", "contact_person": q.get("customerContactPerson") or "",
                      "email": q.get("customerEmail") or "", "phone": q.get("customerPhone") or "",
                      "address": q.get("customerAddress") or "", "country": q.get("customerCountry") or "",
                      "tax_no": q.get("customerTaxNo") or "", "vat_no": q.get("customerVatNo") or ""},
            rates=q.get("rates") or {}, lme={"perTon": q.get("lmeSnapshotPerTon"), "currency": q.get("lmeSnapshotCurrency")},
            shipment=_ship(q.get("shipment")), payment_term=(q.get("shipment") or {}).get("paymentTerm") or "",
            notes=q.get("notes") or "", subtotal=q.get("totalSubtotal") or 0, vat_total=q.get("totalVat") or 0,
            grand_total=q.get("totalGrand") or 0, weight_kg=q.get("totalWeightKg") or 0, cost_total=q.get("totalCost") or 0,
            created_by="aktarım")
        db.flush()
        obj.lines.clear()
        db.flush()
        for i, ln in enumerate(q.get("lines") or []):
            p = products.get(ln.get("productId") or "")
            m = ln.get("margin") or {}
            obj.lines.append(QuoteLine(
                sort=i, product_id=p.id if p else None, description=ln.get("description") or "",
                quantity=float(ln.get("quantityKg") or 0), unit="KG", unit_cost=float(ln.get("unitCostPerTon") or 0),
                margin_type=m.get("type") or "percent", margin_value=float(m.get("value") or 0),
                manual_price=ln.get("manualUnitPricePerTon"), unit_price=float(ln.get("unitPricePerTon") or 0),
                line_total=float(ln.get("lineTotal") or 0), weight_kg=float(ln.get("quantityKg") or 0),
                extra={"packing_qty": ln.get("packingQty") or "", "packing": ln.get("packingSize") or "",
                       "delivery_time": ln.get("produceTime") or ""}))
        count("teklifler", new)

    # -- kullanicilar (pasif, sifresiz) --
    roles = {r.name: r for r in db.scalars(select(Role))}
    for u in data.get("users", []):
        uname = normalize_username(u.get("username") or "")
        if not uname:
            continue
        existing = db.scalar(select(User).where(User.username == uname))
        if existing:
            if not existing.legacy_id:
                existing.legacy_id = u["_id"]
            count("kullanıcılar", False)
            continue
        role = roles.get("Yönetici" if u.get("role") == "admin" else "Satış")
        db.add(User(username=uname, display_username=u.get("username") or uname, full_name=u.get("fullName") or "",
                    role_id=role.id if role else None, active=False, password_hash="", legacy_id=u["_id"]))
        count("kullanıcılar", True)

    # -- ayarlar --
    app = data.get("settings/app") or {}
    if app:
        seller = app.get("seller") or {}
        comp = _setting(db, "company")
        comp.update({"name": seller.get("company") or comp.get("name", ""), "address": seller.get("address") or "",
                     "email": seller.get("email") or "", "phone": seller.get("phone") or "",
                     "vat_no": seller.get("vatNo") or "", "tax_no": seller.get("taxNo") or "",
                     "contact_person": seller.get("contactPerson") or ""})
        _put(db, "company", comp)
        _put(db, "bank_accounts", {"items": [{"currency": (b.get("currency") or "").upper(), "iban": b.get("iban") or "",
                                              "swift": b.get("swift") or "", "bank_name": b.get("bankName") or ""}
                                             for b in app.get("bankAccounts") or []]})
        seqs = _setting(db, "sequences")
        qs = seqs.get("quote", {"prefix": "NRP-", "last": 0})
        qs["prefix"] = app.get("proformaPrefix") or qs.get("prefix", "NRP-")
        qs["last"] = max(int(qs.get("last", 0)), int(app.get("lastProformaNumber") or 0))
        seqs["quote"] = qs
        _put(db, "sequences", seqs)
        qd = _setting(db, "quote_defaults")
        qd.update({"currency": app.get("defaultCurrency") or qd.get("currency", "EUR"),
                   "vat_mode": app.get("defaultVatMode") or qd.get("vat_mode", "exportExempt"),
                   "vat_rate": app.get("vatRatePercent") or qd.get("vat_rate", 20),
                   "shipment": _ship(app.get("defaultShipment"))})
        _put(db, "quote_defaults", qd)
        count("ayarlar", False)
    lme = data.get("settings/lme") or {}
    if lme:
        cur = _setting(db, "lme")
        hist = {**(cur.get("history") or {}), **(lme.get("history") or {})}
        cur.update({"perTon": lme.get("manualLmePerTon") or lme.get("lmePerTon") or cur.get("perTon", 0),
                    "currency": lme.get("currency") or "USD", "defaultPremiumPerTon": lme.get("defaultPremiumPerTon", 250),
                    "source": lme.get("source") or "", "history": dict(sorted(hist.items())[-400:])})
        _put(db, "lme", cur)
    rates = data.get("rates/latest") or {}
    if rates:
        cur = _setting(db, "rates")
        cur.update({"usdTry": rates.get("usdTrySell") or rates.get("usdTryBuy"),
                    "eurTry": rates.get("eurTrySell") or rates.get("eurTryBuy"),
                    "manualUsdTry": rates.get("manualUsdTry"), "manualEurTry": rates.get("manualEurTry"),
                    "source": rates.get("source") or ""})
        _put(db, "rates", cur)
    templates = data.get("shipmentTemplates") or []
    if templates:
        _put(db, "shipment_templates", {"items": [{"name": t.get("name") or "", "info": _ship(t.get("info"))}
                                                  for t in templates]})
    db.commit()
    return {k: {"eklenen": v[0], "güncellenen": v[1]} for k, v in stats.items()}
