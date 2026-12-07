"""PDF sablonlari (surukle-birak tasarimci icin) ve belge cikti uclari."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import FileAsset, Invoice, Order, PdfTemplate, Quote, User
from ..pdf import SAMPLE_DOC, build_context, default_template, render
from ..security import audit, current_user, level, require
from .core import get_setting
from .operations import order_dict
from .quotes import MODULES as QUOTE_MODULES, quote_dict

router = APIRouter(prefix="/api/pdf", tags=["pdf"])

DOC_TYPES = {"quote": "Ticaret Teklifi / Proforma", "cable_quote": "Kablo Teklifi", "order": "Sipariş Onayı",
             "invoice": "Satış Faturası"}

PLACEHOLDERS = {
    "Belge": ["doc.number", "doc.date", "doc.currency", "doc.payment_term", "doc.notes", "doc.status"],
    "Firma (Satıcı)": ["seller.name", "seller.address", "seller.city", "seller.country", "seller.phone", "seller.email",
                       "seller.web", "seller.tax_office", "seller.tax_no", "seller.vat_no", "seller.contact_person"],
    "Müşteri": ["customer.company", "customer.contact_person", "customer.address", "customer.city", "customer.country",
                "customer.phone", "customer.email", "customer.tax_office", "customer.tax_no", "customer.vat_no"],
    "Sevkiyat": ["shipment.delivery_term", "shipment.place_of_loading", "shipment.origin", "shipment.packing",
                 "shipment.vat_note", "shipment.validity_note", "shipment.extra_note", "shipment.net_weight_kg",
                 "shipment.gross_weight_kg"],
    "Toplamlar": ["totals.subtotal", "totals.vat", "totals.grand", "totals.weight"],
    "Banka": ["bank.bank_name", "bank.branch", "bank.account_no", "bank.iban", "bank.swift", "bank.currency"],
}
TABLE_COLUMNS = [
    {"key": "no", "label": "#"}, {"key": "description", "label": "Açıklama"}, {"key": "quantity", "label": "Miktar"},
    {"key": "unit", "label": "Birim"}, {"key": "unit_price", "label": "Birim Fiyat"}, {"key": "price_unit", "label": "Fiyat Birimi"},
    {"key": "line_total", "label": "Tutar"}, {"key": "weight_kg", "label": "Ağırlık (kg)"},
    {"key": "extra.packing", "label": "Ambalaj"}, {"key": "extra.delivery_time", "label": "Termin"},
    {"key": "extra.cross_section", "label": "Kesit"}, {"key": "extra.code", "label": "Kod"},
]


def tpl_dict(t: PdfTemplate):
    return {"id": t.id, "name": t.name, "doc_type": t.doc_type, "page": t.page, "elements": t.elements,
            "is_default": t.is_default, "updated_at": t.updated_at.isoformat() if t.updated_at else None}


@router.get("/meta")
def meta(user: User = Depends(current_user)):
    return {"doc_types": DOC_TYPES, "placeholders": PLACEHOLDERS, "table_columns": TABLE_COLUMNS}


@router.get("/templates")
def templates(doc_type: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(PdfTemplate).order_by(PdfTemplate.doc_type, PdfTemplate.name)
    if doc_type:
        stmt = stmt.where(PdfTemplate.doc_type == doc_type)
    return [tpl_dict(t) for t in db.scalars(stmt)]


@router.get("/templates/{tid}")
def get_template(tid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = db.get(PdfTemplate, tid)
    if not t:
        raise HTTPException(404, "Şablon bulunamadı")
    return tpl_dict(t)


@router.post("/templates")
@router.put("/templates/{tid}")
def save_template(data: dict, tid: int | None = None, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    t = db.get(PdfTemplate, tid) if tid else PdfTemplate()
    if tid and not t:
        raise HTTPException(404, "Şablon bulunamadı")
    if data.get("doc_type", t.doc_type or "quote") not in DOC_TYPES:
        raise HTTPException(422, "Belge türü geçersiz")
    t.name = (data.get("name") or t.name or "Yeni Şablon").strip()
    t.doc_type = data.get("doc_type", t.doc_type or "quote")
    if "page" in data:
        t.page = data["page"]
    if "elements" in data:
        if not isinstance(data["elements"], list):
            raise HTTPException(422, "Eleman listesi geçersiz")
        t.elements = data["elements"]
    if data.get("is_default"):
        for o in db.scalars(select(PdfTemplate).where(PdfTemplate.doc_type == t.doc_type)):
            o.is_default = False
        t.is_default = True
    db.add(t)
    db.flush()
    audit(db, user, "update" if tid else "create", "pdf_template", t.id, f"PDF şablonu: {t.name}")
    db.commit()
    return tpl_dict(t)


@router.post("/templates/{tid}/reset")
def reset_template(tid: int, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    t = db.get(PdfTemplate, tid)
    if not t:
        raise HTTPException(404, "Şablon bulunamadı")
    d = default_template(t.doc_type)
    t.page, t.elements = d["page"], d["elements"]
    audit(db, user, "update", "pdf_template", t.id, f"PDF şablonu varsayılana döndü: {t.name}")
    db.commit()
    return tpl_dict(t)


@router.delete("/templates/{tid}")
def delete_template(tid: int, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    t = db.get(PdfTemplate, tid)
    if t:
        if t.is_default:
            raise HTTPException(422, "Varsayılan şablon silinemez; önce başka bir şablonu varsayılan yapın")
        db.delete(t)
        audit(db, user, "delete", "pdf_template", tid, t.name)
        db.commit()
    return {"ok": True}


def _images(db: Session, template: dict) -> dict:
    out = {}
    logo = get_setting(db, "company").get("logo_file_id")
    if logo and (f := db.get(FileAsset, int(logo))):
        out["logo"] = f.data
    for e in template.get("elements", []):
        if e.get("type") == "image" and e.get("file_id") and (f := db.get(FileAsset, int(e["file_id"]))):
            out[e["file_id"]] = f.data
    return out


def document_banks(db: Session) -> list[dict]:
    """PDF'te basilacak banka hesaplari: 'PDF belgelerde goster' isaretli aktif hesaplar."""
    from ..models import Account
    rows = [{"currency": a.currency, "bank_name": a.bank_name, "iban": a.iban, "swift": a.swift, "branch": a.branch,
             "account_no": a.account_no, "name": a.name}
            for a in db.scalars(select(Account).where(Account.show_on_documents, Account.active).order_by(Account.id))]
    return rows or get_setting(db, "bank_accounts").get("items", [])


