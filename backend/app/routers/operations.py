"""Receteler, siparisler (satis/satin alma), sevk/mal kabul, stok, finans ve ana ekran."""
from __future__ import annotations

import collections
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (Account, Contact, LedgerEntry, Order, OrderLine, Product, Quote, RecipeItem, StockMovement,
                      Transaction, User, Warehouse)
from ..security import audit, current_user, level, require
from .core import get_setting, next_number
from .quotes import convert, current_rates, recipe_cost_per_kg

router = APIRouter(prefix="/api", tags=["islemler"])


# ---- Receteler (granul) -----------------------------------------------------------------------------
def recipe_dict(p: Product, rates: dict, currency="EUR"):
    try:
        cost = recipe_cost_per_kg(p, currency, rates)
    except HTTPException:
        cost = None
    return {"id": p.id, "name": p.name, "code": p.code, "spec": p.spec, "shore": p.shore, "density": p.density,
            "wastage_percent": p.wastage_percent, "extra_cost_per_kg": p.extra_cost_per_kg,
            "extra_cost_currency": p.extra_cost_currency, "notes": p.notes, "properties": (p.extra or {}).get("properties", []),
            "items": [{"raw_id": i.raw_id, "raw_name": i.raw.name, "amount_kg": i.amount_kg,
                       "price_per_kg": i.raw.price_per_kg, "currency": i.raw.currency} for i in p.recipe_items],
            "total_kg": sum(i.amount_kg for i in p.recipe_items),
            "cost_per_kg": None if cost is None else round(cost, 4), "cost_currency": currency}


@router.get("/recipes")
def list_recipes(currency: str = "EUR", q: str = "", db: Session = Depends(get_db), user: User = Depends(require("trade"))):
    rates = current_rates(db)
    stmt = select(Product).where(Product.module == "granule").order_by(Product.name)
    items = [recipe_dict(p, rates, currency) for p in db.scalars(stmt)]
    if q:
        items = [i for i in items if q.lower() in (i["name"] + " " + i["spec"] + " " + " ".join(i["properties"])).lower()]
    return items


@router.post("/recipes")
@router.put("/recipes/{rid}")
def save_recipe(data: dict, rid: int | None = None, db: Session = Depends(get_db), user: User = Depends(require("trade", True))):
    p = db.get(Product, rid) if rid else Product(module="granule")
    if rid and (not p or p.module != "granule"):
        raise HTTPException(404, "Reçete bulunamadı")
    if not (data.get("name") or "").strip():
        raise HTTPException(422, "Reçete adı zorunlu")
    items = [i for i in data.get("items", []) if i.get("raw_id")]
    if not items:
        raise HTTPException(422, "En az bir hammadde ekleyin")
    for k in ("name", "code", "spec", "notes", "extra_cost_currency"):
        if k in data:
            setattr(p, k, data[k] or "")
    for k in ("shore", "density", "wastage_percent", "extra_cost_per_kg"):
        if k in data:
            v = data[k]
            setattr(p, k, None if v in ("", None) and k in ("shore", "density") else float(v or 0))
    p.unit = "kg"
    p.extra = {**(p.extra or {}), "properties": data.get("properties", [])}
    p.recipe_items.clear()
    db.add(p)
    db.flush()
    for n, i in enumerate(items):
        p.recipe_items.append(RecipeItem(raw_id=int(i["raw_id"]), amount_kg=float(i.get("amount_kg") or 0), sort=n))
    db.flush()
    audit(db, user, "update" if rid else "create", "recipe", p.id, p.name)
    db.commit()
    db.refresh(p)
    return recipe_dict(p, current_rates(db))


@router.delete("/recipes/{rid}")
def delete_recipe(rid: int, db: Session = Depends(get_db), user: User = Depends(require("trade", True))):
    p = db.get(Product, rid)
    if p and p.module == "granule":
        audit(db, user, "delete", "recipe", rid, p.name)
        db.delete(p)
        db.commit()
    return {"ok": True}


# ---- Siparisler ---------------------------------------------------------------------------------------
KIND_PERM = {"sales": "sales", "purchase": "purchasing"}
ORDER_STATUS = {"open": "Açık", "delivered": "Sevk Edildi", "received": "Teslim Alındı", "invoiced": "Faturalandı",
                "cancelled": "İptal"}


