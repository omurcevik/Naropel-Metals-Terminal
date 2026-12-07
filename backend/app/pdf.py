"""Kullanicinin tasarladigi sablonlardan PDF uretimi (reportlab).

Sablon = sayfa ayari + eleman listesi. Tum olculer mm, orijin sol ust kosedir.
Eleman tipleri:
  text  : {x,y,w,h, text:"Teklif No: {quote.number}", size, bold, color, align(left|center|right), line_height}
  image : {x,y,w,h, file_id | source:"logo"}
  line  : {x,y,x2,y2, width, color}
  rect  : {x,y,w,h, fill, stroke, width, radius}
  table : {x,y,w,h, columns:[{key,label,width,align,format}], size, header_fill, header_color, zebra}
"flow": true olan elemanlar tablonun altinda kalir; tablo uzadikca asagi kayar (gerekirse yeni sayfa).
"""
from __future__ import annotations

import io
import os
import re

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(_FONT_DIR, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DejaVu-Bold", os.path.join(_FONT_DIR, "DejaVuSans-Bold.ttf")))

PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_.]+)\}")


# ---- Bicimlendirme -------------------------------------------------------------------------------
def fmt_number(v, decimals=2, style="en"):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "" if v is None else str(v)
    s = f"{v:,.{decimals}f}"
    if style == "tr":
        s = s.replace(",", "§").replace(".", ",").replace("§", ".")
    return s


def fill(text: str, ctx: dict) -> str:
    return PLACEHOLDER.sub(lambda m: str(ctx.get(m.group(1), "")), text or "")


def flatten(prefix: str, data: dict, out: dict):
    for k, v in (data or {}).items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            flatten(key, v, out)
        elif not isinstance(v, list):
            out[key] = "" if v is None else v
    return out


# ---- Varsayilan sablonlar ------------------------------------------------------------------------
def default_template(doc_type: str = "quote") -> dict:
    title = {"quote": "PROFORMA INVOICE", "cable_quote": "QUOTATION", "order": "ORDER CONFIRMATION",
             "invoice": "COMMERCIAL INVOICE"}[doc_type]
    qty_label = "Quantity (m)" if doc_type == "cable_quote" else "Quantity"
    price_label = "Unit Price"
    blue = "#1f4e79"
    els = [
        {"id": "logo", "type": "image", "x": 15, "y": 12, "w": 45, "h": 20, "source": "logo"},
        {"id": "title", "type": "text", "x": 105, "y": 14, "w": 90, "h": 10, "text": title, "size": 18, "bold": True,
         "color": blue, "align": "right"},
        {"id": "docno", "type": "text", "x": 105, "y": 25, "w": 90, "h": 12, "size": 9, "align": "right",
         "text": "No: {doc.number}\nDate: {doc.date}"},
        {"id": "hr1", "type": "line", "x": 15, "y": 38, "x2": 195, "y2": 38, "width": 0.8, "color": blue},
        {"id": "seller_h", "type": "text", "x": 15, "y": 42, "w": 85, "h": 5, "text": "SELLER", "size": 8, "bold": True,
         "color": "#6b7280"},
        {"id": "seller", "type": "text", "x": 15, "y": 47, "w": 85, "h": 28, "size": 9,
         "text": "{seller.name}\n{seller.address}\nVAT No: {seller.vat_no}\n{seller.phone}  {seller.email}"},
        {"id": "buyer_h", "type": "text", "x": 110, "y": 42, "w": 85, "h": 5, "text": "BUYER", "size": 8, "bold": True,
         "color": "#6b7280"},
        {"id": "buyer", "type": "text", "x": 110, "y": 47, "w": 85, "h": 28, "size": 9,
         "text": "{customer.company}\n{customer.address}\n{customer.city} {customer.country}\nVAT No: {customer.vat_no}"},
        {"id": "lines", "type": "table", "x": 15, "y": 80, "w": 180, "h": 60, "size": 9, "header_fill": blue,
         "header_color": "#ffffff", "zebra": "#f3f6fa",
         "columns": [
             {"key": "no", "label": "#", "width": 10, "align": "center"},
             {"key": "description", "label": "Description", "width": 78},
             {"key": "quantity", "label": qty_label, "width": 26, "align": "right", "format": "qty"},
             {"key": "unit_price", "label": price_label, "width": 32, "align": "right", "format": "money"},
             {"key": "line_total", "label": "Amount", "width": 34, "align": "right", "format": "money"}]},
        {"id": "totals", "type": "text", "x": 110, "y": 144, "w": 85, "h": 18, "size": 10, "align": "right", "flow": True,
         "text": "Subtotal: {totals.subtotal} {doc.currency}\nVAT: {totals.vat} {doc.currency}"},
        {"id": "grand", "type": "text", "x": 110, "y": 156, "w": 85, "h": 8, "size": 12, "bold": True, "align": "right",
         "flow": True, "color": blue, "text": "TOTAL: {totals.grand} {doc.currency}"},
        {"id": "terms", "type": "text", "x": 15, "y": 168, "w": 180, "h": 40, "size": 8.5, "flow": True,
         "text": "Delivery Term: {shipment.delivery_term}\nPayment Term: {doc.payment_term}\n"
                 "Place of Loading: {shipment.place_of_loading}    Origin: {shipment.origin}\n"
                 "Net Weight: {totals.weight} kg\n{shipment.vat_note}\n{shipment.validity_note}\n{doc.notes}"},
        {"id": "bank", "type": "text", "x": 15, "y": 212, "w": 180, "h": 16, "size": 8.5, "flow": True,
         "text": "Bank: {bank.bank_name}   IBAN: {bank.iban}   SWIFT: {bank.swift}"},
        {"id": "sign", "type": "text", "x": 130, "y": 250, "w": 65, "h": 15, "size": 9, "align": "center",
         "text": "{seller.name}\nAuthorized Signature"},
    ]
    return {"name": f"Standart - {title.title()}", "page": {"size": "A4", "orientation": "portrait", "number_style": "en",
                                                          "margin_bottom": 15}, "elements": els}


