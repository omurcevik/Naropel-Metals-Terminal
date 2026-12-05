"""Naropel ERP veri modeli."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class TimeStamped:
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)


# ---- Kullanici / yetki ----------------------------------------------------------------------
class Role(Base, TimeStamped):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    # {"sales": "write", "finance": "read", ...}; is_admin her seye erisir
    permissions: Mapped[dict] = mapped_column(JSON, default=dict)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)


class User(Base, TimeStamped):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)  # normalize edilmis
    display_username: Mapped[str] = mapped_column(String(80))
    full_name: Mapped[str] = mapped_column(String(160), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    role_id: Mapped[int | None] = mapped_column(ForeignKey("roles.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    legacy_id: Mapped[str | None] = mapped_column(String(80))
    role: Mapped[Role | None] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    username: Mapped[str] = mapped_column(String(80), default="")
    action: Mapped[str] = mapped_column(String(40))          # login, create, update, delete, status, print, ...
    entity: Mapped[str] = mapped_column(String(60), default="")
    entity_id: Mapped[str] = mapped_column(String(60), default="")
    message: Mapped[str] = mapped_column(Text, default="")


# ---- Ayarlar ve esneklik ----------------------------------------------------------------------
class Setting(Base, TimeStamped):
    """Anahtar/deger ayarlari: company, sequences, rates, lme, quote_defaults ..."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class Lookup(Base, TimeStamped):
    """Ekrandan yonetilen listeler: teslim sekilleri, odeme sartlari, ambalaj tipleri ..."""
    __tablename__ = "lookups"
    __table_args__ = (UniqueConstraint("list_key", "value"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    list_key: Mapped[str] = mapped_column(String(60), index=True)
    value: Mapped[str] = mapped_column(String(200))
    label: Mapped[str] = mapped_column(String(300), default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class FormConfig(Base, TimeStamped):
    """Form alanlari icin kullanici ayarlari: gizle/goster, sira, etiket, zorunlu, ozel alanlar."""
    __tablename__ = "form_configs"
    resource: Mapped[str] = mapped_column(String(60), primary_key=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class FileAsset(Base):
    __tablename__ = "file_assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(100))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class PdfTemplate(Base, TimeStamped):
    __tablename__ = "pdf_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    doc_type: Mapped[str] = mapped_column(String(40), default="quote")   # quote, order, cable_quote ...
    page: Mapped[dict] = mapped_column(JSON, default=dict)               # {size, orientation, margin}
    elements: Mapped[list] = mapped_column(JSON, default=list)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


# ---- Cariler ve urunler ------------------------------------------------------------------------
class Contact(Base, TimeStamped):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), default="")
    company: Mapped[str] = mapped_column(String(250), index=True)
    type: Mapped[str] = mapped_column(String(20), default="customer")   # customer, supplier, both
    contact_person: Mapped[str] = mapped_column(String(160), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    phone: Mapped[str] = mapped_column(String(60), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    country: Mapped[str] = mapped_column(String(100), default="")
    tax_office: Mapped[str] = mapped_column(String(100), default="")
    tax_no: Mapped[str] = mapped_column(String(60), default="")
    vat_no: Mapped[str] = mapped_column(String(60), default="")
    default_currency: Mapped[str] = mapped_column(String(8), default="EUR")
    vat_mode: Mapped[str] = mapped_column(String(20), default="exportExempt")  # exportExempt, domestic
    payment_term: Mapped[str] = mapped_column(String(200), default="")
    delivery_term: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    legacy_id: Mapped[str | None] = mapped_column(String(80), index=True)


class Product(Base, TimeStamped):
    """Tum stok/satis kalemleri. module: copper, trade, raw (hammadde), granule (recete), cable, general."""
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(20), index=True)
    code: Mapped[str] = mapped_column(String(80), default="", index=True)
    name: Mapped[str] = mapped_column(String(250), index=True)
    category: Mapped[str] = mapped_column(String(80), default="")
    spec: Mapped[str] = mapped_column(Text, default="")
    unit: Mapped[str] = mapped_column(String(16), default="kg")
    premium_per_ton: Mapped[float | None] = mapped_column(Float)          # bakir: LME uzeri prim
    price_per_kg: Mapped[float | None] = mapped_column(Float)             # hammadde/al-sat fiyati
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    origin: Mapped[str] = mapped_column(String(100), default="")
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    packing_size: Mapped[str] = mapped_column(String(160), default="")
    produce_time: Mapped[str] = mapped_column(String(100), default="")
    link_product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    # recete (granul) ozellikleri
    shore: Mapped[float | None] = mapped_column(Float)
    density: Mapped[float | None] = mapped_column(Float)
    wastage_percent: Mapped[float] = mapped_column(Float, default=0)
    extra_cost_per_kg: Mapped[float] = mapped_column(Float, default=0)
    extra_cost_currency: Mapped[str] = mapped_column(String(8), default="USD")
    min_stock: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    legacy_id: Mapped[str | None] = mapped_column(String(80), index=True)
    recipe_items: Mapped[list[RecipeItem]] = relationship(
        foreign_keys="RecipeItem.recipe_id", cascade="all, delete-orphan", order_by="RecipeItem.sort")


class RecipeItem(Base):
    __tablename__ = "recipe_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    raw_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    amount_kg: Mapped[float] = mapped_column(Float, default=0)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    raw: Mapped[Product] = relationship(foreign_keys=[raw_id])


# ---- Teklifler ---------------------------------------------------------------------------------
class Quote(Base, TimeStamped):
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(20), index=True)   # copper, granule, trade, cable
    number: Mapped[str] = mapped_column(String(40), index=True)
    date: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="draft")   # draft, sent, won, lost
    currency: Mapped[str] = mapped_column(String(8), default="EUR")
    vat_mode: Mapped[str] = mapped_column(String(20), default="exportExempt")
    vat_rate: Mapped[float] = mapped_column(Float, default=20)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    customer: Mapped[dict] = mapped_column(JSON, default=dict)     # teklif anindaki musteri bilgisi
    rates: Mapped[dict] = mapped_column(JSON, default=dict)        # {usdTry, eurTry, eurUsd, manual}
    lme: Mapped[dict] = mapped_column(JSON, default=dict)          # {perTon, currency, premium, manual, al}
    shipment: Mapped[dict] = mapped_column(JSON, default=dict)
    payment_term: Mapped[str] = mapped_column(String(120), default="")
    price_list_id: Mapped[int | None] = mapped_column(ForeignKey("price_lists.id", ondelete="SET NULL"))
    notes: Mapped[str] = mapped_column(Text, default="")
    subtotal: Mapped[float] = mapped_column(Float, default=0)
    vat_total: Mapped[float] = mapped_column(Float, default=0)
    grand_total: Mapped[float] = mapped_column(Float, default=0)
    weight_kg: Mapped[float] = mapped_column(Float, default=0)
    cost_total: Mapped[float] = mapped_column(Float, default=0)
    template_id: Mapped[int | None] = mapped_column(ForeignKey("pdf_templates.id", ondelete="SET NULL"))
    created_by: Mapped[str] = mapped_column(String(80), default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    legacy_id: Mapped[str | None] = mapped_column(String(80))
    lines: Mapped[list[QuoteLine]] = relationship(cascade="all, delete-orphan", order_by="QuoteLine.sort")


class QuoteLine(Base):
    __tablename__ = "quote_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    cable_key: Mapped[str] = mapped_column(String(120), default="")   # kablo: maliyet sayfasi + urun kodu
    description: Mapped[str] = mapped_column(Text, default="")
    quantity: Mapped[float] = mapped_column(Float, default=0)          # kg (ticaret) veya metre (kablo)
    unit: Mapped[str] = mapped_column(String(10), default="KG")
    unit_cost: Mapped[float] = mapped_column(Float, default=0)         # ticaret: /TON, kablo: /m
    margin_type: Mapped[str] = mapped_column(String(20), default="percent")  # percent, amountPerTon, amountPerKg, amountPerUnit
    margin_value: Mapped[float] = mapped_column(Float, default=0)
    discount_percent: Mapped[float] = mapped_column(Float, default=0)
    manual_price: Mapped[float | None] = mapped_column(Float)
    unit_price: Mapped[float] = mapped_column(Float, default=0)
    line_total: Mapped[float] = mapped_column(Float, default=0)
    weight_kg: Mapped[float] = mapped_column(Float, default=0)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)            # ambalaj, termin, marka, dizayn ...


# ---- Siparis / stok / satin alma / finans --------------------------------------------------------
class Warehouse(Base, TimeStamped):
    __tablename__ = "warehouses"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    location: Mapped[str] = mapped_column(String(200), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)


class Order(Base, TimeStamped):
    """Satis (kind=sales) ve satin alma (kind=purchase) siparisleri."""
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    number: Mapped[str] = mapped_column(String(40), index=True)
    date: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="open")   # open, delivered, invoiced, cancelled
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    quote_id: Mapped[int | None] = mapped_column(ForeignKey("quotes.id", ondelete="SET NULL"))
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("warehouses.id", ondelete="SET NULL"))
    currency: Mapped[str] = mapped_column(String(8), default="EUR")
    vat_mode: Mapped[str] = mapped_column(String(20), default="exportExempt")
    vat_rate: Mapped[float] = mapped_column(Float, default=20)
    subtotal: Mapped[float] = mapped_column(Float, default=0)
    vat_total: Mapped[float] = mapped_column(Float, default=0)
    grand_total: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    lines: Mapped[list[OrderLine]] = relationship(cascade="all, delete-orphan", order_by="OrderLine.sort")
    contact: Mapped[Contact | None] = relationship()


