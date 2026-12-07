"""Faturalar (kesilen / gelen) ve cari muhasebe: cari hesap ozeti, ekstre, acilis/devir ve cari fisleri.

Muhasebe kurali (cari bakiyesi = borc - alacak, pozitif: cari bize borclu):
  satis faturasi  -> cariye BORC        tahsilat -> cariye ALACAK
  alis faturasi   -> cariye ALACAK      odeme    -> cariye BORC
"""
from __future__ import annotations

import collections
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (Account, Contact, Invoice, InvoiceLine, LedgerEntry, Order, Product, StockMovement, Transaction,
                      User, Warehouse)
from ..security import audit, current_user, level, require
from .core import next_number, peek_number

router = APIRouter(prefix="/api", tags=["faturalar"])

KIND_LABEL = {"sales": "Satış faturası", "purchase": "Alış faturası"}
KIND_PERM = {"sales": "sales", "purchase": "purchasing"}
# Satis faturasinda PDF icin saklanan sevkiyat bilgileri (inv.extra["shipment"])
SHIPMENT_KEYS = ("place_of_loading", "delivery_term", "origin", "gross_weight_kg", "vat_note")
STATUS_LABEL = {"open": "Açık", "partial": "Kısmi ödendi", "paid": "Ödendi", "cancelled": "İptal"}


def _perm(user: User, kind: str, write=False):
    if kind not in KIND_PERM:
        raise HTTPException(404, "Fatura türü bulunamadı")
    need = 2 if write else 1
    if level(user, "finance") < need and level(user, KIND_PERM[kind]) < need:
        raise HTTPException(403, "Bu işlem için yetkiniz yok")


def _date(v, default=None):
    if v in (None, ""):
        return default
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, f"Geçersiz tarih: {v}")


def _num(v, default=0.0):
    if v in (None, ""):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).strip().replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        raise HTTPException(422, f"Geçersiz sayı: {v}")


# ---- hesap ---------------------------------------------------------------------------------------------
def compute(inv: Invoice):
    sub = disc = vat = 0.0
    for ln in inv.lines:
        gross = ln.quantity * ln.unit_price
        net = round(gross * (1 - (ln.discount_percent or 0) / 100), 2)
        ln.net_total = net
        ln.vat_amount = round(net * (ln.vat_rate or 0) / 100, 2)
        sub += net
        disc += round(gross, 2) - net
        vat += ln.vat_amount
    inv.subtotal = round(sub, 2)
    inv.discount_total = round(disc, 2)
    inv.vat_total = round(vat, 2)
    inv.grand_total = round(sub + vat, 2)


UNIT_FACTORS = {("TON", "KG"): 1000, ("KG", "TON"): 0.001, ("KM", "M"): 1000, ("M", "KM"): 0.001}


def to_product_unit(qty: float, line_unit: str, product_unit: str) -> float:
    a, b = (line_unit or "").upper(), (product_unit or "").upper()
    return qty * UNIT_FACTORS.get((a, b), 1)


def post_invoice(db: Session, inv: Invoice, username: str = ""):
    """Faturanin cari ve stok kayitlarini (yeniden) olusturur."""
    for e in db.scalars(select(LedgerEntry).where(LedgerEntry.ref_type == "invoice", LedgerEntry.ref_id == inv.id)):
        db.delete(e)
    for m in db.scalars(select(StockMovement).where(StockMovement.ref_type == "invoice", StockMovement.ref_id == inv.id)):
        db.delete(m)
    db.flush()
    if inv.cancelled:
        return
    entry = LedgerEntry(date=inv.date, due_date=inv.due_date, contact_id=inv.contact_id, currency=inv.currency,
                        ref_type="invoice", ref_id=inv.id, username=username,
                        description=f"{KIND_LABEL[inv.kind]} {inv.number}")
    if inv.kind == "sales":
        entry.debit = inv.grand_total
    else:
        entry.credit = inv.grand_total
    db.add(entry)
    if inv.stock_effect:
        wh = inv.warehouse_id or db.scalar(select(Warehouse.id).where(Warehouse.active).order_by(Warehouse.id))
        if not wh:
            raise HTTPException(422, "Stoğa işlemek için önce bir depo tanımlayın")
        inv.warehouse_id = wh
        sign = -1 if inv.kind == "sales" else 1
        for ln in inv.lines:
            if not ln.product_id or not ln.quantity:
                continue
            p = db.get(Product, ln.product_id)
            qty = to_product_unit(ln.quantity, ln.unit, p.unit if p else ln.unit)
            db.add(StockMovement(date=inv.date, product_id=ln.product_id, warehouse_id=wh, quantity=sign * qty,
                                 kind="sale" if inv.kind == "sales" else "purchase", ref_type="invoice", ref_id=inv.id,
                                 note=f"{KIND_LABEL[inv.kind]} {inv.number}", username=username))