# ---- Baglam ------------------------------------------------------------------------------------
PRICE_UNIT = {"copper": "TON", "granule": "TON", "trade": "TON", "cable": "m"}


def build_context(doc: dict, company: dict, bank_accounts: list, style="en", kind="quote") -> tuple[dict, list]:
    ctx = {}
    flatten("seller", company, ctx)
    flatten("customer", doc.get("customer") or {}, ctx)
    flatten("shipment", doc.get("shipment") or {}, ctx)
    cur = doc.get("currency", "")
    ctx.update({"doc.number": doc.get("number", ""), "doc.date": _date(doc.get("date", ""), style),
                "doc.currency": cur, "doc.payment_term": doc.get("payment_term") or (doc.get("shipment") or {}).get("payment_term", ""),
                "doc.notes": doc.get("notes", ""), "doc.status": doc.get("status_label", ""),
                "totals.subtotal": fmt_number(doc.get("subtotal"), 2, style),
                "totals.vat": fmt_number(doc.get("vat_total"), 2, style),
                "totals.grand": fmt_number(doc.get("grand_total"), 2, style),
                "totals.weight": fmt_number(doc.get("weight_kg"), 0, style)})
    bank = next((b for b in bank_accounts if str(b.get("currency", "")).upper() == cur.upper()), None) or \
        (bank_accounts[0] if bank_accounts else {})
    flatten("bank", bank, ctx)
    module = doc.get("module", "trade")
    rows = []
    for i, ln in enumerate(doc.get("lines", []), 1):
        row = {**{f"extra.{k}": v for k, v in (ln.get("extra") or {}).items()}, **ln, "no": i}
        if kind == "order":
            row["price_unit"] = f"{cur}/{'TON' if ln.get('price_basis') == 1000 else ln.get('unit', '')}"
        else:
            row["price_unit"] = f"{cur}/{PRICE_UNIT.get(module, 'TON')}"
        rows.append(row)
    return ctx, rows


def _date(iso: str, style: str) -> str:
    if len(iso) >= 10 and iso[4] == "-":
        y, m, d = iso[:10].split("-")
        return f"{d}.{m}.{y}"
    return iso


def _cell(row: dict, col: dict, style: str) -> str:
    v = row.get(col.get("key", ""), "")
    f = col.get("format")
    if f == "money":
        return fmt_number(v, 2, style)
    if f == "qty":
        return fmt_number(v, int(col.get("decimals", 0)), style) + (f" {row.get('unit', '')}" if col.get("show_unit", True) else "")
    if f == "number":
        return fmt_number(v, int(col.get("decimals", 2)), style)
    return "" if v is None else str(v)