def _pick_template(db: Session, doc_type: str, template_id: int | None) -> dict:
    t = db.get(PdfTemplate, template_id) if template_id else None
    t = t or db.scalar(select(PdfTemplate).where(PdfTemplate.doc_type == doc_type, PdfTemplate.is_default))
    return tpl_dict(t) if t else default_template(doc_type)


def _render(db: Session, template: dict, doc: dict, kind: str) -> bytes:
    page = template.get("page") or {}
    company = get_setting(db, "company")
    banks = document_banks(db)
    ctx, rows = build_context(doc, company, banks, page.get("number_style", "en"), kind)
    return render(template, ctx, rows, _images(db, template))


def _pdf(data: bytes, name: str, download: bool):
    disp = "attachment" if download else "inline"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'{disp}; filename="{name}.pdf"'})


@router.post("/preview")
def preview(data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Tasarimcidaki (kaydedilmemis) sablonu ornek ya da secili belgeyle onizler."""
    template = data.get("template") or default_template(data.get("doc_type", "quote"))
    doc = SAMPLE_DOC
    if data.get("quote_id") and (q := db.get(Quote, int(data["quote_id"]))):
        doc = quote_dict(q)
    return _pdf(_render(db, template, doc, "quote"), "onizleme", False)


@router.get("/quote/{qid}")
def quote_pdf(qid: int, template_id: int | None = None, download: bool = False, db: Session = Depends(get_db),
              user: User = Depends(current_user)):
    q = db.get(Quote, qid)
    if not q:
        raise HTTPException(404, "Teklif bulunamadı")
    if level(user, QUOTE_MODULES.get(q.module, "trade")) < 1:
        raise HTTPException(403, "Bu işlem için yetkiniz yok")
    doc_type = "cable_quote" if q.module == "cable" else "quote"
    template = _pick_template(db, doc_type, template_id or q.template_id)
    audit(db, user, "print", "quote", q.id, f"{q.number} PDF")
    db.commit()
    return _pdf(_render(db, template, quote_dict(q), "quote"), q.number, download)


@router.get("/order/{oid}")
def order_pdf(oid: int, template_id: int | None = None, download: bool = False, db: Session = Depends(get_db),
              user: User = Depends(current_user)):
    o = db.get(Order, oid)
    if not o:
        raise HTTPException(404, "Sipariş bulunamadı")
    if level(user, "sales" if o.kind == "sales" else "purchasing") < 1:
        raise HTTPException(403, "Bu işlem için yetkiniz yok")
    doc = order_dict(o)
    doc["customer"] = {k: getattr(o.contact, k, "") for k in ("company", "address", "city", "country", "vat_no", "tax_no",
                                                              "tax_office", "phone", "email", "contact_person")} if o.contact else {}
    doc["module"] = "order"
    template = _pick_template(db, "order", template_id)
    return _pdf(_render(db, template, doc, "order"), o.number, download)


CONTACT_FIELDS = ("company", "address", "city", "country", "vat_no", "tax_no", "tax_office", "phone", "email", "contact_person")
KG_PER_UNIT = {"KG": 1, "TON": 1000, "T": 1000}


def invoice_doc(inv: Invoice, db: Session) -> dict:
    """Satis faturasini PDF baglamina cevirir. Sevkiyat bilgileri faturanin bagli oldugu siparisin teklifinden gelir."""
    shipment = {}
    order = db.get(Order, inv.order_id) if inv.order_id else None
    if order and order.quote_id and (q := db.get(Quote, order.quote_id)):
        shipment = dict(q.shipment or {})
    shipment.update((inv.extra or {}).get("shipment") or {})
    weight = sum(ln.quantity * KG_PER_UNIT[(ln.unit or "").upper()] for ln in inv.lines
                 if (ln.unit or "").upper() in KG_PER_UNIT)
    return {"number": inv.number, "date": inv.date.isoformat(), "currency": inv.currency, "module": "trade",
            "payment_term": inv.payment_term, "notes": inv.notes, "shipment": shipment,
            "customer": {k: getattr(inv.contact, k, "") or "" for k in CONTACT_FIELDS} if inv.contact else {},
            "subtotal": inv.subtotal, "vat_total": inv.vat_total, "grand_total": inv.grand_total, "weight_kg": weight,
            "lines": [{"description": ln.description, "quantity": ln.quantity, "unit": ln.unit, "unit_price": ln.unit_price,
                       "discount_percent": ln.discount_percent, "vat_rate": ln.vat_rate, "line_total": ln.net_total,
                       "vat_amount": ln.vat_amount,
                       "weight_kg": ln.quantity * KG_PER_UNIT.get((ln.unit or "").upper(), 0) or None}
                      for ln in inv.lines]}


@router.get("/invoice/{iid}")
def invoice_pdf(iid: int, template_id: int | None = None, download: bool = False, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    inv = db.get(Invoice, iid)
    if not inv or inv.kind != "sales":
        raise HTTPException(404, "Satış faturası bulunamadı")
    if level(user, "finance") < 1 and level(user, "sales") < 1:
        raise HTTPException(403, "Bu işlem için yetkiniz yok")
    template = _pick_template(db, "invoice", template_id)
    audit(db, user, "print", "invoice", inv.id, f"{inv.number} PDF")
    db.commit()
    return _pdf(_render(db, template, invoice_doc(inv, db), "order"), inv.number, download)
