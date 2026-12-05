"""Sema tabanli kayit yonetimi (CRUD) ve ekrandan yonetilen form alanlari.

Her kaynak (cariler, bakir urunleri, hammaddeler ...) icin varsayilan alanlar burada tanimlanir.
Kullanici, Ayarlar > Form Alanlari ekranindan alanlari gizleyebilir, siralayabilir, etiketini
degistirebilir, zorunlu yapabilir ve yeni ozel alan ekleyebilir (ozel alanlar `extra` JSON'da durur).
"""
from __future__ import annotations

import copy

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Account, Contact, FormConfig, Product, User, Warehouse
from .security import audit, current_user, level, require


def F(key, label, type="text", **kw):
    d = {"key": key, "label": label, "type": type, "required": False, "list": False, "width": 1, "section": ""}
    d.update(kw)
    return d


CURRENCIES = ["EUR", "USD", "TRY", "GBP", "BGN"]

RESOURCES = {
    "contacts": {
        "title": "Cariler", "model": Contact, "module": "contacts", "search": ["company", "contact_person", "city", "country", "email"],
        "order": "company",
        "fields": [
            F("company", "Firma Adı", required=True, list=True, width=2, section="Genel"),
            F("type", "Tür", "select", options=[["customer", "Müşteri"], ["supplier", "Tedarikçi"], ["both", "Müşteri + Tedarikçi"]],
              list=True, default="customer", section="Genel"),
            F("code", "Cari Kodu", section="Genel"),
            F("contact_person", "Yetkili", list=True, section="İletişim"),
            F("email", "E-posta", section="İletişim"),
            F("phone", "Telefon", list=True, section="İletişim"),
            F("address", "Adres", "textarea", width=2, section="İletişim"),
            F("city", "Şehir", list=True, section="İletişim"),
            F("country", "Ülke", list=True, section="İletişim"),
            F("tax_office", "Vergi Dairesi", section="Vergi"),
            F("tax_no", "Vergi No", section="Vergi"),
            F("vat_no", "VAT No", section="Vergi"),
            F("default_currency", "Varsayılan Para Birimi", "select", options=CURRENCIES, default="EUR", section="Ticari"),
            F("vat_mode", "KDV Modu", "select", options=[["exportExempt", "İhracat (KDV Muaf)"], ["domestic", "İç Piyasa (KDV Dahil)"]],
              default="exportExempt", section="Ticari"),
            F("payment_term", "Ödeme Şartı", "lookup", list_key="payment_terms", section="Ticari"),
            F("delivery_term", "Teslim Şekli", "lookup", list_key="incoterms", section="Ticari"),
            F("notes", "Notlar", "textarea", width=2, section="Notlar"),
        ],
    },
    "copper_products": {
        "title": "Bakır Ürünleri", "model": Product, "module": "trade", "fixed": {"module": "copper"},
        "search": ["name", "spec", "code"], "order": "name",
        "fields": [
            F("name", "Ürün Adı", required=True, list=True, width=2),
            F("category", "Kategori", "lookup", list_key="copper_categories", list=True),
            F("code", "Ürün Kodu"),
            F("spec", "Spesifikasyon", "textarea", width=2),
            F("premium_per_ton", "Prim ($/TON)", "number", list=True, hint="Boş bırakılırsa genel LME primi kullanılır"),
            F("supplier_id", "Tedarikçi", "ref", ref="contacts", ref_filter={"type": ["supplier", "both"]}),
            F("packing_size", "Paketleme / Ambalaj", "lookup", list_key="packing_types"),
            F("produce_time", "Termin Süresi"),
            F("notes", "Notlar", "textarea", width=2),
        ],
    },
    "raw_materials": {
        "title": "Hammaddeler", "model": Product, "module": "trade", "fixed": {"module": "raw"},
        "search": ["name", "spec", "origin", "code"], "order": "name",
        "fields": [
            F("name", "Hammadde Adı", required=True, list=True, width=2),
            F("code", "Kod"),
            F("price_per_kg", "Fiyat (KG)", "number", required=True, list=True),
            F("currency", "Para Birimi", "select", options=CURRENCIES, default="USD", list=True),
            F("origin", "Menşei", list=True),
            F("supplier_id", "Tedarikçi", "ref", ref="contacts", ref_filter={"type": ["supplier", "both"]}),
            F("spec", "Spesifikasyon", "textarea", width=2),
            F("min_stock", "Min. Stok (KG)", "number"),
            F("notes", "Notlar", "textarea", width=2),
        ],
    },
    "trade_products": {
        "title": "Al-Sat Ürünleri", "model": Product, "module": "trade", "fixed": {"module": "trade"},
        "search": ["name", "spec", "code"], "order": "name",
        "fields": [
            F("name", "Ürün Adı", required=True, list=True, width=2),
            F("code", "Kod"),
            F("price_per_kg", "Alış Fiyatı (KG)", "number", list=True, hint="Bağlı hammadde seçilirse onun fiyatı kullanılır"),
            F("currency", "Para Birimi", "select", options=CURRENCIES, default="USD", list=True),
            F("link_product_id", "Bağlı Hammadde", "ref", ref="raw_materials"),
            F("supplier_id", "Tedarikçi", "ref", ref="contacts", ref_filter={"type": ["supplier", "both"]}),
            F("origin", "Menşei"),
            F("spec", "Spesifikasyon", "textarea", width=2),
            F("notes", "Notlar", "textarea", width=2),
        ],
    },
    "stock_products": {
        "title": "Stok Kartları", "model": Product, "module": "stock", "fixed": {"module": "general"},
        "search": ["name", "code", "category"], "order": "name",
        "fields": [
            F("code", "Stok Kodu", list=True),
            F("name", "Ürün Adı", required=True, list=True, width=2),
            F("category", "Grup", list=True),
            F("unit", "Birim", "lookup", list_key="units", default="kg", list=True),
            F("min_stock", "Min. Stok", "number", list=True),
            F("spec", "Açıklama", "textarea", width=2),
        ],
    },
    "warehouses": {
        "title": "Depolar", "model": Warehouse, "module": "stock", "search": ["name", "location"], "order": "name",
        "fields": [
            F("name", "Depo Adı", required=True, list=True),
            F("location", "Konum", list=True, width=2),
            F("active", "Aktif", "bool", default=True, list=True),
        ],
    },
    "accounts": {
        "title": "Kasa / Banka Hesapları", "model": Account, "module": "finance",
        "search": ["name", "bank_name", "iban", "account_no"], "order": "name",
        "fields": [
            F("name", "Hesap Adı", required=True, list=True, hint="Ör. Ziraat EUR, Kasa TL", section="Hesap"),
            F("kind", "Tür", "select", options=[["bank", "Banka"], ["cash", "Kasa"]], default="bank", list=True, section="Hesap"),
            F("currency", "Para Birimi", "select", options=CURRENCIES, default="EUR", list=True, section="Hesap"),
            F("bank_name", "Banka", list=True, section="Banka bilgileri"),
            F("branch", "Şube", section="Banka bilgileri"),
            F("account_no", "Hesap No", section="Banka bilgileri"),
            F("iban", "IBAN", list=True, width=2, section="Banka bilgileri"),
            F("swift", "SWIFT / BIC", section="Banka bilgileri"),
            F("show_on_documents", "PDF belgelerde göster", "bool", default=False, section="Banka bilgileri",
              hint="Teklif/sipariş PDF'inde aynı para birimindeki bu hesap {bank.*} alanlarıyla basılır"),
            F("opening_balance", "Açılış Bakiyesi", "number", section="Açılış",
              hint="Sisteme ilk hareketi girmeden önceki bakiye"),
            F("opening_date", "Açılış Tarihi", "date", section="Açılış"),
            F("notes", "Notlar", "textarea", width=2, section="Açılış"),
            F("active", "Aktif", "bool", default=True, section="Açılış"),
        ],
    },
}