# ---- Cizim -------------------------------------------------------------------------------------
def render(template: dict, ctx: dict, rows: list, images: dict | None = None) -> bytes:
    """images: {"logo": bytes, <file_id>: bytes}"""
    page = template.get("page") or {}
    size = A4 if page.get("orientation") != "landscape" else landscape(A4)
    pw, ph = size
    style = page.get("number_style", "en")
    margin_bottom = float(page.get("margin_bottom", 15))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setTitle(str(ctx.get("doc.number", "Naropel")))
    images = images or {}
    els = template.get("elements") or []
    table = next((e for e in els if e.get("type") == "table"), None)

    def Y(y_mm):
        return ph - y_mm * mm

    shift = 0.0  # tablo uzadikca alttaki elemanlarin kaymasi (mm)
    statics = [e for e in els if e.get("type") != "table" and not e.get("flow")]
    flows = [e for e in els if e.get("type") != "table" and e.get("flow")]
    for e in statics:
        draw_element(c, e, ctx, images, Y, 0)
    if table:
        end_y, new_pages = draw_table(c, table, rows, style, Y, ph / mm - margin_bottom)
        design_end = float(table["y"]) + float(table.get("h", 0))
        shift = end_y - design_end if new_pages else max(0.0, end_y - design_end)
    if flows:
        bottom = max(float(f.get("y", 0)) + float(f.get("h", 0)) for f in flows) + shift
        if bottom > ph / mm - margin_bottom + 0.01:
            c.showPage()
            shift = 15 - min(float(f.get("y", 0)) for f in flows)
        for e in flows:
            draw_element(c, e, ctx, images, Y, shift)
    c.showPage()
    c.save()
    return buf.getvalue()


def _color(c, value, default="#111827"):
    try:
        return HexColor(value or default)
    except Exception:
        return HexColor(default)


def draw_element(c, e, ctx, images, Y, shift):
    t = e.get("type")
    x = float(e.get("x", 0)) * mm
    y = float(e.get("y", 0)) + shift
    if t == "text":
        size = float(e.get("size", 10))
        font = "DejaVu-Bold" if e.get("bold") else "DejaVu"
        w = float(e.get("w", 50)) * mm
        lh = size * float(e.get("line_height", 1.3))
        c.setFont(font, size)
        c.setFillColor(_color(c, e.get("color")))
        lines = []
        for raw in fill(e.get("text", ""), ctx).split("\n"):
            if not raw.strip() and e.get("skip_empty", True) and "{" in e.get("text", ""):
                continue
            lines.extend(simpleSplit(raw, font, size, w) or [""])
        # bos degerli satirlari ("VAT No: ") temizle
        lines = [ln for ln in lines if not re.fullmatch(r"\s*[^:\n]{1,30}:\s*", ln)]
        cy = Y(y) - size
        for ln in lines:
            align = e.get("align", "left")
            if align == "right":
                c.drawRightString(x + w, cy, ln)
            elif align == "center":
                c.drawCentredString(x + w / 2, cy, ln)
            else:
                c.drawString(x, cy, ln)
            cy -= lh
    elif t == "image":
        data = images.get(e.get("source")) if e.get("source") else images.get(e.get("file_id"))
        if data:
            try:
                img = ImageReader(io.BytesIO(data))
                c.drawImage(img, x, Y(y + float(e.get("h", 20))), float(e.get("w", 40)) * mm, float(e.get("h", 20)) * mm,
                            preserveAspectRatio=True, anchor="nw", mask="auto")
            except Exception:
                pass
    elif t == "line":
        c.setStrokeColor(_color(c, e.get("color")))
        c.setLineWidth(float(e.get("width", 0.5)))
        c.line(x, Y(y), float(e.get("x2", e.get("x", 0))) * mm, Y(float(e.get("y2", e.get("y", 0))) + shift))
    elif t == "rect":
        w, h = float(e.get("w", 10)) * mm, float(e.get("h", 10)) * mm
        fill_c = e.get("fill")
        stroke = e.get("stroke")
        if fill_c:
            c.setFillColor(_color(c, fill_c))
        if stroke:
            c.setStrokeColor(_color(c, stroke))
            c.setLineWidth(float(e.get("width", 0.5)))
        c.roundRect(x, Y(y) - h, w, h, float(e.get("radius", 0)) * mm, stroke=1 if stroke else 0, fill=1 if fill_c else 0)