class OrderLine(Base):
    __tablename__ = "order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(Text, default="")
    quantity: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str] = mapped_column(String(10), default="KG")
    unit_price: Mapped[float] = mapped_column(Float, default=0)   # birim basina (KG icin /TON degil, /birim)
    price_basis: Mapped[float] = mapped_column(Float, default=1)  # KG fiyati TON bazindaysa 1000
    line_total: Mapped[float] = mapped_column(Float, default=0)
    delivered: Mapped[float] = mapped_column(Float, default=0)


class StockMovement(Base):
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, default=dt.date.today)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[float] = mapped_column(Float)          # + giris, - cikis (urun biriminde)
    kind: Mapped[str] = mapped_column(String(20))           # in, out, adjust, transfer, sale, purchase
    ref_type: Mapped[str] = mapped_column(String(20), default="")
    ref_id: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    username: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Account(Base, TimeStamped):
    """Kasa / banka hesaplari."""
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10), default="bank")   # cash, bank
    currency: Mapped[str] = mapped_column(String(8), default="EUR")
    bank_name: Mapped[str] = mapped_column(String(120), default="")
    branch: Mapped[str] = mapped_column(String(120), default="")
    account_no: Mapped[str] = mapped_column(String(60), default="")
    iban: Mapped[str] = mapped_column(String(60), default="")
    swift: Mapped[str] = mapped_column(String(20), default="")
    opening_balance: Mapped[float] = mapped_column(Float, default=0)
    opening_date: Mapped[dt.date | None] = mapped_column(Date)
    show_on_documents: Mapped[bool] = mapped_column(Boolean, default=False)   # PDF'te {bank.*} olarak basilir
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)


