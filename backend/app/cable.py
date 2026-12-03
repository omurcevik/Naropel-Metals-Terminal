"""Kablo maliyet servisi: Excel hesap kitabini ERP'de calistirir.

- Kitap (sayfalar + formuller + tanimli adlar) veritabaninda saklanir (CalcBook / CalcSheet).
- Bellekte tek bir hesap motoru (calc.Book) tutulur; hucre degisince yeniden hesaplanir.
- Maliyet sayfalarindaki (S1/Y2/E2_Maliyet) urun satirlari baslik adlarina gore okunur.
- Teklif maliyeti Excel'deki Teklif sayfasinin mantigiyla hesaplanir:
    maliyet = senaryo maliyeti x (1+ambalaj) x (1+nakliye) x (1+vade faktoru) x (1 + iscilik + enerji + stok finansmani + ek)
    fiyat   = maliyet / (1 - marj)
"""
from __future__ import annotations

import gzip
import json
import re
import threading

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.worksheet.formula import ArrayFormula
from sqlalchemy import select
from sqlalchemy.orm import Session

from .calc.engine import BLANK, Book, Formula, XLError
from .calc.xlsx_loader import _plain
from .models import CalcBook, CalcChange, CalcSheet, now

SCENARIOS = {"RR": "RR", "RR2": "AR", "AA": "AA (Açık)"}
_A1 = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d+)$")


# ---- Yardimcilar ---------------------------------------------------------------------------------
def a1(ref: str) -> tuple[int, int]:
    m = _A1.match(ref.strip())
    if not m:
        raise ValueError(f"Geçersiz hücre adresi: {ref}")
    return int(m.group(2)), column_index_from_string(m.group(1).upper())


def ref_of(row: int, col: int) -> str:
    return f"{get_column_letter(col)}{row}"


def split_ref(full: str) -> tuple[str, str]:
    """'Hammadde!D5' -> ('Hammadde', 'D5')"""
    sheet, _, cell = full.rpartition("!")
    return sheet.strip("'"), cell


def pack(cells: dict) -> bytes:
    return gzip.compress(json.dumps({f"{r},{c}": v for (r, c), v in cells.items()}, ensure_ascii=False).encode())


def unpack(data: bytes) -> dict:
    raw = json.loads(gzip.decompress(data).decode()) if data else {}
    out = {}
    for k, v in raw.items():
        r, c = k.split(",")
        out[(int(r), int(c))] = v
    return out


def jsonable(v):
    if v is BLANK or v is None:
        return None
    if isinstance(v, XLError):
        return v.code
    if isinstance(v, float):
        return v if v == v and v not in (float("inf"), float("-inf")) else None
    return v


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def run_deep(fn, *args, **kw):
    """Derin formul zincirleri icin buyuk yigitli bir is parcaciginda calistirir."""
    out = {}

    def target():
        try:
            out["v"] = fn(*args, **kw)
        except BaseException as e:  # noqa: BLE001
            out["e"] = e
    old = threading.stack_size()
    threading.stack_size(512 * 1024 * 1024)
    try:
        t = threading.Thread(target=target, name="naropel-calc")
        t.start()
    finally:
        threading.stack_size(old)
    t.join()
    if "e" in out:
        raise out["e"]
    return out.get("v")


# ---- Ice aktarma ---------------------------------------------------------------------------------
def sheet_kind(name: str) -> str:
    n = name.lower()
    if n.endswith("_maliyet"):
        return "cost"
    if n.startswith("teklif"):
        return "quote"
    if n in ("hammadde", "marj"):
        return "param"
    return "table"


def read_workbook(path: str) -> tuple[list[dict], dict]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
    sheets = []
    for pos, ws in enumerate(wb.worksheets):
        cells = {}
        for row in ws.iter_rows():
            for c in row:
                v = getattr(c, "value", None)
                if v is None or getattr(c, "column", None) is None:
                    continue
                if isinstance(v, ArrayFormula):
                    v = v.text
                cells[(c.row, c.column)] = _plain(v)
        sheets.append({"name": ws.title, "position": pos, "hidden": ws.sheet_state != "visible", "cells": cells,
                       "kind": sheet_kind(ws.title)})
    names = {n: dn.attr_text for n, dn in wb.defined_names.items() if dn.attr_text}
    wb.close()
    return sheets, names