def schema(db: Session, key: str) -> dict:
    res = RESOURCES.get(key)
    if not res:
        raise HTTPException(404, "Kaynak bulunamadı")
    cfg = db.get(FormConfig, key)
    conf = (cfg.config if cfg else {}) or {}
    overrides = {o["key"]: o for o in conf.get("fields", [])}
    fields = []
    for i, f in enumerate(res["fields"]):
        f = copy.deepcopy(f)
        f["order"] = i
        f["builtin"] = True
        o = overrides.get(f["key"], {})
        for k in ("label", "hidden", "required", "order", "width", "list", "section", "hint"):
            if k in o:
                f[k] = o[k]
        if f["key"] in ("name", "company"):  # temel alanlar gizlenemez
            f["hidden"] = False
            f["required"] = True
        fields.append(f)
    for c in conf.get("custom", []):
        c = copy.deepcopy(c)
        c["builtin"] = False
        c.setdefault("order", 1000)
        c.setdefault("type", "text")
        c.setdefault("width", 1)
        c.setdefault("section", "Ek Bilgiler")
        o = overrides.get(c["key"], {})
        c.update({k: v for k, v in o.items() if k != "key"})
        fields.append(c)
    fields.sort(key=lambda x: x.get("order", 0))
    return {"key": key, "title": conf.get("title") or res["title"], "module": res["module"], "fields": fields}