class Transaction(Base):
    """Kasa/banka hareketi. kind: collection (tahsilat), payment (odeme), income, expense,
    transfer_in / transfer_out (hesaplar arasi virman; ayni transfer_group ile eslesir)."""
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, default=dt.date.today)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))
    amount: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text, default="")
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), index=True)
    category: Mapped[str] = mapped_column(String(80), default="")          # gelir/gider turu (banka masrafi, kira ...)
    ref_no: Mapped[str] = mapped_column(String(80), default="")            # dekont / belge no
    transfer_group: Mapped[str] = mapped_column(String(40), default="", index=True)
    username: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Invoice(Base, TimeStamped):
    """Satis (kind=sales, kesilen) ve alis (kind=purchase, gelen) faturalari. Cari hesaba islenir."""
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    number: Mapped[str] = mapped_column(String(60), index=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    due_date: Mapped[dt.date | None] = mapped_column(Date)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("warehouses.id", ondelete="SET NULL"))
    currency: Mapped[str] = mapped_column(String(8), default="EUR")
    fx_rate: Mapped[float | None] = mapped_column(Float)        # 1 doviz = ? TL (fatura tarihindeki kur, istege bagli)
    payment_term: Mapped[str] = mapped_column(String(200), default="")
    stock_effect: Mapped[bool] = mapped_column(Boolean, default=False)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    subtotal: Mapped[float] = mapped_column(Float, default=0)
    discount_total: Mapped[float] = mapped_column(Float, default=0)
    vat_total: Mapped[float] = mapped_column(Float, default=0)
    grand_total: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    username: Mapped[str] = mapped_column(String(80), default="")
    lines: Mapped[list[InvoiceLine]] = relationship(cascade="all, delete-orphan", order_by="InvoiceLine.sort")
    contact: Mapped[Contact] = relationship()


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(Text, default="")
    quantity: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str] = mapped_column(String(10), default="KG")
    unit_price: Mapped[float] = mapped_column(Float, default=0)    # birim basina, iskontosuz
    discount_percent: Mapped[float] = mapped_column(Float, default=0)
    vat_rate: Mapped[float] = mapped_column(Float, default=0)
    net_total: Mapped[float] = mapped_column(Float, default=0)     # iskonto sonrasi, KDV haric
    vat_amount: Mapped[float] = mapped_column(Float, default=0)


