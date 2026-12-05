"""Kasa ve banka hesaplari: hesap ekstresi, toplu hareket girisi (banka dokumunden) ve virman."""
from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, Contact, Invoice, Transaction, User
from ..security import audit, require
from .operations import TX_KINDS, record_transaction, tx_sign, validate_tx

router = APIRouter(prefix="/api/finance", tags=["kasa-banka"])


def _acc(db: Session, aid) -> Account:
    a = db.get(Account, int(aid or 0))
    if not a:
        raise HTTPException(404, "Kasa/banka hesabı bulunamadı")
    return a


def _d(v):
    return dt.date.fromisoformat(str(v)[:10]) if v else None


@router.get("/accounts/{aid}/statement")
def account_statement(aid: int, date_from: str = "", date_to: str = "", q: str = "",
                      db: Session = Depends(get_db), user: User = Depends(require("finance"))):
    a = _acc(db, aid)
    d1, d2 = _d(date_from), _d(date_to)
    txs = list(db.scalars(select(Transaction).where(Transaction.account_id == a.id).order_by(Transaction.date, Transaction.id)))
    cons = {c.id: c.company for c in db.scalars(select(Contact))}
    invs = {i.id: i.number for i in db.scalars(select(Invoice).where(Invoice.id.in_([t.invoice_id for t in txs if t.invoice_id] or [0])))}
    groups = [t.transfer_group for t in txs if t.transfer_group]
    accs = {x.id: x.name for x in db.scalars(select(Account))}
    counter = {}
    if groups:
        for t in db.scalars(select(Transaction).where(Transaction.transfer_group.in_(groups), Transaction.account_id != a.id)):
            counter[t.transfer_group] = accs.get(t.account_id, "")
    opening = a.opening_balance or 0.0
    bal = opening
    rows, tin, tout = [], 0.0, 0.0
    ql = q.lower().strip()
    for t in txs:
        signed = tx_sign(t.kind) * t.amount
        if d1 and t.date < d1:
            opening += signed
            bal += signed
            continue
        if d2 and t.date > d2:
            continue
        bal += signed
        row = {"id": t.id, "date": t.date.isoformat(), "kind": t.kind, "kind_label": TX_KINDS.get(t.kind, t.kind),
               "contact_id": t.contact_id, "contact": cons.get(t.contact_id, ""), "invoice_id": t.invoice_id,
               "invoice": invs.get(t.invoice_id, ""), "category": t.category, "ref_no": t.ref_no, "description": t.description,
               "counter_account": counter.get(t.transfer_group, "") if t.transfer_group else "",
               "in": round(t.amount, 2) if signed > 0 else 0, "out": round(t.amount, 2) if signed < 0 else 0,
               "balance": round(bal, 2), "username": t.username}
        if ql and ql not in " ".join(str(row[k]) for k in ("contact", "invoice", "category", "ref_no", "description", "counter_account")).lower():
            continue
        tin += row["in"]
        tout += row["out"]
        rows.append(row)
    return {"account": {"id": a.id, "name": a.name, "kind": a.kind, "currency": a.currency, "bank_name": a.bank_name,
                        "branch": a.branch, "account_no": a.account_no, "iban": a.iban, "swift": a.swift,
                        "opening_balance": a.opening_balance, "opening_date": a.opening_date.isoformat() if a.opening_date else None,
                        "show_on_documents": a.show_on_documents, "active": a.active, "notes": a.notes},
            "opening": round(opening, 2), "total_in": round(tin, 2), "total_out": round(tout, 2),
            "closing": round(bal, 2), "rows": rows}


@router.post("/accounts/{aid}/bulk")
def bulk_entry(aid: int, data: dict, db: Session = Depends(get_db), user: User = Depends(require("finance", True))):
    """Banka dokumunden toplu giris. Satirlardan biri hataliysa hicbiri kaydedilmez; hata satir numarasiyla doner."""
    a = _acc(db, aid)
    rows = [r for r in data.get("rows", []) if r.get("amount") not in (None, "", 0)]
    if not rows:
        raise HTTPException(422, "Kaydedilecek satır yok")
    ready = []
    for n, r in enumerate(rows, 1):
        try:
            ready.append(validate_tx(db, r, a))
        except HTTPException as e:
            raise HTTPException(e.status_code, f"{n}. satır: {e.detail}")
    for v in ready:
        record_transaction(db, user, v["kind"], a, v["contact_id"], v["amount"], v["date"], v["description"], v["invoice_id"],
                           v["category"], v["ref_no"])
    audit(db, user, "create", "transaction", a.id, f"{a.name}: {len(ready)} hareket toplu girildi")
    db.commit()
    return {"count": len(ready)}


@router.post("/transfers")
def transfer(data: dict, db: Session = Depends(get_db), user: User = Depends(require("finance", True))):
    """Hesaplar arasi virman. Para birimleri farkliysa (doviz alim/satim) karsi tutar da girilir."""
    src, dst = _acc(db, data.get("from_account_id")), _acc(db, data.get("to_account_id"))
    if src.id == dst.id:
        raise HTTPException(422, "Çıkış ve giriş hesabı aynı olamaz")
    amount = abs(float(data.get("amount") or 0))
    to_amount = abs(float(data.get("to_amount") or 0)) if src.currency != dst.currency else amount
    if amount <= 0 or to_amount <= 0:
        raise HTTPException(422, "Tutar girin" if amount <= 0 else f"Giriş hesabına geçen tutarı ({dst.currency}) girin")
    date = _d(data.get("date")) or dt.date.today()
    group = uuid.uuid4().hex[:16]
    desc = (data.get("description") or "").strip() or f"Virman: {src.name} → {dst.name}"
    record_transaction(db, user, "transfer_out", src, None, amount, date, desc, ref_no=data.get("ref_no") or "", transfer_group=group)
    record_transaction(db, user, "transfer_in", dst, None, to_amount, date, desc, ref_no=data.get("ref_no") or "", transfer_group=group)
    audit(db, user, "create", "transaction", src.id, f"Virman {amount} {src.currency} → {to_amount} {dst.currency}")
    db.commit()
    return {"ok": True, "transfer_group": group}