def _column_names(model):
    return {c.key for c in model.__table__.columns}


def to_dict(obj, fields=None) -> dict:
    d = {c.key: getattr(obj, c.key) for c in obj.__table__.columns if c.key not in ("cells_gz", "data")}
    extra = d.pop("extra", None) or {}
    for k, v in extra.items():
        d.setdefault(k, v)
    for k, v in list(d.items()):
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    return d


def apply(obj, data: dict, sch: dict):
    cols = _column_names(type(obj))
    extra = dict(getattr(obj, "extra", None) or {})
    for f in sch["fields"]:
        k = f["key"]
        if k not in data:
            continue
        v = data[k]
        if f.get("type") == "number":
            v = None if v in ("", None) else float(str(v).replace(",", "."))
        if f.get("type") == "bool":
            v = bool(v)
        if f.get("type") == "date":
            import datetime as _dt
            v = _dt.date.fromisoformat(str(v)[:10]) if v not in ("", None) else None
        if f.get("type") == "ref" and v in ("", 0):
            v = None
        if f.get("builtin", True) and k in cols:
            setattr(obj, k, v if v is not None or f.get("type") in ("number", "ref") else "")
        else:
            extra[k] = v
    if hasattr(obj, "extra"):
        obj.extra = extra


def validate(data: dict, sch: dict, partial=False):
    missing = [f["label"] for f in sch["fields"]
               if f.get("required") and not f.get("hidden") and (not partial or f["key"] in data)
               and (data.get(f["key"]) in (None, ""))]
    if missing:
        raise HTTPException(422, "Zorunlu alanlar: " + ", ".join(missing))


router = APIRouter(prefix="/api/resources", tags=["kayitlar"])


def _check(user: User, key: str, write=False):
    res = RESOURCES.get(key)
    if not res:
        raise HTTPException(404, "Kaynak bulunamadı")
    if level(user, res["module"]) < (2 if write else 1):
        raise HTTPException(403, "Bu kayıtlar için yetkiniz yok")
    return res


