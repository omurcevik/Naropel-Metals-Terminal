"""Excel formul ayristirici.

Formul metnini sozdizimi agacina (AST) cevirir. Hucre referanslari, formulun bulundugu
satira gore *goreli* tutulur (R1C1 mantigi); boylece asagi kopyalanmis binlerce formul
tek bir AST'yi paylasir.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils import column_index_from_string


class ParseError(Exception):
    pass


# ---- AST dugumleri -------------------------------------------------------------------------
@dataclass(frozen=True)
class Num:
    v: float


@dataclass(frozen=True)
class Str:
    v: str


@dataclass(frozen=True)
class Bool:
    v: bool


@dataclass(frozen=True)
class Err:
    code: str


@dataclass(frozen=True)
class RowRef:
    """Satir numarasi: abs=True ise sabit, degilse formul satirina gore ofset."""
    n: int
    abs: bool


@dataclass(frozen=True)
class Ref:
    sheet: str | None          # None = formulun bulundugu sayfa
    c1: int | None             # None = tum satir (1:1)
    r1: RowRef | None          # None = tum sutun (A:F)
    c2: int | None
    r2: RowRef | None
    c1_abs: bool = True
    c2_abs: bool = True
    col_off: bool = False      # sutun goreli mi (ayni sutunda kopyalandigindan genelde gerekmez)


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Func:
    name: str
    args: tuple


@dataclass(frozen=True)
class BinOp:
    op: str
    a: object
    b: object


@dataclass(frozen=True)
class Unary:
    op: str
    a: object


@dataclass(frozen=True)
class Array:
    rows: tuple  # tuple of tuples of nodes


# ---- Referans cozumleme ---------------------------------------------------------------------
_CELL = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d+)$")
_COL = re.compile(r"^(\$?)([A-Za-z]{1,3})$")
_ROW = re.compile(r"^(\$?)(\d+)$")


def _split_sheet(text: str):
    if "!" not in text:
        return None, text
    sheet, ref = text.rsplit("!", 1)
    if sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    if sheet.startswith("+"):
        sheet = sheet[1:]
    return sheet, ref


def _part(p: str, base_row: int):
    """Tek bir referans parcasini cozer -> (col, col_abs, rowref)."""
    m = _CELL.match(p)
    if m:
        col = column_index_from_string(m.group(2).upper())
        row = int(m.group(4))
        rr = RowRef(row, True) if m.group(3) else RowRef(row - base_row, False)
        return col, bool(m.group(1)), rr, "cell"
    m = _COL.match(p)
    if m:
        return column_index_from_string(m.group(2).upper()), bool(m.group(1)), None, "col"
    m = _ROW.match(p)
    if m:
        row = int(m.group(2))
        rr = RowRef(row, True) if m.group(1) else RowRef(row - base_row, False)
        return None, True, rr, "row"
    return None


def parse_ref(text: str, base_row: int, names: set[str]):
    sheet, ref = _split_sheet(text)
    if sheet is not None and sheet.startswith("["):
        return Err("#N/A")  # baska dosyaya (kopuk) baglanti
    if ref.upper() == "#REF!" or "#REF!" in ref.upper():
        return Err("#REF!")
    parts = ref.split(":")
    if len(parts) == 1:
        p = _part(parts[0], base_row)
        if p and p[3] == "cell":
            col, cabs, rr, _ = p
            return Ref(sheet, col, rr, col, rr, cabs, cabs)
        # tanimli ad (ornek: LME_CU, BÜKÜM)
        return Name(ref.upper()) if sheet is None else Name(ref.upper())
    if len(parts) == 2:
        a, b = _part(parts[0], base_row), _part(parts[1], base_row)
        if a and b:
            if a[3] == "col" and b[3] == "col":
                return Ref(sheet, a[0], None, b[0], None, a[1], b[1])
            if a[3] == "row" and b[3] == "row":
                return Ref(sheet, None, a[2], None, b[2])
            if a[3] == "cell" and b[3] == "cell":
                return Ref(sheet, a[0], a[2], b[0], b[2], a[1], b[1])
    raise ParseError(f"Referans cozulemedi: {text}")


# ---- Ayristirici ---------------------------------------------------------------------------
_PREC = {
    "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1,
    "&": 2,
    "+": 3, "-": 3,
    "*": 4, "/": 4,
    "^": 5,
}


class _Parser:
    def __init__(self, tokens, base_row, names):
        self.t = [t for t in tokens if t.type != Token.WSPACE]
        self.i = 0
        self.base_row = base_row
        self.names = names

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def parse(self):
        node = self.expr(0)
        if self.peek() is not None:
            raise ParseError(f"Beklenmeyen simge: {self.peek().value}")
        return node

    def expr(self, min_prec):
        left = self.unary()
        while True:
            tok = self.peek()
            if tok is None or tok.type != Token.OP_IN or tok.value not in _PREC:
                break
            prec = _PREC[tok.value]
            if prec < min_prec:
                break
            self.next()
            # ^ sol birlesimli (Excel'de 2^3^2 = 64)
            right = self.expr(prec + 1)
            left = BinOp(tok.value, left, right)
        return left

    def unary(self):
        tok = self.peek()
        if tok is not None and tok.type == Token.OP_PRE:
            self.next()
            operand = self.unary()
            return operand if tok.value == "+" else Unary("-", operand)
        node = self.postfix(self.primary())
        return node

    def postfix(self, node):
        tok = self.peek()
        while tok is not None and tok.type == Token.OP_POST and tok.value == "%":
            self.next()
            node = BinOp("/", node, Num(100.0))
            tok = self.peek()
        return node

    def primary(self):
        tok = self.next()
        if tok is None:
            raise ParseError("Formul eksik")
        if tok.type == Token.OPERAND:
            if tok.subtype == Token.NUMBER:
                return Num(float(tok.value))
            if tok.subtype == Token.TEXT:
                return Str(tok.value[1:-1].replace('""', '"'))
            if tok.subtype == Token.LOGICAL:
                return Bool(tok.value.upper() == "TRUE")
            if tok.subtype == Token.ERROR:
                return Err(tok.value.upper())
            if tok.subtype == Token.RANGE:
                return parse_ref(tok.value, self.base_row, self.names)
            raise ParseError(f"Bilinmeyen operand: {tok.value}")
        if tok.type == Token.FUNC and tok.subtype == Token.OPEN:
            name = tok.value[:-1].upper().lstrip("@").replace("_XLFN.", "")
            if name == "":  # parantez grubu "("
                inner = self.expr(0)
                close = self.next()
                if close is None or close.type != Token.FUNC:
                    raise ParseError("Kapanmayan parantez")
                return inner
            args = []
            if self.peek() is not None and self.peek().type == Token.FUNC and self.peek().subtype == Token.CLOSE:
                self.next()
                return Func(name, ())
            while True:
                nxt = self.peek()
                if nxt is not None and nxt.type == Token.SEP and nxt.subtype == Token.ARG:
                    args.append(None)  # bos arguman: VLOOKUP(a,b,2,)
                else:
                    args.append(self.expr(0))
                sep = self.next()
                if sep is None:
                    raise ParseError("Kapanmayan fonksiyon")
                if sep.type == Token.FUNC and sep.subtype == Token.CLOSE:
                    break
                if not (sep.type == Token.SEP and sep.subtype == Token.ARG):
                    raise ParseError(f"Beklenmeyen ayirici: {sep.value}")
                if self.peek() is not None and self.peek().type == Token.FUNC and self.peek().subtype == Token.CLOSE:
                    self.next()
                    args.append(None)
                    break
            return Func(name, tuple(args))
        if tok.type == Token.PAREN and tok.subtype == Token.OPEN:
            # gruplama parantezi (a+b)
            inner = self.expr(0)
            close = self.next()
            if close is None or close.type != Token.PAREN or close.subtype != Token.CLOSE:
                raise ParseError("Kapanmayan parantez")
            return inner
        if tok.type == Token.ARRAY and tok.subtype == Token.OPEN:
            # dizi sabiti {1,2;3,4}
            rows, row = [], []
            while True:
                row.append(self.expr(0))
                sep = self.next()
                if sep is None:
                    raise ParseError("Kapanmayan dizi")
                if sep.type == Token.ARRAY and sep.subtype == Token.CLOSE:
                    rows.append(tuple(row))
                    break
                if sep.type == Token.SEP and sep.subtype == Token.ROW:
                    rows.append(tuple(row))
                    row = []
            return Array(tuple(rows))
        raise ParseError(f"Beklenmeyen simge: {tok.value}")


def parse(formula: str, base_row: int = 1, names: set[str] | None = None):
    """'=...' ile baslayan formulu AST'ye cevirir. base_row: formulun bulundugu satir."""
    text = formula if formula.startswith("=") else "=" + formula
    try:
        tokens = Tokenizer(text).items
    except Exception as e:  # noqa: BLE001
        raise ParseError(str(e)) from e
    return _Parser(tokens, base_row, names or set()).parse()


# Ayni formulun farkli satirlardaki kopyalarini tanimak icin goreli anahtar
_A1 = re.compile(r"(\"[^\"]*\")|(?<![A-Za-z0-9_.])(\$?[A-Z]{1,3})(\$?)(\d+)(?![0-9A-Za-z_(])")


def relative_key(formula: str, row: int) -> str:
    """Satir numaralarini goreli ofsete cevirir: =A5+B$3 (satir 5) -> =A[0]+B$3."""
    def sub(m):
        if m.group(1):
            return m.group(1)
        if m.group(3):
            return m.group(0)
        return f"{m.group(2)}[{int(m.group(4)) - row}]"
    return _A1.sub(sub, formula)