def default_config(sheets: list[dict]) -> dict:
    by = {s["name"]: s for s in sheets}
    params = []

    def add(key, label, ref, group, unit="", fmt="number"):
        sheet, cell = split_ref(ref)
        if sheet in by:
            params.append({"key": key, "label": label, "ref": ref, "group": group, "unit": unit, "format": fmt})
    add("lme_cu", "LME Bakır", "Hammadde!D5", "Metal (LME)", "USD/ton")
    add("lme_al", "LME Alüminyum", "Hammadde!D6", "Metal (LME)", "USD/ton")
    add("usd_try", "USD / TL", "Hammadde!D7", "Kurlar", "TL")
    add("eur_try", "EUR / TL", "Hammadde!D8", "Kurlar", "TL")
    add("vade_aylik", "Aylık vade farkı", "Hammadde!C14", "Vade ve finansman", "oran", "percent")
    add("usd_satis", "USD satış aylık oranı", "Hammadde!D24", "Vade ve finansman", "oran", "percent")
    add("usd_alis", "USD alış aylık oranı", "Hammadde!F24", "Vade ve finansman", "oran", "percent")
    add("stok_gun", "Bakır LME finans günü", "Hammadde!C101", "Vade ve finansman", "gün")
    add("mavi_yaka", "Ortalama mavi yaka brüt maaş", "Hammadde!C96", "İşçilik ve enerji", "TL")
    add("beyaz_yaka", "Beyaz yaka işçilik oranı", "Hammadde!C98", "İşçilik ve enerji", "%")
    add("enerji", "Enerji birim fiyatı", "Hammadde!C99", "İşçilik ve enerji", "TL/kWh")
    add("gyg", "Genel yönetim gideri oranı", "Hammadde!C100", "İşçilik ve enerji", "%")
    hm = by.get("Hammadde")
    if hm:  # plastik hammadde fiyatlari: 6. satir ad, 7. satir fiyat (AI..AX)
        for col in range(column_index_from_string("AI"), column_index_from_string("AX") + 1):
            label = hm["cells"].get((6, col))
            if isinstance(label, str) and label.strip():
                add(f"plastik_{get_column_letter(col).lower()}", label.strip().title(), f"Hammadde!{get_column_letter(col)}7",
                    "Plastik hammadde", "USD/ton")
    cost_sheets = []
    for s in sheets:
        if s["kind"] != "cost":
            continue
        first = next((r for r in range(2, 40) if isinstance(s["cells"].get((r, 1)), str) and r > 5), 6)
        cost_sheets.append({"design": s["name"].split("_")[0].upper(), "sheet": s["name"], "header_row": 1, "first_row": first})
    return {
        "params": params,
        "cost_sheets": cost_sheets,
        "currency": "USD",
        "fx": {"USD_TRY": "Hammadde!C7", "EUR_TRY": "Hammadde!C8"},
        "finance": {"stock_days": "Hammadde!C101", "monthly_rate": "Hammadde!F24", "extra_ratio": 0.02},
        "payment_rules": "Payment_Rules",
        "default_scenario": "RR",
        "default_payment_rule": "CASH",
        "default_margin": 15.0,
        "margins": {},
    }


def import_workbook(db: Session, path: str, name: str, username: str = "") -> CalcBook:
    sheets, names = read_workbook(path)
    for b in db.scalars(select(CalcBook).where(CalcBook.active)):
        b.active = False
    book = CalcBook(name=name, source_filename=path.replace("\\", "/").rsplit("/", 1)[-1], names=names,
                    config=default_config(sheets), active=True)
    db.add(book)
    db.flush()
    for s in sheets:
        cells = s["cells"]
        db.add(CalcSheet(book_id=book.id, name=s["name"], position=s["position"], kind=s["kind"], hidden=s["hidden"],
                         max_row=max((r for r, _ in cells), default=0), max_col=max((c for _, c in cells), default=0),
                         cells_gz=pack(cells)))
    db.add(CalcChange(username=username, sheet="*", cell="*", new=book.source_filename, reason="Excel içe aktarıldı"))
    db.commit()
    invalidate_runtime()
    return book