def paid_map(db: Session, ids: list[int] | None = None) -> dict[int, float]:
    stmt = select(Transaction.invoice_id, func.sum(Transaction.amount)).where(Transaction.invoice_id.is_not(None))
    if ids is not None:
        stmt = stmt.where(Transaction.invoice_id.in_(ids or [0]))
    return {iid: float(s or 0) for iid, s in db.execute(stmt.group_by(Transaction.invoice_id))}


def status_of(inv: Invoice, paid: float):
    remaining = round(inv.grand_total - paid, 2)
    if inv.cancelled:
        st = "cancelled"
    elif remaining <= 0.005:
        st = "paid"
    elif paid > 0.005:
        st = "partial"
    else:
        st = "open"
    overdue = st in ("open", "partial") and inv.due_date is not None and inv.due_date < dt.date.today()
    return st, remaining, overdue


def invoice_dict(inv: Invoice, paid: float = 0.0, lines=True, db: Session | None = None):
    st, remaining, overdue = status_of(inv, paid)
    d = {"id": inv.id, "kind": inv.kind, "kind_label": KIND_LABEL[inv.kind], "number": inv.number,
         "date": inv.date.isoformat(), "due_date": inv.due_date.isoformat() if inv.due_date else None,
         "contact_id": inv.contact_id, "contact": inv.contact.company if inv.contact else "", "order_id": inv.order_id,
         "warehouse_id": inv.warehouse_id, "currency": inv.currency, "fx_rate": inv.fx_rate, "payment_term": inv.payment_term,
         "stock_effect": inv.stock_effect, "cancelled": inv.cancelled, "subtotal": inv.subtotal,
         "discount_total": inv.discount_total, "vat_total": inv.vat_total, "grand_total": inv.grand_total,
         "paid": round(paid, 2), "remaining": remaining, "status": st, "status_label": STATUS_LABEL[st], "overdue": overdue,
         "notes": inv.notes, "username": inv.username, "created_at": inv.created_at.isoformat() if inv.created_at else None,
         "shipment": (inv.extra or {}).get("shipment") or {}}
    if lines:
        prods = {}
        if db is not None:
            ids = [ln.product_id for ln in inv.lines if ln.product_id]
            prods = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids or [0])))}
        d["lines"] = [{"id": ln.id, "product_id": ln.product_id,
                       "product": (prods[ln.product_id].name if ln.product_id in prods else ""),
                       "product_code": (prods[ln.product_id].code if ln.product_id in prods else ""),
                       "description": ln.description, "quantity": ln.quantity, "unit": ln.unit,
                       "unit_price": ln.unit_price, "discount_percent": ln.discount_percent, "vat_rate": ln.vat_rate,
                       "net_total": ln.net_total, "vat_amount": ln.vat_amount} for ln in inv.lines]
    return d