class LedgerEntry(Base):
    """Cari hareket. Bakiye = borc - alacak (pozitif: cari bize borclu)."""
    __tablename__ = "ledger_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, default=dt.date.today)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    currency: Mapped[str] = mapped_column(String(8))
    debit: Mapped[float] = mapped_column(Float, default=0)
    credit: Mapped[float] = mapped_column(Float, default=0)
    ref_type: Mapped[str] = mapped_column(String(20), default="")   # invoice, tx, order, manual, opening
    ref_id: Mapped[int | None] = mapped_column(Integer)
    due_date: Mapped[dt.date | None] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text, default="")
    username: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


# ---- Kablo hesap kitabi -------------------------------------------------------------------------
class CalcBook(Base, TimeStamped):
    """Kablo maliyet hesap kitabi (Excel'den aktarilan sayfalar + tanimli adlar)."""
    __tablename__ = "calc_books"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    source_filename: Mapped[str] = mapped_column(String(300), default="")
    names: Mapped[dict] = mapped_column(JSON, default=dict)
    config: Mapped[dict] = mapped_column(JSON, default=dict)   # maliyet sayfasi eslemeleri vb.
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class CalcSheet(Base, TimeStamped):
    __tablename__ = "calc_sheets"
    __table_args__ = (UniqueConstraint("book_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("calc_books.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20), default="other")   # param, table, cost, quote, list, other
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    max_row: Mapped[int] = mapped_column(Integer, default=0)
    max_col: Mapped[int] = mapped_column(Integer, default=0)
    cells_gz: Mapped[bytes] = mapped_column(LargeBinary)            # gzip JSON {"r,c": deger | "=formul"}


class CalcChange(Base):
    __tablename__ = "calc_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, index=True)
    username: Mapped[str] = mapped_column(String(80), default="")
    sheet: Mapped[str] = mapped_column(String(120))
    cell: Mapped[str] = mapped_column(String(20))
    old: Mapped[str] = mapped_column(Text, default="")
    new: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(String(200), default="")


class PriceList(Base):
    """Kablo fiyat listesi surumu (eskalasyon ile yayinlanir)."""
    __tablename__ = "price_lists"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    created_by: Mapped[str] = mapped_column(String(80), default="")
    params: Mapped[dict] = mapped_column(JSON, default=dict)        # LME, kurlar, plastik fiyatlari anlik
    note: Mapped[str] = mapped_column(Text, default="")
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)


class PriceListItem(Base):
    __tablename__ = "price_list_items"
    __table_args__ = (UniqueConstraint("price_list_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    price_list_id: Mapped[int] = mapped_column(ForeignKey("price_lists.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(120))        # "S1:NYY315"
    design: Mapped[str] = mapped_column(String(20))      # S1, Y2, E2
    code: Mapped[str] = mapped_column(String(80))
    product: Mapped[str] = mapped_column(String(160), default="")
    cross_section: Mapped[str] = mapped_column(String(80), default="")
    weight_kg_km: Mapped[float] = mapped_column(Float, default=0)
    conductor_kg_km: Mapped[float] = mapped_column(Float, default=0)
    costs: Mapped[dict] = mapped_column(JSON, default=dict)          # {"RR": .., "AR": .., "AA": ..} /m
    price: Mapped[float] = mapped_column(Float, default=0)           # secili senaryo + marj /m
    currency: Mapped[str] = mapped_column(String(8), default="USD")