def order_dict(o: Order, lines=True):
    d = {"id": o.id, "kind": o.kind, "number": o.number, "date": o.date.isoformat(), "status": o.status,
         "status_label": ORDER_STATUS.get(o.status, o.status), "contact_id": o.contact_id,
         "contact": o.contact.company if o.contact else "", "quote_id": o.quote_id, "warehouse_id": o.warehouse_id,
         "currency": o.currency, "vat_mode": o.vat_mode, "vat_rate": o.vat_rate, "subtotal": o.subtotal,
         "vat_total": o.vat_total, "grand_total": o.grand_total, "notes": o.notes}
    if lines:
        d["lines"] = [{"id": x.id, "product_id": x.product_id, "description": x.description, "quantity": x.quantity,
                       "unit": x.unit, "unit_price": x.unit_price, "price_basis": x.price_basis,
                       "line_total": x.line_total, "delivered": x.delivered} for x in o.lines]
    return d


def _order_perm(user, kind, write=False):
    perm = KIND_PERM.get(kind)
    if not perm:
        raise HTTPException(404, "Sipariş türü bulunamadı")
    if level(user, perm) < (2 if write else 1):
        raise HTTPException(403, "Bu işlem için yetkiniz yok")


@router.get("/orders")
def list_orders(kind: str = "sales", status: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    _order_perm(user, kind)
    stmt = select(Order).where(Order.kind == kind)
    if status:
        stmt = stmt.where(Order.status.in_(status.split(",")))
    return [order_dict(o, lines=False) for o in db.scalars(stmt.order_by(Order.date.desc(), Order.id.desc()))]


@router.get("/orders/{oid}")
def get_order(oid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    o = db.get(Order, oid)
    if not o:
        raise HTTPException(404, "Sipariş bulunamadı")
    _order_perm(user, o.kind)
    return order_dict(o)


@router.post("/orders")
@router.put("/orders/{oid}")
def save_order(data: dict, oid: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    o = db.get(Order, oid) if oid else Order(kind=data.get("kind", "sales"))
    if oid and not o:
        raise HTTPException(404, "Sipariş bulunamadı")
    _order_perm(user, o.kind, True)
    if o.id and o.status != "open":
        raise HTTPException(422, "Yalnızca açık siparişler düzenlenebilir")
    lines = [x for x in data.get("lines", []) if float(x.get("quantity") or 0) > 0]
    if not lines:
        raise HTTPException(422, "En az bir satır ekleyin")
    if not data.get("contact_id"):
        raise HTTPException(422, "Cari seçin")
    if not o.id:
        o.number = next_number(db, "order" if o.kind == "sales" else "purchase")
    o.date = dt.date.fromisoformat(data.get("date") or dt.date.today().isoformat())
    o.contact_id = int(data["contact_id"])
    o.warehouse_id = data.get("warehouse_id") or None
    o.currency = data.get("currency", "EUR")
    o.vat_mode = data.get("vat_mode", "exportExempt")
    o.vat_rate = float(data.get("vat_rate", 20))
    o.notes = data.get("notes", "")
    o.lines.clear()
    db.add(o)
    db.flush()
    sub = 0.0
    for i, x in enumerate(lines):
        basis = float(x.get("price_basis") or (1000 if (x.get("unit") or "KG").upper() == "KG" else 1))
        qty, price = float(x["quantity"]), float(x.get("unit_price") or 0)
        total = round(qty / basis * price, 2)
        sub += total
        o.lines.append(OrderLine(sort=i, product_id=x.get("product_id") or None, description=x.get("description", ""),
                                 quantity=qty, unit=x.get("unit") or "KG", unit_price=price, price_basis=basis,
                                 line_total=total))
    o.subtotal = round(sub, 2)
    o.vat_total = round(sub * o.vat_rate / 100, 2) if o.vat_mode == "domestic" else 0.0
    o.grand_total = round(o.subtotal + o.vat_total, 2)
    audit(db, user, "update" if oid else "create", "order", o.id, f"{o.number} siparişi kaydedildi")
    db.commit()
    return order_dict(o)


@router.post("/orders/{oid}/fulfil")
def fulfil(oid: int, data: dict | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Satis: sevk et (stoktan dus). Satin alma: teslim al (stoga ekle)."""
    o = db.get(Order, oid)
    if not o:
        raise HTTPException(404, "Sipariş bulunamadı")
    _order_perm(user, o.kind, True)
    if level(user, "stock") < 2:
        raise HTTPException(403, "Stok hareketi yetkiniz yok")
    if o.status != "open":
        raise HTTPException(422, "Sipariş açık değil")
    wh = (data or {}).get("warehouse_id") or o.warehouse_id
    if not wh:
        wh = db.scalar(select(Warehouse.id).where(Warehouse.active).order_by(Warehouse.id))
    if not wh:
        raise HTTPException(422, "Önce bir depo tanımlayın")
    sign = -1 if o.kind == "sales" else 1
    for ln in o.lines:
        remaining = ln.quantity - ln.delivered
        if ln.product_id and remaining > 0:
            db.add(StockMovement(product_id=ln.product_id, warehouse_id=wh, quantity=sign * remaining,
                                 kind="sale" if o.kind == "sales" else "purchase", ref_type="order", ref_id=o.id,
                                 note=o.number, username=user.display_username))
        ln.delivered = ln.quantity
    o.warehouse_id = wh
    o.status = "delivered" if o.kind == "sales" else "received"
    audit(db, user, "statusChange", "order", o.id, f"{o.number}: {ORDER_STATUS[o.status]}")
    db.commit()
    return order_dict(o)


@router.post("/orders/{oid}/invoice")
def invoice(oid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Faturalandir: cari hesaba borc (satis) / alacak (satin alma) kaydi."""
    o = db.get(Order, oid)
    if not o:
        raise HTTPException(404, "Sipariş bulunamadı")
    _order_perm(user, o.kind, True)
    if o.status not in ("open", "delivered", "received"):
        raise HTTPException(422, "Bu sipariş faturalandırılamaz")
    if o.kind == "sales":
        db.add(LedgerEntry(contact_id=o.contact_id, currency=o.currency, debit=o.grand_total, ref_type="order",
                           ref_id=o.id, description=f"{o.number} satış faturası"))
    else:
        db.add(LedgerEntry(contact_id=o.contact_id, currency=o.currency, credit=o.grand_total, ref_type="order",
                           ref_id=o.id, description=f"{o.number} alış faturası"))
    o.status = "invoiced"
    audit(db, user, "statusChange", "order", o.id, f"{o.number}: Faturalandı")
    db.commit()
    return order_dict(o)


@router.post("/orders/{oid}/cancel")
def cancel(oid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    o = db.get(Order, oid)
    if not o:
        raise HTTPException(404, "Sipariş bulunamadı")
    _order_perm(user, o.kind, True)
    if o.status != "open":
        raise HTTPException(422, "Yalnızca açık siparişler iptal edilebilir")
    o.status = "cancelled"
    audit(db, user, "statusChange", "order", o.id, f"{o.number}: İptal")
    db.commit()
    return order_dict(o)


# ---- Stok ---------------------------------------------------------------------------------------------
@router.get("/stock/levels")
def stock_levels(db: Session = Depends(get_db), user: User = Depends(require("stock"))):
    rows = db.execute(select(StockMovement.product_id, StockMovement.warehouse_id, func.sum(StockMovement.quantity))
                      .group_by(StockMovement.product_id, StockMovement.warehouse_id)).all()
    by_product = collections.defaultdict(dict)
    for pid, wid, qty in rows:
        by_product[pid][wid] = qty
    whs = {w.id: w.name for w in db.scalars(select(Warehouse))}
    out = []
    for p in db.scalars(select(Product).where(Product.active).order_by(Product.module, Product.name)):
        per = by_product.get(p.id, {})
        total = sum(per.values())
        if not per and not p.min_stock:
            continue
        out.append({"product_id": p.id, "name": p.name, "code": p.code, "module": p.module, "unit": p.unit,
                    "total": round(total, 3), "min_stock": p.min_stock, "low": bool(p.min_stock and total < p.min_stock),
                    "warehouses": {whs.get(w, str(w)): round(q, 3) for w, q in per.items()}})
    return out


@router.get("/stock/movements")
def movements(product_id: int | None = None, limit: int = 500, db: Session = Depends(get_db), user: User = Depends(require("stock"))):
    stmt = select(StockMovement).order_by(StockMovement.id.desc()).limit(min(limit, 5000))
    if product_id:
        stmt = stmt.where(StockMovement.product_id == product_id)
    prods = {p.id: p.name for p in db.scalars(select(Product))}
    whs = {w.id: w.name for w in db.scalars(select(Warehouse))}
    return [{"id": m.id, "date": m.date.isoformat(), "product_id": m.product_id, "product": prods.get(m.product_id, ""),
             "warehouse": whs.get(m.warehouse_id, ""), "quantity": m.quantity, "kind": m.kind, "note": m.note,
             "username": m.username} for m in db.scalars(stmt)]


@router.post("/stock/movements")
def add_movement(data: dict, db: Session = Depends(get_db), user: User = Depends(require("stock", True))):
    kind = data.get("kind", "in")
    qty = abs(float(data.get("quantity") or 0))
    if qty <= 0:
        raise HTTPException(422, "Miktar girin")
    if not data.get("product_id") or not data.get("warehouse_id"):
        raise HTTPException(422, "Ürün ve depo seçin")
    if kind == "transfer":
        if not data.get("to_warehouse_id"):
            raise HTTPException(422, "Hedef depo seçin")
        db.add(StockMovement(product_id=data["product_id"], warehouse_id=data["warehouse_id"], quantity=-qty, kind="transfer",
                             note=data.get("note", ""), username=user.display_username))
        db.add(StockMovement(product_id=data["product_id"], warehouse_id=data["to_warehouse_id"], quantity=qty, kind="transfer",
                             note=data.get("note", ""), username=user.display_username))
    else:
        sign = -1 if kind == "out" else 1
        if kind == "adjust":
            sign = 1 if float(data.get("quantity")) >= 0 else -1
        db.add(StockMovement(product_id=data["product_id"], warehouse_id=data["warehouse_id"], quantity=sign * qty,
                             kind=kind, note=data.get("note", ""), username=user.display_username,
                             date=dt.date.fromisoformat(data.get("date") or dt.date.today().isoformat())))
    audit(db, user, "create", "stock", data["product_id"], f"Stok hareketi: {kind} {qty}")
    db.commit()
    return {"ok": True}


# ---- Finans -------------------------------------------------------------------------------------------
TX_KINDS = {"collection": "Tahsilat", "payment": "Ödeme", "income": "Gelir", "expense": "Gider"}


@router.get("/finance/transactions")
def transactions(account_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    stmt = select(Transaction).order_by(Transaction.date.desc(), Transaction.id.desc()).limit(2000)
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
    accs = {a.id: a for a in db.scalars(select(Account))}
    cons = {c.id: c.company for c in db.scalars(select(Contact))}
    return [{"id": t.id, "date": t.date.isoformat(), "account": accs[t.account_id].name if t.account_id in accs else "",
             "currency": accs[t.account_id].currency if t.account_id in accs else "", "contact": cons.get(t.contact_id, ""),
             "kind": t.kind, "kind_label": TX_KINDS.get(t.kind, t.kind), "amount": t.amount, "description": t.description,
             "username": t.username} for t in db.scalars(stmt)]


@router.post("/finance/transactions")
def add_transaction(data: dict, db: Session = Depends(get_db), user: User = Depends(require("finance", True))):
    kind = data.get("kind")
    if kind not in TX_KINDS:
        raise HTTPException(422, "İşlem türü seçin")
    acc = db.get(Account, data.get("account_id") or 0)
    if not acc:
        raise HTTPException(422, "Kasa/banka hesabı seçin")
    amount = abs(float(data.get("amount") or 0))
    if amount <= 0:
        raise HTTPException(422, "Tutar girin")
    if kind in ("collection", "payment") and not data.get("contact_id"):
        raise HTTPException(422, "Tahsilat ve ödemede cari seçilmeli")
    date = dt.date.fromisoformat(data.get("date") or dt.date.today().isoformat())
    t = Transaction(date=date, account_id=acc.id, contact_id=data.get("contact_id") or None, kind=kind, amount=amount,
                    description=data.get("description", ""), username=user.display_username)
    db.add(t)
    db.flush()
    if kind == "collection":
        db.add(LedgerEntry(date=date, contact_id=t.contact_id, currency=acc.currency, credit=amount, ref_type="tx", ref_id=t.id,
                           description=t.description or "Tahsilat"))
    elif kind == "payment":
        db.add(LedgerEntry(date=date, contact_id=t.contact_id, currency=acc.currency, debit=amount, ref_type="tx", ref_id=t.id,
                           description=t.description or "Ödeme"))
    audit(db, user, "create", "transaction", t.id, f"{TX_KINDS[kind]} {amount} {acc.currency}")
    db.commit()
    return {"id": t.id}


def account_balances(db: Session):
    sums = collections.defaultdict(float)
    for t in db.scalars(select(Transaction)):
        sums[t.account_id] += t.amount if t.kind in ("collection", "income") else -t.amount
    return [{"id": a.id, "name": a.name, "kind": a.kind, "currency": a.currency,
             "balance": round(a.opening_balance + sums.get(a.id, 0), 2)} for a in db.scalars(select(Account).order_by(Account.name))]


@router.get("/finance/accounts/balances")
def balances(db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    return account_balances(db)


def contact_balances(db: Session):
    rows = db.execute(select(LedgerEntry.contact_id, LedgerEntry.currency, func.sum(LedgerEntry.debit - LedgerEntry.credit))
                      .group_by(LedgerEntry.contact_id, LedgerEntry.currency)).all()
    cons = {c.id: c for c in db.scalars(select(Contact))}
    return [{"contact_id": cid, "company": cons[cid].company if cid in cons else "", "currency": cur, "balance": round(bal, 2)}
            for cid, cur, bal in rows if abs(bal) > 0.004]


@router.get("/finance/contact-balances")
def contact_bal(db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    return sorted(contact_balances(db), key=lambda x: -abs(x["balance"]))


@router.get("/finance/ledger/{contact_id}")
def ledger(contact_id: int, db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    rows = db.scalars(select(LedgerEntry).where(LedgerEntry.contact_id == contact_id).order_by(LedgerEntry.date, LedgerEntry.id))
    bal = collections.defaultdict(float)
    out = []
    for e in rows:
        bal[e.currency] += e.debit - e.credit
        out.append({"date": e.date.isoformat(), "currency": e.currency, "debit": e.debit, "credit": e.credit,
                    "balance": round(bal[e.currency], 2), "description": e.description})
    return out


# ---- Ana ekran ----------------------------------------------------------------------------------------
@router.get("/dashboard")
def dashboard(currency: str = "EUR", month: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    rates = current_rates(db)
    stmt = select(Quote)
    if month:  # YYYY-MM
        y, m = map(int, month.split("-"))
        start = dt.date(y, m, 1)
        end = dt.date(y + (m == 12), m % 12 + 1, 1)
        stmt = stmt.where(Quote.date >= start, Quote.date < end)
    quotes = list(db.scalars(stmt))

    def conv(q):
        try:
            return convert(q.subtotal, q.currency, currency, rates)
        except HTTPException:
            return 0.0
    stats = {"total": 0.0, "count": 0, "won": 0.0, "won_count": 0, "pending_count": 0, "lost_count": 0,
             "trade_profit": 0.0, "trade_won": 0.0, "trade_won_count": 0}
    by_module = collections.defaultdict(float)
    for q in quotes:
        v = conv(q)
        stats["total"] += v
        stats["count"] += 1
        by_module[q.module] += v
        if q.status == "won":
            stats["won"] += v
            stats["won_count"] += 1
            if q.module == "trade":
                stats["trade_profit"] += convert(q.subtotal - q.cost_total, q.currency, currency, rates) if q.currency else 0
                stats["trade_won"] += v
                stats["trade_won_count"] += 1
        elif q.status == "lost":
            stats["lost_count"] += 1
        else:
            stats["pending_count"] += 1
    recent = [{"id": q.id, "number": q.number, "module": q.module, "customer": (q.customer or {}).get("company", ""),
               "status": q.status, "total": q.subtotal, "currency": q.currency, "vat_mode": q.vat_mode}
              for q in sorted(quotes, key=lambda x: (x.date, x.id), reverse=True)[:12]]
    out = {"currency": currency, "stats": {k: round(v, 2) if isinstance(v, float) else v for k, v in stats.items()},
           "by_module": dict(by_module), "recent": recent, "lme": get_setting(db, "lme"), "rates": rates}
    if level(user, "stock") >= 1:
        out["low_stock"] = [x for x in stock_levels(db, user) if x["low"]][:10]
    if level(user, "finance") >= 1:
        out["accounts"] = account_balances(db)
        cb = contact_balances(db)
        out["receivable"] = round(sum(convert(x["balance"], x["currency"], currency, rates) for x in cb if x["balance"] > 0), 2)
        out["payable"] = round(-sum(convert(x["balance"], x["currency"], currency, rates) for x in cb if x["balance"] < 0), 2)
    if level(user, "sales") >= 1:
        out["open_orders"] = db.scalar(select(func.count()).select_from(Order).where(Order.kind == "sales", Order.status == "open"))
    return out