# ---- faturalar ----------------------------------------------------------------------------------------
@router.get("/invoices")
def list_invoices(kind: str = "sales", q: str = "", contact_id: int | None = None, status: str = "",
                  date_from: str = "", date_to: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    _perm(user, kind)
    stmt = select(Invoice).where(Invoice.kind == kind)
    if contact_id:
        stmt = stmt.where(Invoice.contact_id == contact_id)
    if date_from:
        stmt = stmt.where(Invoice.date >= _date(date_from))
    if date_to:
        stmt = stmt.where(Invoice.date <= _date(date_to))
    if q:
        like = f"%{q}%"
        stmt = stmt.join(Contact, Contact.id == Invoice.contact_id).where(
            or_(Invoice.number.ilike(like), Contact.company.ilike(like), Invoice.notes.ilike(like)))
    invs = list(db.scalars(stmt.order_by(Invoice.date.desc(), Invoice.id.desc())))
    paid = paid_map(db, [i.id for i in invs])
    items = [invoice_dict(i, paid.get(i.id, 0.0), lines=False) for i in invs]
    if status == "overdue":
        items = [i for i in items if i["overdue"]]
    elif status == "unpaid":
        items = [i for i in items if i["status"] in ("open", "partial")]
    elif status:
        items = [i for i in items if i["status"] in status.split(",")]
    totals = collections.defaultdict(lambda: {"count": 0, "total": 0.0, "vat": 0.0, "remaining": 0.0, "overdue": 0.0})
    for i in items:
        if i["cancelled"]:
            continue
        t = totals[i["currency"]]
        t["count"] += 1
        t["total"] += i["grand_total"]
        t["vat"] += i["vat_total"]
        t["remaining"] += max(i["remaining"], 0)
        if i["overdue"]:
            t["overdue"] += i["remaining"]
    return {"items": items, "totals": {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in totals.items()}}


@router.get("/invoices/next-number")
def invoice_next_number(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"number": peek_number(db, "invoice")}


@router.get("/invoices/{iid}")
def get_invoice(iid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    inv = db.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "Fatura bulunamadı")
    _perm(user, inv.kind)
    d = invoice_dict(inv, paid_map(db, [iid]).get(iid, 0.0), db=db)
    accs = {a.id: a.name for a in db.scalars(select(Account))}
    d["payments"] = [{"id": t.id, "date": t.date.isoformat(), "account": accs.get(t.account_id, ""), "amount": t.amount,
                      "kind": t.kind, "description": t.description}
                     for t in db.scalars(select(Transaction).where(Transaction.invoice_id == iid).order_by(Transaction.date))]
    return d


@router.post("/invoices")
@router.put("/invoices/{iid}")
def save_invoice(data: dict, iid: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    from .operations import record_transaction  # dongusel importu onle

    inv = db.get(Invoice, iid) if iid else Invoice(kind=data.get("kind", "sales"))
    if iid and not inv:
        raise HTTPException(404, "Fatura bulunamadı")
    _perm(user, inv.kind, True)
    if inv.cancelled:
        raise HTTPException(422, "İptal edilmiş fatura düzenlenemez")
    contact = db.get(Contact, int(data.get("contact_id") or 0))
    if not contact:
        raise HTTPException(422, "Cari seçin")
    lines = [x for x in data.get("lines", []) if _num(x.get("quantity")) and (x.get("product_id") or (x.get("description") or "").strip())]
    if not lines:
        raise HTTPException(422, "En az bir fatura satırı girin (ürün veya açıklama ve miktar)")
    number = (data.get("number") or "").strip()
    if not number:
        if inv.kind == "purchase":
            raise HTTPException(422, "Alış faturasında tedarikçinin fatura numarasını girin")
        number = inv.number or next_number(db, "invoice")
    dup = select(Invoice.id).where(Invoice.kind == inv.kind, Invoice.number == number, Invoice.cancelled.is_(False))
    if inv.kind == "purchase":
        dup = dup.where(Invoice.contact_id == contact.id)
    if inv.id:
        dup = dup.where(Invoice.id != inv.id)
    if db.scalar(dup):
        raise HTTPException(409, f"{number} numaralı fatura zaten kayıtlı")
    date = _date(data.get("date"), dt.date.today())
    due = _date(data.get("due_date"))
    if due and due < date:
        raise HTTPException(422, "Vade tarihi fatura tarihinden önce olamaz")
    if inv.id and inv.currency != (data.get("currency") or inv.currency):
        if paid_map(db, [inv.id]).get(inv.id):
            raise HTTPException(422, "Ödemesi olan faturanın para birimi değiştirilemez")

    inv.number = number
    inv.date = date
    inv.due_date = due
    inv.contact_id = contact.id
    inv.currency = (data.get("currency") or contact.default_currency or "EUR").upper()
    inv.fx_rate = _num(data.get("fx_rate"), None)
    inv.payment_term = data.get("payment_term") or ""
    inv.stock_effect = bool(data.get("stock_effect"))
    inv.warehouse_id = data.get("warehouse_id") or None
    inv.notes = data.get("notes") or ""
    if "shipment" in data:
        ship = {k: str(v).strip() for k, v in (data.get("shipment") or {}).items() if k in SHIPMENT_KEYS and v not in (None, "")}
        inv.extra = {**(inv.extra or {}), "shipment": ship}
    if not inv.id:
        inv.username = user.display_username
        inv.order_id = data.get("order_id") or None
    inv.lines.clear()
    db.add(inv)
    db.flush()
    for i, x in enumerate(lines):
        inv.lines.append(InvoiceLine(
            sort=i, product_id=x.get("product_id") or None, description=(x.get("description") or "").strip(),
            quantity=_num(x.get("quantity")), unit=(x.get("unit") or "ADET").upper(), unit_price=_num(x.get("unit_price")),
            discount_percent=_num(x.get("discount_percent")), vat_rate=_num(x.get("vat_rate"))))
    db.flush()
    compute(inv)
    post_invoice(db, inv, user.display_username)

    pay = data.get("payment") or {}
    if pay.get("account_id") and _num(pay.get("amount")) > 0:
        acc = db.get(Account, int(pay["account_id"]))
        if not acc:
            raise HTTPException(422, "Ödeme hesabı bulunamadı")
        if acc.currency != inv.currency:
            raise HTTPException(422, f"Ödeme hesabının para birimi ({acc.currency}) faturayla ({inv.currency}) aynı olmalı")
        record_transaction(db, user, "collection" if inv.kind == "sales" else "payment", acc, contact.id,
                           _num(pay["amount"]), _date(pay.get("date"), date),
                           pay.get("description") or f"{inv.number} {'tahsilatı' if inv.kind == 'sales' else 'ödemesi'}", inv.id)
    audit(db, user, "update" if iid else "create", "invoice", inv.id,
          f"{KIND_LABEL[inv.kind]} {inv.number} · {contact.company} · {inv.grand_total} {inv.currency}")
    db.commit()
    return get_invoice(inv.id, db, user)


@router.post("/invoices/{iid}/cancel")
def cancel_invoice(iid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    inv = db.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "Fatura bulunamadı")
    _perm(user, inv.kind, True)
    if paid_map(db, [iid]).get(iid):
        raise HTTPException(422, "Bu faturaya bağlı ödemeler var. Önce ödemeleri silin.")
    inv.cancelled = True
    post_invoice(db, inv, user.display_username)
    audit(db, user, "statusChange", "invoice", inv.id, f"{inv.number}: İptal")
    db.commit()
    return get_invoice(iid, db, user)


@router.delete("/invoices/{iid}")
def delete_invoice(iid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    inv = db.get(Invoice, iid)
    if not inv:
        return {"ok": True}
    _perm(user, inv.kind, True)
    if paid_map(db, [iid]).get(iid):
        raise HTTPException(422, "Bu faturaya bağlı ödemeler var. Önce ödemeleri silin.")
    inv.cancelled = True
    post_invoice(db, inv)
    if inv.order_id:
        o = db.get(Order, inv.order_id)
        if o and o.status == "invoiced":
            o.status = "delivered" if o.kind == "sales" else "received"
    audit(db, user, "delete", "invoice", iid, f"{KIND_LABEL[inv.kind]} {inv.number} silindi")
    db.delete(inv)
    db.commit()
    return {"ok": True}


# ---- urun arama (fatura satirlari icin, tum stok kartlari) -------------------------------------------
MODULE_LABEL = {"copper": "Bakır", "raw": "Hammadde", "trade": "Al-Sat", "granule": "Granül", "general": "Stok kartı",
                "cable": "Kablo"}


@router.get("/products/search")
def product_search(q: str = "", limit: int = 30, db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(Product).where(Product.active)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.code.ilike(like), Product.category.ilike(like)))
    rows = db.scalars(stmt.order_by(Product.name).limit(min(limit, 200)))
    return [{"id": p.id, "code": p.code, "name": p.name, "unit": (p.unit or "").upper(), "module": p.module,
             "module_label": MODULE_LABEL.get(p.module, p.module), "price": p.price_per_kg, "currency": p.currency}
            for p in rows]


# ---- cari muhasebe ------------------------------------------------------------------------------------
@router.get("/finance/contacts-summary")
def contacts_summary(q: str = "", only_open: bool = False, db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    """Cari hesap listesi: para birimi bazinda borc, alacak, bakiye ve vadesi gecmis tutar."""
    rows = db.execute(select(LedgerEntry.contact_id, LedgerEntry.currency, func.sum(LedgerEntry.debit),
                             func.sum(LedgerEntry.credit), func.max(LedgerEntry.date))
                      .group_by(LedgerEntry.contact_id, LedgerEntry.currency)).all()
    per = collections.defaultdict(list)
    last = {}
    for cid, cur, deb, cre, mx in rows:
        per[cid].append({"currency": cur, "debit": round(deb or 0, 2), "credit": round(cre or 0, 2),
                         "balance": round((deb or 0) - (cre or 0), 2)})
        last[cid] = max(last.get(cid) or mx, mx)
    # vadesi gecmis: acik faturalarin kalan tutari
    invs = list(db.scalars(select(Invoice).where(Invoice.cancelled.is_(False), Invoice.due_date < dt.date.today())))
    paid = paid_map(db, [i.id for i in invs])
    overdue = collections.defaultdict(lambda: collections.defaultdict(float))
    for i in invs:
        rem = i.grand_total - paid.get(i.id, 0)
        if rem > 0.005:
            overdue[i.contact_id][i.currency] += rem if i.kind == "sales" else -rem
    stmt = select(Contact).where(Contact.active)
    if q:
        stmt = stmt.where(or_(Contact.company.ilike(f"%{q}%"), Contact.code.ilike(f"%{q}%")))
    out = []
    for c in db.scalars(stmt.order_by(Contact.company)):
        bals = per.get(c.id, [])
        if only_open and not any(abs(b["balance"]) > 0.004 for b in bals):
            continue
        if not bals and not q:  # hareketsiz cariler listeyi kalabaliklastirmasin; aramada gorunurler
            continue
        for b in bals:
            b["overdue"] = round(overdue.get(c.id, {}).get(b["currency"], 0), 2)
        out.append({"contact_id": c.id, "company": c.company, "code": c.code, "type": c.type,
                    "balances": sorted(bals, key=lambda b: b["currency"]),
                    "last_date": last[c.id].isoformat() if c.id in last and last[c.id] else None})
    return out


def _ensure_contact(db, cid):
    c = db.get(Contact, cid)
    if not c:
        raise HTTPException(404, "Cari bulunamadı")
    return c


@router.get("/finance/statement/{contact_id}")
def statement(contact_id: int, currency: str = "", date_from: str = "", date_to: str = "",
              db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    """Cari ekstre: devir bakiyesi + donem hareketleri + yuruyen bakiye (para birimi bazinda)."""
    c = _ensure_contact(db, contact_id)
    d1, d2 = _date(date_from), _date(date_to)
    stmt = select(LedgerEntry).where(LedgerEntry.contact_id == contact_id)
    if currency:
        stmt = stmt.where(LedgerEntry.currency == currency)
    entries = list(db.scalars(stmt.order_by(LedgerEntry.date, LedgerEntry.id)))
    inv_ids = [e.ref_id for e in entries if e.ref_type == "invoice"]
    tx_ids = [e.ref_id for e in entries if e.ref_type == "tx"]
    invs = {i.id: i for i in db.scalars(select(Invoice).where(Invoice.id.in_(inv_ids or [0])))}
    txs = {t.id: t for t in db.scalars(select(Transaction).where(Transaction.id.in_(tx_ids or [0])))}
    accs = {a.id: a.name for a in db.scalars(select(Account))}
    REF = {"invoice": "Fatura", "tx": "Kasa/Banka", "order": "Sipariş", "manual": "Cari fiş", "opening": "Açılış"}
    opening = collections.defaultdict(float)
    bal = collections.defaultdict(float)
    rows = []
    totals = collections.defaultdict(lambda: {"debit": 0.0, "credit": 0.0})
    for e in entries:
        if d1 and e.date < d1:
            opening[e.currency] += e.debit - e.credit
            bal[e.currency] += e.debit - e.credit
            continue
        if d2 and e.date > d2:
            continue
        bal[e.currency] += e.debit - e.credit
        totals[e.currency]["debit"] += e.debit
        totals[e.currency]["credit"] += e.credit
        doc = ""
        if e.ref_type == "invoice" and e.ref_id in invs:
            doc = invs[e.ref_id].number
        elif e.ref_type == "tx" and e.ref_id in txs:
            doc = accs.get(txs[e.ref_id].account_id, "")
        rows.append({"id": e.id, "date": e.date.isoformat(), "due_date": e.due_date.isoformat() if e.due_date else None,
                     "currency": e.currency, "debit": round(e.debit, 2), "credit": round(e.credit, 2),
                     "balance": round(bal[e.currency], 2), "description": e.description, "ref_type": e.ref_type,
                     "ref_label": REF.get(e.ref_type, e.ref_type), "ref_id": e.ref_id, "doc": doc,
                     "deletable": e.ref_type in ("manual", "opening")})
    currencies = sorted(set(list(bal.keys()) + list(opening.keys())))
    return {"contact": {"id": c.id, "company": c.company, "code": c.code, "address": c.address, "city": c.city,
                        "country": c.country, "tax_no": c.tax_no, "vat_no": c.vat_no},
            "rows": rows,
            "summary": [{"currency": cur, "opening": round(opening.get(cur, 0), 2),
                         "debit": round(totals[cur]["debit"], 2), "credit": round(totals[cur]["credit"], 2),
                         "closing": round(bal.get(cur, 0), 2)} for cur in currencies]}


@router.post("/finance/ledger-entries")
def add_ledger_entry(data: dict, db: Session = Depends(get_db), user: User = Depends(require("finance", True))):
    """Elle cari kaydi: acilis/devir bakiyesi veya cari fis (borc ya da alacak dekontu)."""
    c = _ensure_contact(db, int(data.get("contact_id") or 0))
    debit, credit = abs(_num(data.get("debit"))), abs(_num(data.get("credit")))
    if (debit > 0) == (credit > 0):
        raise HTTPException(422, "Borç veya alacak tutarından yalnızca birini girin")
    kind = "opening" if data.get("kind") == "opening" else "manual"
    cur = (data.get("currency") or c.default_currency or "EUR").upper()
    e = LedgerEntry(date=_date(data.get("date"), dt.date.today()), due_date=_date(data.get("due_date")), contact_id=c.id,
                    currency=cur, debit=debit, credit=credit, ref_type=kind, username=user.display_username,
                    description=(data.get("description") or ("Açılış / devir bakiyesi" if kind == "opening" else "Cari fiş")).strip())
    db.add(e)
    db.flush()
    audit(db, user, "create", "ledger", e.id, f"{c.company}: {e.description} {debit or -credit} {cur}")
    db.commit()
    return {"id": e.id}


@router.delete("/finance/ledger-entries/{eid}")
def delete_ledger_entry(eid: int, db: Session = Depends(get_db), user: User = Depends(require("finance", True))):
    e = db.get(LedgerEntry, eid)
    if not e:
        return {"ok": True}
    if e.ref_type not in ("manual", "opening"):
        raise HTTPException(422, "Bu kayıt bir faturaya veya kasa/banka hareketine bağlı; oradan silin")
    audit(db, user, "delete", "ledger", eid, e.description)
    db.delete(e)
    db.commit()
    return {"ok": True}


@router.get("/finance/open-invoices/{contact_id}")
def open_invoices(contact_id: int, currency: str = "", db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    """Tahsilat/odeme ekraninda eslestirme icin carinin acik faturalari."""
    stmt = select(Invoice).where(Invoice.contact_id == contact_id, Invoice.cancelled.is_(False))
    if currency:
        stmt = stmt.where(Invoice.currency == currency)
    invs = list(db.scalars(stmt.order_by(Invoice.due_date.is_(None), Invoice.due_date, Invoice.date)))
    paid = paid_map(db, [i.id for i in invs])
    out = [invoice_dict(i, paid.get(i.id, 0.0), lines=False) for i in invs]
    return [i for i in out if i["status"] in ("open", "partial")]