@router.get("/{key}/schema")
def get_schema(key: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _check(user, key)
    return schema(db, key)


@router.get("/{key}")
def list_items(key: str, q: str = "", limit: int = Query(500, le=5000), offset: int = 0,
               filter_type: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = _check(user, key)
    model = res["model"]
    stmt = select(model)
    for k, v in res.get("fixed", {}).items():
        stmt = stmt.where(getattr(model, k) == v)
    if filter_type and hasattr(model, "type"):
        stmt = stmt.where(model.type.in_(filter_type.split(",")))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(*[getattr(model, c).ilike(like) for c in res["search"]]))
    stmt = stmt.order_by(getattr(model, res["order"]))
    total = db.query(stmt.subquery()).count()
    items = [to_dict(o) for o in db.scalars(stmt.offset(offset).limit(limit))]
    return {"items": items, "total": total}


@router.get("/{key}/{item_id}")
def get_item(key: str, item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = _check(user, key)
    obj = db.get(res["model"], item_id)
    if not obj:
        raise HTTPException(404, "Kayıt bulunamadı")
    return to_dict(obj)


@router.post("/{key}")
def create_item(key: str, data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = _check(user, key, write=True)
    sch = schema(db, key)
    validate(data, sch)
    obj = res["model"]()
    for k, v in res.get("fixed", {}).items():
        setattr(obj, k, v)
    for f in sch["fields"]:
        if "default" in f and f["key"] not in data:
            data[f["key"]] = f["default"]
    apply(obj, data, sch)
    db.add(obj)
    db.flush()
    audit(db, user, "create", key, obj.id, str(data.get("name") or data.get("company") or ""))
    db.commit()
    return to_dict(obj)


@router.put("/{key}/{item_id}")
def update_item(key: str, item_id: int, data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = _check(user, key, write=True)
    obj = db.get(res["model"], item_id)
    if not obj:
        raise HTTPException(404, "Kayıt bulunamadı")
    sch = schema(db, key)
    validate(data, sch, partial=True)
    apply(obj, data, sch)
    audit(db, user, "update", key, obj.id, str(getattr(obj, "name", None) or getattr(obj, "company", "")))
    db.commit()
    return to_dict(obj)


def _guard_delete(db: Session, obj):
    """Hareketi olan kayit silinirse muhasebe kayitlari da silinirdi; bunun yerine pasif yapilmasi istenir."""
    from .models import Invoice, InvoiceLine, LedgerEntry, StockMovement, Transaction
    checks = {
        Account: [(Transaction.account_id, "kasa/banka hareketi")],
        Contact: [(LedgerEntry.contact_id, "cari hareketi"), (Invoice.contact_id, "fatura")],
        Product: [(StockMovement.product_id, "stok hareketi"), (InvoiceLine.product_id, "fatura satırı")],
        Warehouse: [(StockMovement.warehouse_id, "stok hareketi")],
    }
    for col, what in checks.get(type(obj), []):
        if db.scalar(select(col).where(col == obj.id).limit(1)) is not None:
            raise HTTPException(422, f"Bu kaydın {what} var, silinemez. Kullanmayacaksanız düzenleyip pasif yapın.")


@router.delete("/{key}/{item_id}")
def delete_item(key: str, item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = _check(user, key, write=True)
    obj = db.get(res["model"], item_id)
    if not obj:
        raise HTTPException(404, "Kayıt bulunamadı")
    label = str(getattr(obj, "name", None) or getattr(obj, "company", ""))
    _guard_delete(db, obj)
    db.delete(obj)
    audit(db, user, "delete", key, item_id, label)
    db.commit()
    return {"ok": True}


# ---- Form alanlari ayarlari ------------------------------------------------------------------------
forms_router = APIRouter(prefix="/api/forms", tags=["form-ayarlari"])


@forms_router.get("")
def list_forms(user: User = Depends(require("settings"))):
    return [{"key": k, "title": v["title"], "module": v["module"]} for k, v in RESOURCES.items()]


@forms_router.put("/{key}")
def save_form(key: str, config: dict, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    if key not in RESOURCES:
        raise HTTPException(404, "Kaynak bulunamadı")
    builtin = {f["key"] for f in RESOURCES[key]["fields"]}
    if not isinstance(config.get("fields", []), list) or not isinstance(config.get("custom", []), list):
        raise HTTPException(422, "Form ayarı biçimi geçersiz")
    for c in config.get("custom", []):
        if not c.get("key") or not c.get("label"):
            raise HTTPException(422, "Özel alanın anahtarı ve etiketi olmalı")
        if c["key"] in builtin:
            raise HTTPException(422, f"'{c['key']}' hazır bir alanın adı, başka bir ad seçin")
    cfg = db.get(FormConfig, key) or FormConfig(resource=key)
    cfg.config = config
    db.add(cfg)
    audit(db, user, "update", "form", key, "Form alanları güncellendi")
    db.commit()
    return schema(db, key)
