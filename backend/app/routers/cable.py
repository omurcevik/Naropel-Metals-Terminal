"""Kablo modulu: hesap kitabi, parametreler, urun maliyetleri, eskalasyon ve fiyat listeleri."""
from __future__ import annotations

import io
import os
import tempfile

import openpyxl
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import cable as C
from ..db import get_db
from ..models import CalcBook, CalcChange, CalcSheet, PriceList, PriceListItem, Quote, User
from ..security import audit, require
from .quotes import calc_quote

router = APIRouter(prefix="/api/cable", tags=["kablo"])


def rt_or_404(db: Session) -> C.Runtime:
    rt = C.get_runtime(db)
    if not rt:
        raise HTTPException(404, "Kablo hesap kitabı yüklenmemiş. Ayarlar > Kablo bölümünden Excel dosyasını içe aktarın.")
    return rt


# ---- Kitap ---------------------------------------------------------------------------------------
@router.get("/book")
def book_info(db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    b = db.scalar(select(CalcBook).where(CalcBook.active).order_by(CalcBook.id.desc()))
    if not b:
        return {"loaded": False}
    sheets = db.execute(select(CalcSheet.name, CalcSheet.kind, CalcSheet.hidden, CalcSheet.max_row, CalcSheet.max_col,
                               CalcSheet.position).where(CalcSheet.book_id == b.id).order_by(CalcSheet.position)).all()
    return {"loaded": True, "id": b.id, "name": b.name, "source": b.source_filename,
            "updated_at": b.updated_at.isoformat() if b.updated_at else None, "config": b.config,
            "scenarios": C.SCENARIOS,
            "sheets": [{"name": s.name, "kind": s.kind, "hidden": s.hidden, "rows": s.max_row, "cols": s.max_col} for s in sheets]}


@router.post("/import")
async def import_book(file: UploadFile = File(...), name: str = Form(""), db: Session = Depends(get_db),
                      user: User = Depends(require("cable", True))):
    if not file.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "Yalnızca .xlsx / .xlsm dosyası yüklenebilir")
    data = await file.read()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, os.path.basename(file.filename))
        with open(path, "wb") as fh:
            fh.write(data)
        try:
            b = C.import_workbook(db, path, name or file.filename, user.display_username)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"Dosya okunamadı: {e}") from None
    audit(db, user, "create", "calc_book", b.id, f"Kablo hesap kitabı içe aktarıldı: {b.name}")
    db.commit()
    return book_info(db, user)


@router.put("/config")
def save_config(data: dict, db: Session = Depends(get_db), user: User = Depends(require("cable", True))):
    b = db.scalar(select(CalcBook).where(CalcBook.active).order_by(CalcBook.id.desc()))
    if not b:
        raise HTTPException(404, "Hesap kitabı yok")
    cfg = dict(b.config or {})
    for k in ("params", "cost_sheets", "fx", "finance", "default_scenario", "default_payment_rule", "default_margin",
              "margins", "payment_rules", "currency"):
        if k in data:
            cfg[k] = data[k]
    for p in cfg.get("params", []):
        sheet, cell = C.split_ref(p.get("ref", ""))
        try:
            C.a1(cell)
        except ValueError:
            raise HTTPException(422, f"Parametre adresi geçersiz: {p.get('ref')}") from None
    b.config = cfg
    audit(db, user, "update", "calc_book", b.id, "Kablo ayarları güncellendi")
    db.commit()
    C.invalidate_runtime()
    return cfg


# ---- Sayfalar ------------------------------------------------------------------------------------
@router.get("/sheets/{name}")
def sheet_window(name: str, r1: int = 1, r2: int = 60, c1: int = 1, c2: int = 30, db: Session = Depends(get_db),
                 user: User = Depends(require("cable"))):
    rt = rt_or_404(db)
    r2, c2 = min(r2, r1 + 300), min(c2, c1 + 80)
    with rt.lock:
        try:
            sh = rt.book.sheet(name)
        except Exception:
            raise HTTPException(404, "Sayfa bulunamadı") from None

        def read():
            cells = []
            for (r, c), raw in sh.cells.items():
                if r1 <= r <= r2 and c1 <= c <= c2:
                    f = raw.text if isinstance(raw, C.Formula) else None
                    cells.append([r, c, C.jsonable(rt.book.value(sh.name, r, c)), f])
            return cells
        cells = C.run_deep(read)
    return {"name": sh.name, "max_row": sh.max_row, "max_col": sh.max_col, "r1": r1, "r2": r2, "c1": c1, "c2": c2,
            "cells": sorted(cells)}


