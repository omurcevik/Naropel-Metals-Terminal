"""Hesap motoru birim testleri (Excel davranisi)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.calc.engine import Book, XLError  # noqa: E402


def make():
    b = Book()
    b.add_sheet("S")
    b.add_sheet("T")
    return b


def test_arithmetic_and_precedence():
    b = make()
    b.set_cell("S", 1, 1, "=2+3*4^2")
    b.set_cell("S", 1, 2, "=-2^2")
    b.set_cell("S", 1, 3, "=(1+2)*3")
    b.set_cell("S", 1, 4, "=50%")
    assert b.value("S", 1, 1) == 50
    assert b.value("S", 1, 2) == 4  # Excel: tekli eksi once
    assert b.value("S", 1, 3) == 9
    assert b.value("S", 1, 4) == 0.5


def test_relative_rows_share_ast():
    b = make()
    for r in range(1, 101):
        b.set_cell("S", r, 1, float(r))
        b.set_cell("S", r, 2, f"=A{r}*2+PI()*0")
    assert b.value("S", 57, 2) == 114
    assert len(b._ast_cache) == 1


def test_roundup_and_round_excel_semantics():
    b = make()
    b.set_cell("S", 1, 1, "=ROUNDUP(2.341,2)")
    b.set_cell("S", 1, 2, "=ROUND(2.675,2)")       # ikili kayan nokta tuzagi: Excel 2.68
    b.set_cell("S", 1, 3, "=ROUNDDOWN(-2.349,2)")
    assert b.value("S", 1, 1) == 2.35
    assert b.value("S", 1, 2) == 2.68
    assert b.value("S", 1, 3) == -2.34


def test_concat_uses_decimal_comma():
    b = make()
    b.set_cell("S", 1, 1, 1.5)
    b.set_cell("S", 1, 2, '=CONCATENATE("S1",A1,"Class - 1")')
    b.set_cell("S", 1, 3, '="x"&3')
    assert b.value("S", 1, 2) == "S11,5Class - 1"
    assert b.value("S", 1, 3) == "x3"


def test_vlookup_exact_and_errors():
    b = make()
    rows = [("S11Class - 1", 1.15), ("S11,5Class - 1", 1.353), ("S12,5Class - 1", 1.715)]
    for i, (k, v) in enumerate(rows, start=1):
        b.set_cell("T", i, 1, k)
        b.set_cell("T", i, 2, v)
    b.set_cell("S", 1, 1, '=VLOOKUP("s11,5class - 1",T!A:B,2,0)')   # buyuk/kucuk harf duyarsiz
    b.set_cell("S", 1, 2, '=VLOOKUP("yok",T!A:B,2,FALSE)')
    b.set_cell("S", 1, 3, '=IFERROR(VLOOKUP("yok",T!A:B,2,FALSE),-1)')
    b.set_cell("S", 1, 4, '=IFNA(VLOOKUP("yok",T!A:B,2,FALSE),"bos")')
    assert b.value("S", 1, 1) == 1.353
    assert b.value("S", 1, 2) == XLError("#N/A")
    assert b.value("S", 1, 3) == -1
    assert b.value("S", 1, 4) == "bos"


def test_vlookup_approximate_and_match():
    b = make()
    for i, (k, v) in enumerate([(1, 1.0), (2, 2.0), (3, 2.16), (4, 2.42)], start=1):
        b.set_cell("T", i, 1, float(k))
        b.set_cell("T", i, 2, v)
    b.define_name("BUKUM", "T!$A$1:$B$4")
    b.set_cell("S", 1, 1, "=VLOOKUP(3.5,BUKUM,2)")
    b.set_cell("S", 1, 2, "=MATCH(4,T!A1:A4,0)")
    b.set_cell("S", 1, 3, "=INDEX(T!A1:B4,MATCH(2,T!A1:A4,0),2)")
    assert b.value("S", 1, 1) == 2.16
    assert b.value("S", 1, 2) == 4
    assert b.value("S", 1, 3) == 2.0


def test_sumproduct_array_math_and_sumifs():
    b = make()
    for c, (dens, part) in enumerate([(1.4, 58), (0.99, 32), (2.7, 60)], start=1):
        b.set_cell("T", 1, c, dens)
        b.set_cell("T", 2, c, float(part))
        b.set_cell("T", 3, c, "PVC" if c != 2 else "DOTP")
    b.set_cell("S", 1, 1, "=ROUNDUP(SUM(T!A2:C2)/SUMPRODUCT(((T!$A$1:$C$1)^-1),T!A2:C2),2)")
    b.set_cell("S", 1, 2, '=SUMIFS(T!A2:C2,T!A3:C3,"PVC")')
    expected = math.ceil(150 / (58 / 1.4 + 32 / 0.99 + 60 / 2.7) * 100) / 100
    assert b.value("S", 1, 1) == expected
    assert b.value("S", 1, 2) == 118


def test_blank_semantics_and_if():
    b = make()
    b.set_cell("S", 1, 1, '=IF(B1="",1,2)')
    b.set_cell("S", 1, 3, "=B1+1")
    b.set_cell("S", 1, 4, "=IF(1>2,5)")
    assert b.value("S", 1, 1) == 1
    assert b.value("S", 1, 3) == 1
    assert b.value("S", 1, 4) is False


def test_cycle_detection():
    b = make()
    b.set_cell("S", 1, 1, "=A2+1")
    b.set_cell("S", 2, 1, "=A1+1")
    b.value("S", 1, 1)
    assert b.cycles
