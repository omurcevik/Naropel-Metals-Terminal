"""Teklifler (Bakir / Granul / Al-Sat / Kablo): hesaplama, kayit, durum, siparise donusturme."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Contact, Order, OrderLine, Product, Quote, QuoteLine, User
from ..security import audit, current_user, level
from .core import get_setting, next_number, peek_number

router = APIRouter(prefix="/api/quotes", tags=["teklifler"])

MODULES = {"copper": "trade", "granule": "trade", "trade": "trade", "cable": "cable"}
STATUSES = {"draft": "Taslak", "sent": "Gönderildi", "won": "Kazanıldı", "lost": "Olumsuz"}


def _perm(user: User, module: str, write=False):
    perm = MODULES.get(module)
    if not perm:
        raise HTTPException(404, "Teklif türü bulunamadı")
    if level(user, perm) < (2 if write else 1):
        raise HTTPException(403, "Bu teklif türü için yetkiniz yok")


# ---- Kur donusumu ------------------------------------------------------------------------------
def try_rate(rates: dict, cur: str) -> float:
    cur = (cur or "TRY").upper()
    if cur in ("TRY", "TL"):
        return 1.0
    key = {"USD": "usdTry", "EUR": "eurTry", "GBP": "gbpTry"}.get(cur)
    v = float(rates.get(key) or 0)
    if v <= 0:
        raise HTTPException(422, f"{cur} kuru tanımlı değil. Kurlar ekranından girin.")
    return v


def convert(amount: float, src: str, dst: str, rates: dict) -> float:
    if (src or "").upper() == (dst or "").upper():
        return amount
    return amount * try_rate(rates, src) / try_rate(rates, dst)


def current_rates(db: Session) -> dict:
    r = get_setting(db, "rates")
    out = {"usdTry": r.get("manualUsdTry") or r.get("usdTry"), "eurTry": r.get("manualEurTry") or r.get("eurTry"),
           "gbpTry": r.get("gbpTry")}
    if out["usdTry"] and out["eurTry"]:
        out["eurUsd"] = out["eurTry"] / out["usdTry"]
    return out


# ---- Maliyet onerileri -------------------------------------------------------------------------
def recipe_cost_per_kg(p: Product, currency: str, rates: dict) -> float:
    total_kg = sum(i.amount_kg for i in p.recipe_items) or 0
    if total_kg <= 0:
        return 0.0
    cost = sum(convert((i.raw.price_per_kg or 0) * i.amount_kg, i.raw.currency, currency, rates) for i in p.recipe_items)
    per_kg = cost / total_kg * (1 + (p.wastage_percent or 0) / 100)
    per_kg += convert(p.extra_cost_per_kg or 0, p.extra_cost_currency, currency, rates)
    return per_kg


def suggest_cost(db: Session, module: str, product: Product, currency: str, rates: dict, lme: dict | None = None) -> float:
    """Ticaret urunleri icin TON basina maliyet (teklif para biriminde)."""
    if module == "copper":
        lme = lme or get_setting(db, "lme")
        per_ton = float(lme.get("perTon") or 0)
        premium = product.premium_per_ton if product.premium_per_ton is not None else float(lme.get("premium") or 0)
        return convert(per_ton + premium, lme.get("currency", "USD"), currency, rates)
    if module == "granule":
        return recipe_cost_per_kg(product, currency, rates) * 1000
    if module == "trade":
        src = product
        if product.link_product_id:
            src = db.get(Product, product.link_product_id) or product
        return convert((src.price_per_kg or 0) * 1000, src.currency, currency, rates)
    return 0.0


# ---- Hesaplama ---------------------------------------------------------------------------------
def calc_line(module: str, ln: dict) -> dict:
    qty = float(ln.get("quantity") or 0)
    cost = float(ln.get("unit_cost") or 0)
    mtype = ln.get("margin_type") or "percent"
    m = float(ln.get("margin_value") or 0)
    disc = float(ln.get("discount_percent") or 0)
    manual = ln.get("manual_price")
    if manual not in (None, ""):
        price = float(manual)
    elif mtype == "percent":
        price = cost * (1 + m / 100)
    elif mtype == "onSales":  # satis uzerinden kar (Excel: maliyet / (1 - marj))
        price = cost / (1 - m / 100) if m < 100 else cost
    elif mtype == "amountPerKg":
        price = cost + m * 1000
    else:  # amountPerTon / amountPerUnit
        price = cost + m
    price = price * (1 - disc / 100)
    if module == "cable":
        total = qty * price
        cost_total = qty * cost
        weight = qty / 1000 * float((ln.get("extra") or {}).get("weight_kg_km") or 0)
    else:
        total = qty / 1000 * price
        cost_total = qty / 1000 * cost
        weight = qty
    return {"unit_price": round(price, 6), "line_total": round(total, 2), "cost_total": cost_total, "weight_kg": weight}


def calc_quote(module: str, lines: list[dict], vat_mode: str, vat_rate: float) -> dict:
    sub = cost = weight = 0.0
    for ln in lines:
        r = calc_line(module, ln)
        ln.update({"unit_price": r["unit_price"], "line_total": r["line_total"], "weight_kg": r["weight_kg"]})
        sub += r["line_total"]
        cost += r["cost_total"]
        weight += r["weight_kg"]
    vat = sub * vat_rate / 100 if vat_mode == "domestic" else 0.0
    return {"subtotal": round(sub, 2), "vat_total": round(vat, 2), "grand_total": round(sub + vat, 2),
            "cost_total": round(cost, 2), "profit": round(sub - cost, 2), "weight_kg": round(weight, 3)}


# ---- Serilestirme -------------------------------------------------------------------------------
def line_dict(ln: QuoteLine):
    return {"id": ln.id, "sort": ln.sort, "product_id": ln.product_id, "cable_key": ln.cable_key,
            "description": ln.description, "quantity": ln.quantity, "unit": ln.unit, "unit_cost": ln.unit_cost,
            "margin_type": ln.margin_type, "margin_value": ln.margin_value, "discount_percent": ln.discount_percent,
            "manual_price": ln.manual_price, "unit_price": ln.unit_price, "line_total": ln.line_total,
            "weight_kg": ln.weight_kg, "extra": ln.extra or {}}


def quote_dict(q: Quote, lines=True):
    d = {"id": q.id, "module": q.module, "number": q.number, "date": q.date.isoformat(), "status": q.status,
         "status_label": STATUSES.get(q.status, q.status), "currency": q.currency, "vat_mode": q.vat_mode,
         "vat_rate": q.vat_rate, "customer_id": q.customer_id, "customer": q.customer or {}, "rates": q.rates or {},
         "lme": q.lme or {}, "shipment": q.shipment or {}, "payment_term": q.payment_term, "notes": q.notes,
         "price_list_id": q.price_list_id, "subtotal": q.subtotal, "vat_total": q.vat_total, "grand_total": q.grand_total,
         "weight_kg": q.weight_kg, "cost_total": q.cost_total, "profit": round(q.subtotal - q.cost_total, 2),
         "template_id": q.template_id, "created_by": q.created_by, "extra": q.extra or {},
         "updated_at": q.updated_at.isoformat() if q.updated_at else None}
    if lines:
        d["lines"] = [line_dict(x) for x in q.lines]
    return d


def customer_snapshot(c: Contact | None, data: dict) -> dict:
    snap = dict(data.get("customer") or {})
    if c:
        for k in ("company", "contact_person", "email", "phone", "address", "city", "country", "tax_office", "tax_no", "vat_no"):
            snap.setdefault(k, getattr(c, k))
            if not snap.get(k):
                snap[k] = getattr(c, k)
    return snap


# ---- Uclar -------------------------------------------------------------------------------------
@router.get("")
def list_quotes(module: str = "", status: str = "", q: str = "", customer_id: int | None = None,
                date_from: str = "", date_to: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    mods = [module] if module else [m for m in MODULES if level(user, MODULES[m]) >= 1]
    for m in mods:
        _perm(user, m)
    stmt = select(Quote).where(Quote.module.in_(mods))
    if status:
        stmt = stmt.where(Quote.status.in_(status.split(",")))
    if customer_id:
        stmt = stmt.where(Quote.customer_id == customer_id)
    if date_from:
        stmt = stmt.where(Quote.date >= dt.date.fromisoformat(date_from))
    if date_to:
        stmt = stmt.where(Quote.date <= dt.date.fromisoformat(date_to))
    items = [quote_dict(x, lines=False) for x in db.scalars(stmt.order_by(Quote.date.desc(), Quote.id.desc()))]
    if q:
        ql = q.lower()
        items = [i for i in items if ql in (i["number"] + " " + str(i["customer"].get("company", "")) + " " + i["notes"]).lower()]
    return items


@router.get("/next-number")
def next_no(module: str = "copper", db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"number": peek_number(db, "cable_quote" if module == "cable" else "quote")}


@router.get("/defaults")
def defaults(module: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _perm(user, module)
    qd = get_setting(db, "quote_defaults")
    return {"number": peek_number(db, "cable_quote" if module == "cable" else "quote"),
            "date": dt.date.today().isoformat(), "currency": qd.get("currency", "EUR"),
            "vat_mode": qd.get("vat_mode", "exportExempt"), "vat_rate": qd.get("vat_rate", 20),
            "shipment": qd.get("shipment", {}), "rates": current_rates(db), "lme": get_setting(db, "lme"),
            "status": "draft"}


@router.get("/cost")
def cost(module: str, product_id: int, currency: str = "EUR", db: Session = Depends(get_db), user: User = Depends(current_user)):
    _perm(user, module)
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404, "Ürün bulunamadı")
    rates = current_rates(db)
    return {"unit_cost": round(suggest_cost(db, module, p, currency, rates), 4), "currency": currency}


@router.get("/{qid}")
def get_quote(qid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    _perm(user, q.module)
    return quote_dict(q)


def _save(db: Session, q: Quote, data: dict, user: User):
    module = q.module
    lines = [dict(x) for x in data.get("lines", [])]
    if not lines:
        raise HTTPException(422, "En az bir satır ekleyin")
    vat_mode = data.get("vat_mode", q.vat_mode or "exportExempt")
    vat_rate = float(data.get("vat_rate", q.vat_rate or 20))
    totals = calc_quote(module, lines, vat_mode, vat_rate)
    number = (data.get("number") or "").strip()
    if not number:
        number = next_number(db, "cable_quote" if module == "cable" else "quote")
    dup = db.scalar(select(Quote).where(Quote.number == number, Quote.id != (q.id or 0)))
    if dup:
        raise HTTPException(422, f'"{number}" numarası zaten kullanılıyor. Farklı bir numara girin.')
    # elle girilen numara siradaki numarayi ileri tasir
    seq_key = "cable_quote" if module == "cable" else "quote"
    seqs = get_setting(db, "sequences")
    cfg = seqs.get(seq_key, {})
    prefix = cfg.get("prefix", "")
    if prefix and number.startswith(prefix) and number[len(prefix):].isdigit() and int(number[len(prefix):]) > int(cfg.get("last", 0)):
        cfg["last"] = int(number[len(prefix):])
        seqs[seq_key] = cfg
        from .core import put_setting
        put_setting(db, "sequences", dict(seqs))
    cust = db.get(Contact, data["customer_id"]) if data.get("customer_id") else None
    q.number = number
    q.date = dt.date.fromisoformat(data.get("date") or dt.date.today().isoformat())
    q.status = data.get("status", q.status or "draft")
    q.currency = data.get("currency", q.currency or "EUR")
    q.vat_mode, q.vat_rate = vat_mode, vat_rate
    q.customer_id = cust.id if cust else None
    q.customer = customer_snapshot(cust, data)
    q.rates = data.get("rates") or q.rates or {}
    q.lme = data.get("lme") or q.lme or {}
    q.shipment = data.get("shipment") or {}
    q.payment_term = data.get("payment_term", "") or ""
    q.notes = data.get("notes", "") or ""
    q.template_id = data.get("template_id")
    q.price_list_id = data.get("price_list_id", q.price_list_id)
    q.extra = data.get("extra") or {}
    q.subtotal, q.vat_total, q.grand_total = totals["subtotal"], totals["vat_total"], totals["grand_total"]
    q.cost_total, q.weight_kg = totals["cost_total"], totals["weight_kg"]
    q.lines.clear()
    db.flush()
    for i, ln in enumerate(lines):
        q.lines.append(QuoteLine(
            sort=i, product_id=ln.get("product_id") or None, cable_key=ln.get("cable_key") or "",
            description=ln.get("description") or "", quantity=float(ln.get("quantity") or 0),
            unit=ln.get("unit") or ("M" if module == "cable" else "KG"), unit_cost=float(ln.get("unit_cost") or 0),
            margin_type=ln.get("margin_type") or "percent", margin_value=float(ln.get("margin_value") or 0),
            discount_percent=float(ln.get("discount_percent") or 0),
            manual_price=None if ln.get("manual_price") in (None, "") else float(ln["manual_price"]),
            unit_price=ln["unit_price"], line_total=ln["line_total"], weight_kg=ln["weight_kg"], extra=ln.get("extra") or {}))
    return q


@router.post("/calculate")
def calculate(data: dict, user: User = Depends(current_user)):
    lines = [dict(x) for x in data.get("lines", [])]
    totals = calc_quote(data.get("module", "copper"), lines, data.get("vat_mode", "exportExempt"), float(data.get("vat_rate", 20)))
    return {"lines": [{k: ln[k] for k in ("unit_price", "line_total", "weight_kg")} for ln in lines], **totals}


@router.post("")
def create_quote(data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    module = data.get("module", "copper")
    _perm(user, module, True)
    q = Quote(module=module, created_by=user.display_username)
    db.add(q)
    _save(db, q, data, user)
    db.flush()
    audit(db, user, "create", "quote", q.id, f"{q.number} teklifi oluşturuldu")
    db.commit()
    return quote_dict(q)


@router.put("/{qid}")
def update_quote(qid: int, data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    _perm(user, q.module, True)
    _save(db, q, data, user)
    audit(db, user, "update", "quote", q.id, f"{q.number} teklifi güncellendi")
    db.commit()
    return quote_dict(q)


@router.post("/{qid}/status")
def set_status(qid: int, data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    _perm(user, q.module, True)
    st = data.get("status")
    if st not in STATUSES:
        raise HTTPException(422, "Geçersiz durum")
    old = q.status
    q.status = st
    audit(db, user, "statusChange", "quote", q.id, f"{q.number}: {STATUSES.get(old)} → {STATUSES[st]}")
    db.commit()
    return quote_dict(q, lines=False)


@router.post("/{qid}/copy")
def copy_quote(qid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    _perm(user, q.module, True)
    data = quote_dict(q)
    data.update({"number": "", "status": "draft", "date": dt.date.today().isoformat()})
    n = Quote(module=q.module, created_by=user.display_username)
    db.add(n)
    _save(db, n, data, user)
    db.flush()
    audit(db, user, "create", "quote", n.id, f"{q.number} teklifinden {n.number} kopyalandı")
    db.commit()
    return quote_dict(n)


@router.delete("/{qid}")
def delete_quote(qid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    _perm(user, q.module, True)
    if db.scalar(select(Order).where(Order.quote_id == q.id)):
        raise HTTPException(422, "Bu tekliften sipariş oluşturulmuş; önce siparişi silin")
    audit(db, user, "delete", "quote", q.id, f"{q.number} teklifi silindi")
    db.delete(q)
    db.commit()
    return {"ok": True}


@router.post("/{qid}/to-order")
def to_order(qid: int, data: dict | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Kazanilan teklifi satis siparisine donusturur."""
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    if level(user, "sales") < 2:
        raise HTTPException(403, "Sipariş oluşturma yetkiniz yok")
    if db.scalar(select(Order).where(Order.quote_id == q.id)):
        raise HTTPException(422, "Bu teklif için zaten sipariş var")
    o = Order(kind="sales", number=next_number(db, "order"), date=dt.date.today(), contact_id=q.customer_id,
              quote_id=q.id, currency=q.currency, vat_mode=q.vat_mode, vat_rate=q.vat_rate,
              warehouse_id=(data or {}).get("warehouse_id"),
              subtotal=q.subtotal, vat_total=q.vat_total, grand_total=q.grand_total,
              notes=f"{q.number} teklifinden oluşturuldu")
    for i, ln in enumerate(q.lines):
        basis = 1.0 if q.module == "cable" else 1000.0
        o.lines.append(OrderLine(sort=i, product_id=ln.product_id, description=ln.description, quantity=ln.quantity,
                                 unit=ln.unit, unit_price=ln.unit_price, price_basis=basis, line_total=ln.line_total))
    q.status = "won"
    db.add(o)
    db.flush()
    audit(db, user, "create", "order", o.id, f"{q.number} teklifinden {o.number} siparişi oluşturuldu")
    db.commit()
    return {"order_id": o.id, "number": o.number}