@router.put("/sheets/{name}/cells")
def edit_cells(name: str, data: dict, db: Session = Depends(get_db), user: User = Depends(require("cable", True))):
    """data: {cells: [{ref: "D5", value: "13.000" | "=D5*2" | ""}], reason}"""
    rt = rt_or_404(db)
    items = data.get("cells") or []
    if not items:
        raise HTTPException(422, "Değişiklik yok")
    with rt.lock:
        try:
            sh = rt.book.sheet(name)
        except Exception:
            raise HTTPException(404, "Sayfa bulunamadı") from None
        changes = []
        for it in items:
            try:
                r, c = C.a1(it["ref"])
            except (KeyError, ValueError):
                raise HTTPException(422, f"Geçersiz hücre: {it.get('ref')}") from None
            new = C.coerce_input(it.get("value"))
            old = rt.raw(sh.name, r, c)
            changes.append((r, c, new))
            db.add(CalcChange(username=user.display_username, sheet=sh.name, cell=C.ref_of(r, c),
                              old="" if old is None else str(old), new="" if new in (None, "") else str(new),
                              reason=data.get("reason", "")))
        rt.set_cells(sh.name, changes)
        C.persist_cells(db, rt, {sh.name})
    audit(db, user, "update", "calc_sheet", sh.name, f"{sh.name}: {len(changes)} hücre değişti")
    db.commit()
    return {"ok": True, "changed": len(changes)}