# ---- Calisma zamani -----------------------------------------------------------------------------
class Runtime:
    def __init__(self, book_row: CalcBook, sheets: list[CalcSheet]):
        self.book_id = book_row.id
        self.stamp = book_row.updated_at
        self.config = book_row.config or {}
        self.lock = threading.RLock()
        self.book = Book()
        self.sheet_meta = {}
        for s in sorted(sheets, key=lambda x: x.position):
            self.book.add_sheet(s.name)
        for s in sheets:
            for (r, c), v in unpack(s.cells_gz).items():
                self.book.set_cell(s.name, r, c, v)
            self.sheet_meta[s.name] = {"name": s.name, "kind": s.kind, "hidden": s.hidden, "position": s.position}
        for n, ref in (book_row.names or {}).items():
            self.book.define_name(n, ref)
        self._products = None
        self._headers = {}

    # -- okuma --
    def val(self, ref: str):
        sheet, cell = split_ref(ref)
        r, c = a1(cell)
        return self.book.value(self.book.sheet(sheet).name, r, c)

    def raw(self, sheet: str, r: int, c: int):
        v = self.book.sheet(sheet).cells.get((r, c))
        return v.text if isinstance(v, Formula) else v

    def headers(self, sheet: str, row: int) -> dict:
        key = (sheet, row)
        if key not in self._headers:
            sh = self.book.sheet(sheet)
            out = {}
            for c in range(1, sh.max_col + 1):
                v = self.book.value(sh.name, row, c)
                if isinstance(v, str) and v.strip() and v not in out:
                    out[v] = c
            self._headers[key] = out
        return self._headers[key]

    def invalidate(self):
        self.book.invalidate()
        self._products = None
        self._headers = {}

    # -- urunler --
    def products(self) -> list[dict]:
        if self._products is None:
            self._products = run_deep(self._compute_products)
        return self._products

    def _compute_products(self) -> list[dict]:
        out, seen = [], set()
        for cs in self.config.get("cost_sheets", []):
            sh = self.book.sheet(cs["sheet"])
            h = self.headers(sh.name, cs.get("header_row", 1))

            def col(label, _h=h):
                return _h.get(label)
            cols = {"product": col("ÜRÜN"), "cores": col("DAMAR SAYISI"), "section": col("Kesit"),
                    "conductor_class": col("İletken Malzemesi Sınıf ") or col("İletken Malzemesi Sınıf"),
                    "conductor_material": col("İletken Malzemesi"), "insulation": col("İzole Malzemesi"),
                    "sheath": col("Dış Kılıf Malzemesi"), "outer_diameter": col("Final Çap"),
                    "weight": col("Genel Toplam"), "conductor_kg": col("İletken Ağırlık"),
                    "labour": col("Mavi Yaka İşçilik Oranı"), "energy": col("Enerji Oranı")}
            cost_cols = {sc: col("^Teklif Maliyeti" + sc) for sc in SCENARIOS}
            raw_cols = {sc: col("Hammadde Saf Maliyet" + sc) for sc in SCENARIOS}
            for r in range(cs.get("first_row", 6), sh.max_row + 1):
                code = self.book.value(sh.name, r, 1)
                if code is BLANK or isinstance(code, XLError) or code in ("", 0, 0.0):
                    continue
                code = str(code).strip()
                key = f"{cs['design']}:{code}"
                if not code or key in seen:
                    continue
                seen.add(key)

                def g(c, _r=r):
                    return jsonable(self.book.value(sh.name, _r, c)) if c else None
                row = {"key": key, "design": cs["design"], "code": code, "row": r}
                for k, c in cols.items():
                    row[k] = g(c)
                row["weight_kg_km"] = num(row.pop("weight"))
                row["conductor_kg_km"] = num(row.pop("conductor_kg"))
                row["costs"] = {sc: num(g(c)) for sc, c in cost_cols.items()}
                row["raw_costs"] = {sc: num(g(c)) for sc, c in raw_cols.items()}
                if not any(row["costs"].values()):
                    continue
                out.append(row)
        return out

    def product(self, key: str) -> dict | None:
        return next((p for p in self.products() if p["key"] == key), None)

    # -- teklif maliyeti --
    def payment_rules(self) -> list[dict]:
        name = self.config.get("payment_rules", "Payment_Rules")
        node = self.book.names.get(name.upper())
        rules = []
        if node is None:
            return [{"key": "CASH", "label": "Peşin", "factor": 0.0}]

        def read():
            rv = self.book.eval(node, "", 1, 1)
            for row in rv.rows():
                k = jsonable(row[0])
                if k in (None, "") or (isinstance(k, str) and k.startswith("Payment")):
                    continue
                key = str(int(k)) if isinstance(k, float) and k.is_integer() else str(k)
                label = jsonable(row[3]) if len(row) > 3 else None
                factor = num(jsonable(row[2])) if len(row) > 2 else 0
                rules.append({"key": key, "label": label or key, "factor": factor or 0.0})
            return rules
        return run_deep(read)

    def finance(self) -> dict:
        f = self.config.get("finance", {})
        days = num(jsonable(self.val(f["stock_days"]))) if f.get("stock_days") else 0
        rate = num(jsonable(self.val(f["monthly_rate"]))) if f.get("monthly_rate") else 0
        return {"stock_days": days or 0, "monthly_rate": rate or 0, "extra_ratio": float(f.get("extra_ratio", 0))}

    def fx(self) -> dict:
        out = {"USD": 1.0}
        fx = self.config.get("fx", {})
        usd = num(jsonable(self.val(fx["USD_TRY"]))) if fx.get("USD_TRY") else None
        eur = num(jsonable(self.val(fx["EUR_TRY"]))) if fx.get("EUR_TRY") else None
        if usd:
            out["TRY"] = usd
            if eur:
                out["EUR"] = usd / eur  # 1 USD = ? EUR
        return out

    def margin_for(self, product: dict) -> float:
        m = self.config.get("margins", {})
        return float(m.get(product.get("product") or "", m.get(product.get("design"), self.config.get("default_margin", 15))))

    def offer_cost(self, product: dict, scenario="RR", payment_rule=None, pack_pct=0.0, freight_pct=0.0,
                   currency="USD", rules=None, fin=None, fx=None) -> dict:
        base = (product.get("costs") or {}).get(scenario)
        if base is None:
            raise ValueError(f"{product['code']} için {scenario} senaryo maliyeti yok")
        rules = rules if rules is not None else self.payment_rules()
        fin = fin or self.finance()
        fx = fx or self.fx()
        rule = next((x for x in rules if x["key"] == str(payment_rule or self.config.get("default_payment_rule", "CASH"))),
                    rules[0] if rules else {"factor": 0, "key": "CASH", "label": "Peşin"})
        labour = float(product.get("labour") or 0) if num(product.get("labour")) is not None else 0.0
        energy = float(product.get("energy") or 0) if num(product.get("energy")) is not None else 0.0
        stock_fin = (1 + labour + energy) * fin["stock_days"] * fin["monthly_rate"] / 30
        overhead = labour + energy + stock_fin + fin["extra_ratio"]
        cost_usd = base * (1 + pack_pct / 100) * (1 + freight_pct / 100) * (1 + rule["factor"]) * (1 + overhead)
        rate = fx.get(currency.upper())
        if rate is None:
            raise ValueError(f"{currency} için kur bulunamadı")
        return {"unit_cost": cost_usd * rate, "unit_cost_usd": cost_usd, "base_usd": base, "payment_rule": rule["key"],
                "payment_factor": rule["factor"], "labour": labour, "energy": energy, "stock_finance": stock_fin,
                "extra_ratio": fin["extra_ratio"], "overhead": overhead, "currency": currency.upper(), "fx": rate}

    # -- yazma --
    def set_cells(self, sheet: str, changes: list[tuple[int, int, object]]):
        sh = self.book.sheet(sheet)
        for r, c, v in changes:
            if v in (None, ""):
                sh.cells.pop((r, c), None)
            else:
                self.book.set_cell(sh.name, r, c, v)
        self.invalidate()

    def sheet_cells(self, sheet: str) -> dict:
        sh = self.book.sheet(sheet)
        return {k: (v.text if isinstance(v, Formula) else v) for k, v in sh.cells.items()}


