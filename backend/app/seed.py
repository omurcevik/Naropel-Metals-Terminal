"""Ilk kurulum: tablolar, yonetici rolu/kullanicisi, varsayilan listeler ve ayarlar."""
from __future__ import annotations

import os
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Base, SessionLocal, engine
from .models import Account, Lookup, PdfTemplate, Role, Setting, User, Warehouse
from .security import hash_password

DEFAULT_LOOKUPS = {
    "incoterms": [
        ("EXW", "EXW - Ex Works (İşyerinde Teslim)"), ("FCA", "FCA - Free Carrier"),
        ("CPT", "CPT - Carriage Paid To"), ("CIP", "CIP - Carriage and Insurance Paid To"),
        ("DAP", "DAP - Delivered at Place"), ("DPU", "DPU - Delivered at Place Unloaded"),
        ("DDP", "DDP - Delivered Duty Paid"), ("FAS", "FAS - Free Alongside Ship"),
        ("FOB", "FOB - Free on Board"), ("CFR", "CFR - Cost and Freight"),
        ("CIF", "CIF - Cost, Insurance and Freight"),
    ],
    "payment_terms": [
        ("CAD", "Cash Against Documents"), ("Peşin", "Peşin"), ("%30 Avans / %70 Yüklemede", ""),
        ("30 Gün", "Fatura tarihinden itibaren 30 gün"), ("60 Gün", "Fatura tarihinden itibaren 60 gün"),
        ("90 Gün", "Fatura tarihinden itibaren 90 gün"), ("L/C", "Akreditif"),
    ],
    "units": [("KG", "Kilogram"), ("TON", "Ton"), ("M", "Metre"), ("KM", "Kilometre"), ("ADET", "Adet")],
    "packing_types": [("Bigbag", ""), ("25 kg Torba", ""), ("Palet", ""), ("Makara", ""), ("Kangal", "")],
    "copper_categories": [("Katot", ""), ("Filmaşin", ""), ("Hurda", ""), ("Tel", "")],
    "origins": [("Türkiye", ""), ("Şili", ""), ("Rusya", ""), ("Kazakistan", "")],
    "loading_places": [("İstanbul", ""), ("Mersin Limanı", ""), ("Ambarlı Limanı", "")],
    "vat_notes": [("İhracat - KDV istisna", "")],
    "validity_notes": [("Teklif 3 gün geçerlidir.", ""), ("Fiyatlar LME'ye bağlıdır.", "")],
    "cable_designs": [("S1", "S1 - Bakır iletkenli enerji kabloları"), ("Y2", "Y2"), ("E2", "E2")],
}

DEFAULT_SETTINGS = {
    "company": {"name": "Naropel", "address": "", "city": "", "country": "Türkiye", "phone": "", "email": "",
                "web": "", "tax_office": "", "tax_no": "", "logo_file_id": None},
    "sequences": {"quote": {"prefix": "NRP-", "last": 0}, "cable_quote": {"prefix": "NRK-", "last": 0},
                  "order": {"prefix": "SS-", "last": 0}, "purchase": {"prefix": "SA-", "last": 0}},
    "rates": {"usdTry": 0, "eurTry": 0, "eurUsd": 0},
    "lme": {"perTon": 0, "alPerTon": 0, "defaultPremiumPerTon": 250, "history": {}},
    "quote_defaults": {"currency": "EUR", "vat_mode": "exportExempt", "vat_rate": 20, "incoterm": "EXW",
                       "payment_term": "CAD", "validity_days": 3, "loading_place": "İstanbul"},
    "bank_accounts": {"items": []},
}

ADMIN_PERMS = {m: "write" for m in ("dashboard", "contacts", "trade", "cable", "sales", "stock", "purchasing",
                                    "finance", "settings", "users")}
SALES_PERMS = {"dashboard": "read", "contacts": "write", "trade": "write", "cable": "write", "sales": "write",
               "stock": "read"}


def init_db():
    os.makedirs(os.path.dirname(engine.url.database or ".") or ".", exist_ok=True)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db)


def seed(db: Session):
    if not db.scalar(select(Role).limit(1)):
        db.add_all([Role(name="Yönetici", is_admin=True, permissions=ADMIN_PERMS),
                    Role(name="Satış", permissions=SALES_PERMS),
                    Role(name="Muhasebe", permissions={"dashboard": "read", "contacts": "read", "sales": "read",
                                                       "purchasing": "write", "finance": "write", "stock": "read"})])
        db.flush()
    if not db.scalar(select(User).limit(1)):
        admin_role = db.scalar(select(Role).where(Role.is_admin))
        pw = os.environ.get("NAROPEL_ADMIN_PASSWORD") or secrets.token_urlsafe(9)
        db.add(User(username="admin", display_username="admin", full_name="Yönetici", role_id=admin_role.id,
                    password_hash=hash_password(pw)))
        if not os.environ.get("NAROPEL_ADMIN_PASSWORD"):
            print(f"\n*** Naropel ERP ilk kurulum: kullanıcı 'admin', şifre '{pw}' (girişten sonra değiştirin) ***\n")
    for key, items in DEFAULT_LOOKUPS.items():
        if not db.scalar(select(Lookup).where(Lookup.list_key == key).limit(1)):
            db.add_all(Lookup(list_key=key, value=v, label=lbl, sort=i) for i, (v, lbl) in enumerate(items))
    for key, value in DEFAULT_SETTINGS.items():
        if not db.get(Setting, key):
            db.add(Setting(key=key, value=value))
    if not db.scalar(select(Warehouse).limit(1)):
        db.add(Warehouse(name="Ana Depo"))
    if not db.scalar(select(Account).limit(1)):
        db.add_all([Account(name="Kasa TL", kind="cash", currency="TRY"),
                    Account(name="Banka EUR", kind="bank", currency="EUR"),
                    Account(name="Banka USD", kind="bank", currency="USD")])
    if not db.scalar(select(PdfTemplate).limit(1)):
        from .pdf import default_template
        for doc_type in ("quote", "cable_quote", "order"):
            t = default_template(doc_type)
            db.add(PdfTemplate(name=t["name"], doc_type=doc_type, page=t["page"], elements=t["elements"], is_default=True))
    db.commit()