@router.get("/changes")
def changes(limit: int = 300, db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    rows = db.scalars(select(CalcChange).order_by(CalcChange.id.desc()).limit(min(limit, 3000)))
    return [{"at": x.at.isoformat(), "username": x.username, "sheet": x.sheet, "cell": x.cell, "old": x.old, "new": x.new,
             "reason": x.reason} for x in rows]


# ---- Parametreler --------------------------------------------------------------------------------
def params_with_values(rt: C.Runtime) -> list[dict]:
    def read():
        out = []
        for p in rt.config.get("params", []):
            sheet, cell = C.split_ref(p["ref"])
            r, c = C.a1(cell)
            try:
                raw = rt.raw(sheet, r, c)
                v = C.jsonable(rt.val(p["ref"]))
            except Exception:  # noqa: BLE001
                raw, v = None, "#REF!"
            out.append({**p, "value": v, "formula": raw if isinstance(raw, str) and raw.startswith("=") else None})
        return out
    return C.run_deep(read)


@router.get("/params")
def params(db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    rt = rt_or_404(db)
    with rt.lock:
        return {"params": params_with_values(rt), "payment_rules": rt.payment_rules(), "finance": rt.finance(), "fx": rt.fx()}


def _apply_overrides(rt: C.Runtime, overrides: dict) -> dict[str, list]:
    """{param_key | 'Sayfa!A1': deger} -> sayfa bazinda degisiklik listesi."""
    pmap = {p["key"]: p["ref"] for p in rt.config.get("params", [])}
    by_sheet: dict[str, list] = {}
    for k, v in (overrides or {}).items():
        ref = pmap.get(k) or (k if "!" in k else None)
        if not ref:
            raise HTTPException(422, f"Bilinmeyen parametre: {k}")
        sheet, cell = C.split_ref(ref)
        r, c = C.a1(cell)
        by_sheet.setdefault(rt.book.sheet(sheet).name, []).append((r, c, C.coerce_input(v)))
    return by_sheet


@router.put("/params")
def save_params(data: dict, db: Session = Depends(get_db), user: User = Depends(require("cable", True))):
    """data: {values: {lme_cu: 13200, ...}, reason}"""
    rt = rt_or_404(db)
    with rt.lock:
        by_sheet = _apply_overrides(rt, data.get("values") or {})
        for sheet, changes in by_sheet.items():
            for r, c, v in changes:
                db.add(CalcChange(username=user.display_username, sheet=sheet, cell=C.ref_of(r, c),
                                  old=str(rt.raw(sheet, r, c) or ""), new=str(v), reason=data.get("reason", "Parametre")))
            rt.set_cells(sheet, changes)
        C.persist_cells(db, rt, set(by_sheet))
        audit(db, user, "update", "cable_params", "", ", ".join(f"{k}={v}" for k, v in (data.get("values") or {}).items()))
        db.commit()
        return {"params": params_with_values(rt)}


# ---- Urunler ve maliyet --------------------------------------------------------------------------
def product_view(rt, p, scenario, payment_rule, currency, rules, fin, fx):
    try:
        oc = rt.offer_cost(p, scenario, payment_rule, currency=currency, rules=rules, fin=fin, fx=fx)
    except ValueError:
        return None
    margin = rt.margin_for(p)
    price = oc["unit_cost"] / (1 - margin / 100) if margin < 100 else oc["unit_cost"]
    return {"key": p["key"], "design": p["design"], "code": p["code"], "product": p["product"], "cores": p["cores"],
            "section": p["section"], "conductor_class": p["conductor_class"], "weight_kg_km": p["weight_kg_km"],
            "conductor_kg_km": p["conductor_kg_km"], "outer_diameter": p.get("outer_diameter"),
            "base_cost": p["costs"].get(scenario), "costs": p["costs"], "unit_cost": round(oc["unit_cost"], 6),
            "margin": margin, "price": round(price, 6), "currency": currency}


@router.get("/products")
def products(design: str = "", q: str = "", scenario: str = "", payment_rule: str = "", currency: str = "USD",
             limit: int = 500, offset: int = 0, db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    rt = rt_or_404(db)
    scenario = scenario or rt.config.get("default_scenario", "RR")
    with rt.lock:
        items = rt.products()
        rules, fin, fx = rt.payment_rules(), rt.finance(), rt.fx()
    if design:
        items = [p for p in items if p["design"] == design.upper()]
    if q:
        terms = q.lower().split()
        items = [p for p in items if all(t in f"{p['code']} {p['product']} {p['section']}".lower() for t in terms)]
    total = len(items)
    page = [v for p in items[offset:offset + min(limit, 5000)]
            if (v := product_view(rt, p, scenario, payment_rule, currency, rules, fin, fx))]
    designs = sorted({p["design"] for p in rt.products()})
    return {"total": total, "items": page, "designs": designs, "scenario": scenario, "currency": currency}


@router.post("/line-cost")
def line_cost(data: dict, db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    """Kablo teklif satiri icin birim maliyet (metre basina, teklif para biriminde)."""
    rt = rt_or_404(db)
    with rt.lock:
        p = rt.product(data.get("key", ""))
        if not p:
            raise HTTPException(404, "Ürün bulunamadı")
        try:
            oc = rt.offer_cost(p, data.get("scenario") or rt.config.get("default_scenario", "RR"), data.get("payment_rule"),
                               float(data.get("pack_pct") or 0), float(data.get("freight_pct") or 0),
                               data.get("currency", "USD"))
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    current = db.scalar(select(PriceList.id).where(PriceList.is_current))
    return {**oc, "key": p["key"], "description": f"{p['product']} {p['section']}".strip(), "code": p["code"],
            "weight_kg_km": p["weight_kg_km"], "conductor_kg_km": p["conductor_kg_km"], "margin": rt.margin_for(p),
            "price_list_id": current}


# ---- Eskalasyon ----------------------------------------------------------------------------------
def _snapshot(rt: C.Runtime) -> dict:
    return {p["key"]: p for p in rt.products()}


def _summary(old: dict, new: dict, scenario: str, limit=200):
    rows, changes = [], []
    for k, n in new.items():
        o = old.get(k)
        oc, nc = (o or {}).get("costs", {}).get(scenario), n["costs"].get(scenario)
        if oc and nc:
            pct = (nc / oc - 1) * 100
            changes.append(pct)
            rows.append({"key": k, "code": n["code"], "product": n["product"], "section": n["section"], "design": n["design"],
                         "old": oc, "new": nc, "change_pct": round(pct, 3)})
    rows.sort(key=lambda x: -abs(x["change_pct"]))
    avg = sum(changes) / len(changes) if changes else 0
    by_design = {}
    for r in rows:
        d = by_design.setdefault(r["design"], [0, 0.0])
        d[0] += 1
        d[1] += r["change_pct"]
    return {"count": len(rows), "avg_change_pct": round(avg, 3),
            "min_change_pct": round(min(changes), 3) if changes else 0, "max_change_pct": round(max(changes), 3) if changes else 0,
            "by_design": {k: {"count": v[0], "avg_change_pct": round(v[1] / v[0], 3)} for k, v in by_design.items()},
            "rows": rows[:limit]}


@router.post("/escalation/preview")
def escalation_preview(data: dict, db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    """Parametre degisikliginin maliyetlere etkisi; kitap kalici olarak degismez."""
    rt = rt_or_404(db)
    scenario = data.get("scenario") or rt.config.get("default_scenario", "RR")
    with rt.lock:
        old = _snapshot(rt)
        by_sheet = _apply_overrides(rt, data.get("overrides") or {})
        if not by_sheet:
            raise HTTPException(422, "Değiştirilecek parametre girin")
        backup = {s: [(r, c, rt.raw(s, r, c)) for r, c, _ in ch] for s, ch in by_sheet.items()}
        try:
            for s, ch in by_sheet.items():
                rt.set_cells(s, ch)
            new = _snapshot(rt)
        finally:
            for s, ch in backup.items():
                rt.set_cells(s, ch)
            rt._products = list(old.values())
    return _summary(old, new, scenario, int(data.get("limit", 200)))


@router.post("/escalation/publish")
def escalation_publish(data: dict, db: Session = Depends(get_db), user: User = Depends(require("cable", True))):
    """Parametreleri kalici uygular, yeni fiyat listesi surumu yayinlar, istenirse acik teklifleri gunceller."""
    rt = rt_or_404(db)
    scenario = data.get("scenario") or rt.config.get("default_scenario", "RR")
    with rt.lock:
        old = _snapshot(rt)
        by_sheet = _apply_overrides(rt, data.get("overrides") or {})
        for s, ch in by_sheet.items():
            for r, c, v in ch:
                db.add(CalcChange(username=user.display_username, sheet=s, cell=C.ref_of(r, c),
                                  old=str(rt.raw(s, r, c) or ""), new=str(v), reason=data.get("name") or "Eskalasyon"))
            rt.set_cells(s, ch)
        if by_sheet:
            C.persist_cells(db, rt, set(by_sheet))
        new = _snapshot(rt)
        rules, fin, fx = rt.payment_rules(), rt.finance(), rt.fx()
        pl = _create_price_list(db, rt, new, scenario, data, user, rules, fin, fx)
        summary = _summary(old, new, scenario, 50)
        repriced = _reprice_quotes(db, rt, new, pl, rules, fin, fx) if data.get("reprice_quotes") else []
    audit(db, user, "create", "price_list", pl.id,
          f"Fiyat listesi v{pl.version} yayınlandı (ortalama %{summary['avg_change_pct']}), {len(repriced)} teklif güncellendi")
    db.commit()
    return {"price_list": pl_dict(pl), "summary": summary, "repriced_quotes": repriced}


def _create_price_list(db, rt, products: dict, scenario, data, user, rules, fin, fx) -> PriceList:
    version = (db.scalar(select(func.max(PriceList.version))) or 0) + 1
    for p in db.scalars(select(PriceList).where(PriceList.is_current)):
        p.is_current = False
    params = {x["key"]: x["value"] for x in params_with_values(rt)}
    pl = PriceList(version=version, name=data.get("name") or f"Fiyat Listesi v{version}", created_by=user.display_username,
                   params={"values": params, "scenario": scenario, "payment_rule": data.get("payment_rule")
                           or rt.config.get("default_payment_rule", "CASH"), "fx": fx},
                   note=data.get("note", ""), is_current=True)
    db.add(pl)
    db.flush()
    for p in products.values():
        v = product_view(rt, p, scenario, pl.params["payment_rule"], "USD", rules, fin, fx)
        if not v:
            continue
        db.add(PriceListItem(price_list_id=pl.id, key=p["key"], design=p["design"], code=p["code"],
                             product=str(p["product"] or ""), cross_section=str(p["section"] or ""),
                             weight_kg_km=p["weight_kg_km"] or 0, conductor_kg_km=p["conductor_kg_km"] or 0,
                             costs={**p["costs"], "offer": v["unit_cost"], "margin": v["margin"]},
                             price=v["price"], currency="USD"))
    db.flush()
    return pl


def _reprice_quotes(db, rt, products, pl, rules, fin, fx) -> list[dict]:
    out = []
    for q in db.scalars(select(Quote).where(Quote.module == "cable", Quote.status.in_(("draft", "sent")))):
        lines, changed = [], False
        for ln in q.lines:
            d = {"quantity": ln.quantity, "unit_cost": ln.unit_cost, "margin_type": ln.margin_type,
                 "margin_value": ln.margin_value, "discount_percent": ln.discount_percent, "manual_price": ln.manual_price,
                 "extra": ln.extra or {}}
            p = products.get(ln.cable_key)
            ex = ln.extra or {}
            if p and ln.manual_price is None:
                try:
                    oc = rt.offer_cost(p, ex.get("scenario") or "RR", ex.get("payment_rule"), float(ex.get("pack_pct") or 0),
                                       float(ex.get("freight_pct") or 0), q.currency, rules, fin, fx)
                    d["unit_cost"] = oc["unit_cost"]
                    changed = changed or abs(oc["unit_cost"] - ln.unit_cost) > 1e-9
                except ValueError:
                    pass
            lines.append((ln, d))
        if not changed:
            continue
        old_total = q.subtotal
        totals = calc_quote("cable", [d for _, d in lines], q.vat_mode, q.vat_rate)
        for ln, d in lines:
            ln.unit_cost, ln.unit_price, ln.line_total, ln.weight_kg = d["unit_cost"], d["unit_price"], d["line_total"], d["weight_kg"]
        for k in ("subtotal", "vat_total", "grand_total", "cost_total", "weight_kg"):
            setattr(q, k, totals[k])
        q.price_list_id = pl.id
        hist = list((q.extra or {}).get("escalations", []))
        hist.append({"price_list": pl.version, "at": pl.created_at.isoformat() if pl.created_at else "",
                     "old_total": old_total, "new_total": q.subtotal})
        q.extra = {**(q.extra or {}), "escalations": hist}
        out.append({"id": q.id, "number": q.number, "old_total": old_total, "new_total": q.subtotal, "currency": q.currency})
    return out


# ---- Fiyat listeleri -----------------------------------------------------------------------------
def pl_dict(p: PriceList):
    return {"id": p.id, "version": p.version, "name": p.name, "created_at": p.created_at.isoformat() if p.created_at else None,
            "created_by": p.created_by, "params": p.params, "note": p.note, "is_current": p.is_current}


@router.get("/price-lists")
def price_lists(db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    return [pl_dict(p) for p in db.scalars(select(PriceList).order_by(PriceList.version.desc()))]


@router.get("/price-lists/{pid}/items")
def price_list_items(pid: int, q: str = "", design: str = "", compare_to: int | None = None, db: Session = Depends(get_db),
                     user: User = Depends(require("cable"))):
    stmt = select(PriceListItem).where(PriceListItem.price_list_id == pid).order_by(PriceListItem.id)
    if design:
        stmt = stmt.where(PriceListItem.design == design.upper())
    items = list(db.scalars(stmt))
    if q:
        t = q.lower()
        items = [i for i in items if t in f"{i.code} {i.product} {i.cross_section}".lower()]
    prev = {}
    if compare_to:
        prev = {i.key: i.price for i in db.scalars(select(PriceListItem).where(PriceListItem.price_list_id == compare_to))}
    return [{"key": i.key, "design": i.design, "code": i.code, "product": i.product, "section": i.cross_section,
             "weight_kg_km": i.weight_kg_km, "conductor_kg_km": i.conductor_kg_km, "costs": i.costs, "price": i.price,
             "currency": i.currency, "previous": prev.get(i.key),
             "change_pct": round((i.price / prev[i.key] - 1) * 100, 3) if prev.get(i.key) else None} for i in items]


@router.get("/price-lists/{pid}/export")
def export_price_list(pid: int, currency: str = "USD", db: Session = Depends(get_db), user: User = Depends(require("cable"))):
    """Fiyat bulteni (Excel)."""
    pl = db.get(PriceList, pid)
    if not pl:
        raise HTTPException(404, "Fiyat listesi bulunamadı")
    fx = (pl.params or {}).get("fx", {"USD": 1})
    rate = fx.get(currency.upper())
    if not rate:
        raise HTTPException(422, f"{currency} kuru bu listede yok")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Fiyat Listesi"
    ws.append([f"{pl.name} (v{pl.version})"])
    ws["A1"].font = Font(bold=True, size=14)
    vals = (pl.params or {}).get("values", {})
    ws.append([f"Tarih: {pl.created_at:%d.%m.%Y}", f"LME Cu: {vals.get('lme_cu', '')}", f"LME Al: {vals.get('lme_al', '')}",
               f"Para birimi: {currency.upper()}/m"])
    ws.append([])
    head = ["Dizayn", "Kod", "Ürün", "Kesit", "Ağırlık (kg/km)", "İletken (kg/km)", f"Liste Fiyatı ({currency.upper()}/m)"]
    ws.append(head)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E79")
        c.alignment = Alignment(horizontal="center")
    for i in db.scalars(select(PriceListItem).where(PriceListItem.price_list_id == pid).order_by(PriceListItem.id)):
        ws.append([i.design, i.code, i.product, i.cross_section, round(i.weight_kg_km, 2), round(i.conductor_kg_km, 2),
                   round(i.price * rate, 4)])
    for col, w in zip("ABCDEFG", (8, 18, 24, 16, 14, 14, 18)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    buf = io.BytesIO()
    wb.save(buf)
    name = f"fiyat_listesi_v{pl.version}_{currency.upper()}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
