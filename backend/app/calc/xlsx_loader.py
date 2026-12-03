"""Excel (.xlsx/.xlsm) dosyasini hesap motoruna yukler."""
from __future__ import annotations

import datetime as dt

import openpyxl
from openpyxl.worksheet.formula import ArrayFormula

from .engine import Book


def _plain(v):
    if isinstance(v, (dt.datetime, dt.date)):
        base = dt.datetime(1899, 12, 30)
        if isinstance(v, dt.date) and not isinstance(v, dt.datetime):
            v = dt.datetime(v.year, v.month, v.day)
        return (v - base).total_seconds() / 86400.0
    if isinstance(v, int) and not isinstance(v, bool):
        return float(v)
    return v


def load_book(path: str, sheets: list[str] | None = None) -> Book:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
    book = Book()
    for ws in wb.worksheets:
        book.add_sheet(ws.title)
    for ws in wb.worksheets:
        if sheets and ws.title not in sheets:
            continue
        for row in ws.iter_rows():
            for c in row:
                v = getattr(c, "value", None)
                if v is None or getattr(c, "column", None) is None:
                    continue
                if isinstance(v, ArrayFormula):
                    v = v.text
                book.set_cell(ws.title, c.row, c.column, _plain(v))
    for name, dn in wb.defined_names.items():
        if dn.attr_text:
            book.define_name(name, dn.attr_text)
    wb.close()
    return book


def load_cached(path: str, sheets: list[str] | None = None) -> dict:
    """Excel'in son hesapladigi degerler: {(sayfa, satir, sutun): deger}."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)
    out = {}
    for ws in wb.worksheets:
        if sheets and ws.title not in sheets:
            continue
        for row in ws.iter_rows():
            for c in row:
                v = getattr(c, "value", None)
                if v is not None and getattr(c, "column", None) is not None:
                    out[(ws.title, c.row, c.column)] = _plain(v)
    wb.close()
    return out