_RUNTIME: Runtime | None = None
_RT_LOCK = threading.Lock()


def invalidate_runtime():
    global _RUNTIME
    with _RT_LOCK:
        _RUNTIME = None


def get_runtime(db: Session) -> Runtime | None:
    global _RUNTIME
    book = db.scalar(select(CalcBook).where(CalcBook.active).order_by(CalcBook.id.desc()))
    if not book:
        return None
    with _RT_LOCK:
        if _RUNTIME is None or _RUNTIME.book_id != book.id or _RUNTIME.stamp != book.updated_at:
            sheets = list(db.scalars(select(CalcSheet).where(CalcSheet.book_id == book.id)))
            _RUNTIME = Runtime(book, sheets)
        return _RUNTIME


def coerce_input(text):
    """Kullanicinin girdigi metni hucre degerine cevirir (Turkce ondalik virgul destekli)."""
    if text is None or isinstance(text, (int, float, bool)):
        return float(text) if isinstance(text, int) and not isinstance(text, bool) else text
    s = str(text).strip()
    if s.startswith("="):
        return s
    t = s.replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+,\d+", t):
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return s


def persist_cells(db: Session, rt: Runtime, sheets: set[str]):
    book = db.get(CalcBook, rt.book_id)
    for name in sheets:
        row = db.scalar(select(CalcSheet).where(CalcSheet.book_id == rt.book_id, CalcSheet.name == rt.book.sheet(name).name))
        cells = rt.sheet_cells(name)
        row.cells_gz = pack(cells)
        row.max_row = max((r for r, _ in cells), default=0)
        row.max_col = max((c for _, c in cells), default=0)
    book.updated_at = now()
    db.flush()
    rt.stamp = book.updated_at