def draw_table(c, e, rows, style, Y, max_y):
    """Tabloyu cizer; bitis y (mm) ve eklenen sayfa sayisini dondurur."""
    size = float(e.get("size", 9))
    cols = e.get("columns") or []
    x0 = float(e.get("x", 15))
    total_w = sum(float(col.get("width", 20)) for col in cols) or 1
    scale = float(e.get("w", total_w)) / total_w
    widths = [float(col.get("width", 20)) * scale for col in cols]
    pad = 1.6
    lh = size * 1.25 / mm  # satir yuksekligi mm
    y = float(e.get("y", 80))
    pages = 0

    def header(yy):
        hh = lh + 2 * pad
        if e.get("header_fill"):
            c.setFillColor(_color(c, e["header_fill"]))
            c.rect(x0 * mm, Y(yy + hh), sum(widths) * mm, hh * mm, stroke=0, fill=1)
        c.setFont("DejaVu-Bold", size)
        c.setFillColor(_color(c, e.get("header_color", "#111827")))
        xx = x0
        for col, w in zip(cols, widths):
            _cell_text(c, col.get("label", ""), xx, w, yy + pad, size, col.get("align", "left"), Y)
            xx += w
        return yy + hh

    y = header(y)
    for i, row in enumerate(rows):
        texts = [_cell(row, col, style) for col in cols]
        wrapped = [simpleSplit(t, "DejaVu", size, (w - 2 * pad) * mm) or [""] for t, w in zip(texts, widths)]
        rh = max(len(wl) for wl in wrapped) * lh + 2 * pad
        if y + rh > max_y:
            c.showPage()
            pages += 1
            y = header(15)
        if e.get("zebra") and i % 2 == 1:
            c.setFillColor(_color(c, e["zebra"]))
            c.rect(x0 * mm, Y(y + rh), sum(widths) * mm, rh * mm, stroke=0, fill=1)
        c.setFont("DejaVu", size)
        c.setFillColor(_color(c, e.get("color")))
        xx = x0
        for col, w, wl in zip(cols, widths, wrapped):
            for k, ln in enumerate(wl):
                _cell_text(c, ln, xx, w, y + pad + k * lh, size, col.get("align", "left"), Y)
            xx += w
        y += rh
    c.setStrokeColor(_color(c, e.get("border", "#cbd5e1")))
    c.setLineWidth(0.6)
    c.line(x0 * mm, Y(y), (x0 + sum(widths)) * mm, Y(y))
    return y + 2, pages


def _cell_text(c, text, x, w, y_top, size, align, Y):
    base = Y(y_top) - size * 0.95
    pad = 1.6
    if align == "right":
        c.drawRightString((x + w - pad) * mm, base, text)
    elif align == "center":
        c.drawCentredString((x + w / 2) * mm, base, text)
    else:
        c.drawString((x + pad) * mm, base, text)


SAMPLE_DOC = {
    "number": "NRP-126", "date": "2026-12-03", "currency": "EUR", "module": "copper", "payment_term": "CAD",
    "customer": {"company": "Örnek Müşteri GmbH", "address": "Musterstraße 1", "city": "Berlin", "country": "Germany",
                 "vat_no": "DE123456789"},
    "shipment": {"delivery_term": "EXW - Gebze", "place_of_loading": "Gebze", "origin": "Türkiye",
                 "vat_note": "VAT not charged - export.", "validity_note": "Offer valid for 3 days."},
    "subtotal": 25110.66, "vat_total": 0, "grand_total": 25110.66, "weight_kg": 2000, "notes": "",
    "lines": [{"description": "Copper Cathode Grade A", "quantity": 1000, "unit": "KG", "unit_price": 12805.33,
               "line_total": 12805.33},
              {"description": "Copper Wire Rod 8 mm", "quantity": 1000, "unit": "KG", "unit_price": 12305.33,
               "line_total": 12305.33}],
}
