"""Excel uyumlu hesap motoru: calisma kitabi modeli ve formul degerlendirici.

- Hucreler gerektiginde (tembel) hesaplanir ve sonuc onbellege alinir.
- Asagi kopyalanmis formuller tek AST'yi paylasir (parser.relative_key).
- VLOOKUP / MATCH tam eslesme aramalari indekslenir.
- Sayidan metne ceviri Turkce Excel gibi ondalik virgul kullanir (decimal_comma=True).
"""
from __future__ import annotations

import math
import re
import sys
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_UP, ROUND_UP, Decimal

from . import parser as P

sys.setrecursionlimit(max(sys.getrecursionlimit(), 200000))


class XLError(Exception):
    """Excel hata degeri (#N/A, #VALUE! ...). Deger olarak da tasinir."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code

    def __eq__(self, other):
        return isinstance(other, XLError) and other.code == self.code

    def __hash__(self):
        return hash(self.code)

    def __repr__(self):
        return self.code


class Blank:
    _inst = None

    def __new__(cls):
        if cls._inst is None:
            cls._inst = super().__new__(cls)
        return cls._inst

    def __repr__(self):
        return "BLANK"


BLANK = Blank()
NA = XLError("#N/A")
VALUE = XLError("#VALUE!")
DIV0 = XLError("#DIV/0!")
REF = XLError("#REF!")
NAME = XLError("#NAME?")
NUM = XLError("#NUM!")


class Formula:
    __slots__ = ("text", "ast")

    def __init__(self, text, ast):
        self.text = text
        self.ast = ast


class Sheet:
    def __init__(self, name: str):
        self.name = name
        self.cells: dict[tuple[int, int], object] = {}   # (satir, sutun) -> deger | Formula
        self.max_row = 0
        self.max_col = 0

    def set(self, row: int, col: int, value):
        self.cells[(row, col)] = value
        if row > self.max_row:
            self.max_row = row
        if col > self.max_col:
            self.max_col = col


class RangeVal:
    """Tembel aralik degeri."""
    __slots__ = ("book", "sheet", "r1", "c1", "r2", "c2")

    def __init__(self, book, sheet, r1, c1, r2, c2):
        self.book, self.sheet, self.r1, self.c1, self.r2, self.c2 = book, sheet, r1, c1, r2, c2

    @property
    def nrows(self):
        return self.r2 - self.r1 + 1

    @property
    def ncols(self):
        return self.c2 - self.c1 + 1

    def get(self, i, j):  # 0 tabanli
        return self.book.value(self.sheet, self.r1 + i, self.c1 + j)

    def values(self):
        for r in range(self.r1, self.r2 + 1):
            for c in range(self.c1, self.c2 + 1):
                yield self.book.value(self.sheet, r, c)

    def column(self, j):
        return [self.book.value(self.sheet, r, self.c1 + j) for r in range(self.r1, self.r2 + 1)]

    def rows(self):
        return [[self.book.value(self.sheet, r, c) for c in range(self.c1, self.c2 + 1)]
                for r in range(self.r1, self.r2 + 1)]


# ---- Tip donusumleri ----------------------------------------------------------------------
def _fmt15(x: float) -> str:
    return format(x, ".15g")


class Book:
    def __init__(self, decimal_comma: bool = True):
        self.sheets: dict[str, Sheet] = {}
        self._sheet_key: dict[str, str] = {}
        self.names: dict[str, object] = {}       # AD -> AST (Ref / ifade)
        self.decimal_comma = decimal_comma
        self._ast_cache: dict[str, object] = {}
        self.cache: dict[tuple[str, int, int], object] = {}
        self._index: dict[tuple, dict] = {}
        self._stack: set = set()
        self.cycles: list = []
        self.engine_errors: list = []

    # -- yapi --------------------------------------------------------------------------------
    def add_sheet(self, name: str) -> Sheet:
        sh = Sheet(name)
        self.sheets[name] = sh
        self._sheet_key[name.upper()] = name
        return sh

    def sheet(self, name: str) -> Sheet:
        key = self._sheet_key.get(name.upper())
        if key is None:
            raise XLError("#REF!")
        return self.sheets[key]

    def compile(self, text: str, row: int):
        key = P.relative_key(text, row)
        ast = self._ast_cache.get(key)
        if ast is None:
            try:
                ast = P.parse(text, row)
            except P.ParseError:
                ast = P.Err("#NAME?")
            self._ast_cache[key] = ast
        return ast

    def set_cell(self, sheet: str, row: int, col: int, value):
        sh = self.sheet(sheet)
        if isinstance(value, str) and value.startswith("=") and len(value) > 1:
            value = Formula(value, self.compile(value, row))
        sh.set(row, col, value)

    def define_name(self, name: str, ref_text: str):
        try:
            self.names[name.upper()] = P.parse(ref_text, 1)
        except P.ParseError:
            self.names[name.upper()] = P.Err("#REF!")

    def invalidate(self):
        self.cache.clear()
        self._index.clear()

    # -- deger okuma -------------------------------------------------------------------------
    def value(self, sheet_name: str, row: int, col: int):
        key = (sheet_name, row, col)
        if key in self.cache:
            return self.cache[key]
        sh = self.sheets[sheet_name]
        raw = sh.cells.get((row, col), BLANK)
        if not isinstance(raw, Formula):
            return raw
        if key in self._stack:
            self.cycles.append(key)
            return 0.0
        self._stack.add(key)
        saved_ctx = getattr(self, "_array_ctx", 0)
        self._array_ctx = 0  # dizi baglami bagimli hucrelere sizmasin
        try:
            v = self.eval(raw.ast, sheet_name, row, col)
            if isinstance(v, RangeVal):
                v = self._implicit(v, row, col)
            if isinstance(v, list):  # dizi sonucu: ilk eleman
                v = v[0][0] if v and isinstance(v[0], list) else (v[0] if v else BLANK)
            if v is BLANK:
                v = 0.0
        except XLError as e:
            v = e
        except RecursionError:
            v = XLError("#CIRC!")
        except Exception as e:  # motor hatasi: hucreyi isaretle, devam et
            self.engine_errors.append((key, repr(e)[:200]))
            v = XLError("#ENGINE!")
        finally:
            self._stack.discard(key)
            self._array_ctx = saved_ctx
        self.cache[key] = v
        return v

    def _implicit(self, rv: RangeVal, row, col):
        """Aralik tek hucreye indirgenir (Excel ortuk kesisim)."""
        if rv.nrows == 1 and rv.ncols == 1:
            return rv.get(0, 0)
        if rv.ncols == 1 and rv.r1 <= row <= rv.r2:
            return self.value(rv.sheet, row, rv.c1)
        if rv.nrows == 1 and rv.c1 <= col <= rv.c2:
            return self.value(rv.sheet, rv.r1, col)
        return VALUE

    # -- degerlendirme -----------------------------------------------------------------------
    def eval(self, node, sheet, row, col):
        t = type(node)
        if t is P.Num:
            return node.v
        if t is P.Str:
            return node.v
        if t is P.Ref:
            return self._ref(node, sheet, row)
        if t is P.Func:
            fn = FUNCS.get(node.name)
            if fn is None:
                raise NAME
            return fn(self, node.args, sheet, row, col)
        if t is P.BinOp:
            return self._binop(node, sheet, row, col)
        if t is P.Unary:
            v = self.scalar(node.a, sheet, row, col)
            if isinstance(v, list):
                return _map(v, lambda x: -self.num(x))
            return -self.num(v)
        if t is P.Name:
            ast = self.names.get(node.name)
            if ast is None:
                raise NAME
            return self.eval(ast, sheet, row, col)
        if t is P.Bool:
            return node.v
        if t is P.Err:
            raise XLError(node.code)
        if t is P.Array:
            return [[self.scalar(x, sheet, row, col) for x in r] for r in node.rows]
        raise VALUE

    def _ref(self, node: P.Ref, sheet, row):
        sname = sheet if node.sheet is None else self.sheet(node.sheet).name
        sh = self.sheets[sname]

        def rr(r):
            return r.n if r.abs else row + r.n

        r1 = 1 if node.r1 is None else rr(node.r1)
        r2 = max(sh.max_row, 1) if node.r2 is None else rr(node.r2)
        c1 = 1 if node.c1 is None else node.c1
        c2 = max(sh.max_col, 1) if node.c2 is None else node.c2
        if r1 < 1 or r2 < 1:
            raise REF
        if r1 > r2:
            r1, r2 = r2, r1
        if c1 > c2:
            c1, c2 = c2, c1
        return RangeVal(self, sname, r1, c1, r2, c2)

    def scalar(self, node, sheet, row, col):
        """Dugumu tek degere (veya dizi baglaminda listeye) indirger; hatalari firlatir."""
        v = self.eval(node, sheet, row, col)
        if isinstance(v, RangeVal):
            v = self._implicit(v, row, col)
        if isinstance(v, list) and not getattr(self, "_array_ctx", 0):
            v = v[0][0] if v and isinstance(v[0], list) else (v[0] if v else BLANK)
        if isinstance(v, XLError):
            raise v
        return v

    def arg(self, node, sheet, row, col):
        """Bos arguman None; aralik RangeVal olarak kalir."""
        if node is None:
            return None
        return self.eval(node, sheet, row, col)

    # -- donusumler --------------------------------------------------------------------------
    def num(self, v):
        if isinstance(v, bool):
            return 1.0 if v else 0.0
        if isinstance(v, (int, float)):
            return float(v)
        if v is BLANK or v is None:
            return 0.0
        if isinstance(v, XLError):
            raise v
        if isinstance(v, str):
            s = v.strip()
            if s == "":
                raise VALUE
            try:
                if self.decimal_comma:
                    s2 = s.replace(".", "").replace(",", ".") if "," in s else s
                    return float(s2)
                return float(s.replace(",", ""))
            except ValueError:
                raise VALUE from None
        if isinstance(v, RangeVal):
            return self.num(v.get(0, 0))
        raise VALUE

    def text(self, v):
        if isinstance(v, str):
            return v
        if isinstance(v, bool):
            return "TRUE" if v else "FALSE"
        if isinstance(v, (int, float)):
            f = float(v)
            if f == int(f) and abs(f) < 1e15:
                return str(int(f))
            s = _fmt15(f)
            if "e" in s:
                s = format(f, ".15g")
            return s.replace(".", ",") if self.decimal_comma else s
        if v is BLANK or v is None:
            return ""
        if isinstance(v, XLError):
            raise v
        if isinstance(v, RangeVal):
            return self.text(v.get(0, 0))
        raise VALUE

    def truth(self, v):
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return v != 0
        if v is BLANK or v is None:
            return False
        if isinstance(v, str):
            if v.upper() == "TRUE":
                return True
            if v.upper() == "FALSE":
                return False
            raise VALUE
        if isinstance(v, XLError):
            raise v
        raise VALUE

    # -- ikili islemler ----------------------------------------------------------------------
    def _binop(self, node, sheet, row, col):
        a = self.eval(node.a, sheet, row, col)
        b = self.eval(node.b, sheet, row, col)
        arr = isinstance(a, (RangeVal, list)) or isinstance(b, (RangeVal, list))
        if arr and getattr(self, "_array_ctx", 0):
            A, B = _as_matrix(a), _as_matrix(b)
            return _broadcast(A, B, lambda x, y: self._op(node.op, x, y))
        if isinstance(a, RangeVal):
            a = self._implicit(a, row, col)
        if isinstance(b, RangeVal):
            b = self._implicit(b, row, col)
        if isinstance(a, list) or isinstance(b, list):
            return _broadcast(_as_matrix(a), _as_matrix(b), lambda x, y: self._op(node.op, x, y))
        return self._op(node.op, a, b)

    def _op(self, op, a, b):
        if isinstance(a, XLError):
            raise a
        if isinstance(b, XLError):
            raise b
        if op == "&":
            return self.text(a) + self.text(b)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            c = compare(a, b)
            return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]
        x, y = self.num(a), self.num(b)
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            if y == 0:
                raise DIV0
            return x / y
        if op == "^":
            if x == 0 and y < 0:
                raise DIV0
            try:
                r = x ** y
            except (OverflowError, ZeroDivisionError):
                raise NUM from None
            if isinstance(r, complex):
                raise NUM
            return float(r)
        raise VALUE

    # -- arama indeksleri --------------------------------------------------------------------
    def exact_index(self, rv: RangeVal, by_col: bool = True, j: int = 0):
        """Aralik ilk sutunu (veya satiri) icin tam eslesme indeksi: anahtar -> ilk konum."""
        key = (rv.sheet, rv.r1, rv.c1, rv.r2, rv.c2, by_col, j)
        idx = self._index.get(key)
        if idx is None:
            idx = {}
            vals = rv.column(j) if by_col else [rv.get(j, k) for k in range(rv.ncols)]
            for pos, v in enumerate(vals):
                k = lookup_key(v)
                if k is not None and k not in idx:
                    idx[k] = pos
            self._index[key] = idx
        return idx


# ---- Karsilastirma ve yardimcilar ---------------------------------------------------------
def _rank(v):
    if isinstance(v, bool):
        return 2
    if isinstance(v, str):
        return 1
    return 0


def compare(a, b) -> int:
    if a is BLANK or a is None:
        a = "" if isinstance(b, str) else (False if isinstance(b, bool) else 0.0)
    if b is BLANK or b is None:
        b = "" if isinstance(a, str) else (False if isinstance(a, bool) else 0.0)
    ra, rb = _rank(a), _rank(b)
    if ra != rb:
        return -1 if ra < rb else 1
    if ra == 1:
        a, b = a.lower(), b.lower()
    elif ra == 0:
        a, b = float(a), float(b)
    return 0 if a == b else (-1 if a < b else 1)


def lookup_key(v):
    if isinstance(v, XLError):
        return None
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        return ("n", float(v))
    if isinstance(v, str):
        return ("s", v.lower())
    if v is BLANK:
        return None
    return None


def _as_matrix(v):
    if isinstance(v, RangeVal):
        return v.rows()
    if isinstance(v, list):
        return v if (v and isinstance(v[0], list)) else [v]
    return [[v]]


def _broadcast(A, B, fn):
    rows = max(len(A), len(B))
    cols = max(len(A[0]), len(B[0]))
    out = []
    for i in range(rows):
        r = []
        for j in range(cols):
            x = A[i if len(A) > 1 else 0][j if len(A[0]) > 1 else 0]
            y = B[i if len(B) > 1 else 0][j if len(B[0]) > 1 else 0]
            try:
                r.append(fn(x, y))
            except XLError as e:
                r.append(e)
        out.append(r)
    return out


def _map(m, fn):
    return [[fn(x) for x in r] for r in m]


def _flat(book, v):
    if isinstance(v, RangeVal):
        yield from v.values()
    elif isinstance(v, list):
        for r in v:
            yield from (r if isinstance(r, list) else [r])
    else:
        yield v


def _round(x: float, digits: int, mode) -> float:
    d = Decimal(_fmt15(x))
    q = Decimal(1).scaleb(-digits)
    return float(d.quantize(q, rounding=mode))


# ---- Fonksiyonlar -------------------------------------------------------------------------
FUNCS = {}


def fn(*names):
    def deco(f):
        for n in names:
            FUNCS[n] = f
        return f
    return deco


@fn("IF", "EĞER")
def _if(b, args, s, r, c):
    cond = b.scalar(args[0], s, r, c)
    if isinstance(cond, list):
        b._array_ctx = getattr(b, "_array_ctx", 0)
        res = []
        for row_ in cond:
            rr = []
            for x in row_:
                pick = args[1] if b.truth(x) else (args[2] if len(args) > 2 else None)
                rr.append(False if pick is None and len(args) <= 2 else (b.scalar(pick, s, r, c) if pick is not None else 0.0))
            res.append(rr)
        return res
    if b.truth(cond):
        if len(args) < 2 or args[1] is None:
            return 0.0
        return b.eval(args[1], s, r, c)
    if len(args) < 3:
        return False
    if args[2] is None:
        return 0.0
    return b.eval(args[2], s, r, c)


@fn("IFERROR", "EĞERHATA")
def _iferror(b, args, s, r, c):
    try:
        v = b.eval(args[0], s, r, c)
        if isinstance(v, RangeVal):
            v = b._implicit(v, r, c)
        if isinstance(v, XLError):
            raise v
        return v
    except XLError:
        return b.eval(args[1], s, r, c) if args[1] is not None else 0.0


@fn("IFNA", "EĞERYOKSA")
def _ifna(b, args, s, r, c):
    try:
        v = b.eval(args[0], s, r, c)
        if isinstance(v, RangeVal):
            v = b._implicit(v, r, c)
        if isinstance(v, XLError):
            raise v
        return v
    except XLError as e:
        if e.code != "#N/A":
            raise
        return b.eval(args[1], s, r, c) if args[1] is not None else 0.0


@fn("CONCATENATE", "BİRLEŞTİR", "CONCAT")
def _concat(b, args, s, r, c):
    out = []
    for a in args:
        v = b.arg(a, s, r, c)
        if isinstance(v, RangeVal):
            if v.nrows == 1 and v.ncols == 1:
                v = v.get(0, 0)
            else:
                v = b._implicit(v, r, c)
        out.append(b.text(v) if v is not None else "")
    return "".join(out)


@fn("SUM", "TOPLA")
def _sum(b, args, s, r, c):
    total = 0.0
    for a in args:
        v = b.arg(a, s, r, c)
        if isinstance(v, (RangeVal, list)):
            for x in _flat(b, v):
                if isinstance(x, XLError):
                    raise x
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    total += x
        elif v is not None:
            if isinstance(v, XLError):
                raise v
            total += b.num(v)
    return total


def _nums(b, args, s, r, c):
    out = []
    for a in args:
        v = b.arg(a, s, r, c)
        if isinstance(v, (RangeVal, list)):
            for x in _flat(b, v):
                if isinstance(x, XLError):
                    raise x
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    out.append(float(x))
        elif v is not None:
            if isinstance(v, XLError):
                raise v
            out.append(b.num(v))
    return out


@fn("MAX", "MAK")
def _max(b, args, s, r, c):
    xs = _nums(b, args, s, r, c)
    return max(xs) if xs else 0.0


@fn("MIN", "MİN")
def _min(b, args, s, r, c):
    xs = _nums(b, args, s, r, c)
    return min(xs) if xs else 0.0


@fn("AVERAGE", "ORTALAMA")
def _avg(b, args, s, r, c):
    xs = _nums(b, args, s, r, c)
    if not xs:
        raise DIV0
    return sum(xs) / len(xs)


@fn("PI")
def _pi(b, args, s, r, c):
    return math.pi


def _round_fn(mode_pos, mode_neg=None):
    def f(b, args, s, r, c):
        x = b.num(b.scalar(args[0], s, r, c))
        d = int(b.num(b.scalar(args[1], s, r, c))) if len(args) > 1 and args[1] is not None else 0
        return _round(x, d, mode_pos)
    return f


FUNCS["ROUND"] = FUNCS["YUVARLA"] = _round_fn(ROUND_HALF_UP)
FUNCS["ROUNDUP"] = FUNCS["YUKARIYUVARLA"] = _round_fn(ROUND_UP)
FUNCS["ROUNDDOWN"] = FUNCS["AŞAĞIYUVARLA"] = _round_fn(ROUND_DOWN)


@fn("INT", "TAMSAYI")
def _int(b, args, s, r, c):
    return float(math.floor(b.num(b.scalar(args[0], s, r, c))))


@fn("CEILING", "TAVANAYUVARLA")
def _ceiling(b, args, s, r, c):
    x = b.num(b.scalar(args[0], s, r, c))
    m = b.num(b.scalar(args[1], s, r, c)) if len(args) > 1 else 1.0
    if m == 0:
        return 0.0
    return float(Decimal(_fmt15(x / m)).to_integral_value(ROUND_CEILING)) * m


@fn("FLOOR", "TABANAYUVARLA")
def _floor(b, args, s, r, c):
    x = b.num(b.scalar(args[0], s, r, c))
    m = b.num(b.scalar(args[1], s, r, c)) if len(args) > 1 else 1.0
    if m == 0:
        raise DIV0
    return float(Decimal(_fmt15(x / m)).to_integral_value(ROUND_FLOOR)) * m


@fn("SQRT", "KAREKÖK")
def _sqrt(b, args, s, r, c):
    x = b.num(b.scalar(args[0], s, r, c))
    if x < 0:
        raise NUM
    return math.sqrt(x)


@fn("ABS", "MUTLAK")
def _abs(b, args, s, r, c):
    return abs(b.num(b.scalar(args[0], s, r, c)))


@fn("MOD", "MOD")
def _mod(b, args, s, r, c):
    x, y = b.num(b.scalar(args[0], s, r, c)), b.num(b.scalar(args[1], s, r, c))
    if y == 0:
        raise DIV0
    return x - y * math.floor(x / y)


@fn("OR", "YADA")
def _or(b, args, s, r, c):
    for a in args:
        v = b.arg(a, s, r, c)
        for x in (_flat(b, v) if isinstance(v, (RangeVal, list)) else [v]):
            if x is BLANK or isinstance(x, str) and isinstance(v, RangeVal):
                continue
            if b.truth(x):
                return True
    return False


@fn("AND", "VE")
def _and(b, args, s, r, c):
    for a in args:
        v = b.arg(a, s, r, c)
        for x in (_flat(b, v) if isinstance(v, (RangeVal, list)) else [v]):
            if x is BLANK or isinstance(x, str) and isinstance(v, RangeVal):
                continue
            if not b.truth(x):
                return False
    return True


@fn("NOT", "DEĞİL")
def _not(b, args, s, r, c):
    return not b.truth(b.scalar(args[0], s, r, c))


@fn("LEFT", "SOLDAN")
def _left(b, args, s, r, c):
    t = b.text(b.scalar(args[0], s, r, c))
    n = int(b.num(b.scalar(args[1], s, r, c))) if len(args) > 1 and args[1] is not None else 1
    if n < 0:
        raise VALUE
    return t[:n]


@fn("RIGHT", "SAĞDAN")
def _right(b, args, s, r, c):
    t = b.text(b.scalar(args[0], s, r, c))
    n = int(b.num(b.scalar(args[1], s, r, c))) if len(args) > 1 and args[1] is not None else 1
    if n < 0:
        raise VALUE
    return t[-n:] if n else ""


@fn("MID", "PARÇAAL")
def _mid(b, args, s, r, c):
    t = b.text(b.scalar(args[0], s, r, c))
    start = int(b.num(b.scalar(args[1], s, r, c)))
    n = int(b.num(b.scalar(args[2], s, r, c)))
    if start < 1 or n < 0:
        raise VALUE
    return t[start - 1:start - 1 + n]


@fn("LEN", "UZUNLUK")
def _len(b, args, s, r, c):
    return float(len(b.text(b.scalar(args[0], s, r, c))))


@fn("TRIM", "KIRP")
def _trim(b, args, s, r, c):
    return " ".join(b.text(b.scalar(args[0], s, r, c)).split())


@fn("UPPER", "BÜYÜKHARF")
def _upper(b, args, s, r, c):
    return b.text(b.scalar(args[0], s, r, c)).upper()


@fn("VALUE", "SAYIYAÇEVİR")
def _value(b, args, s, r, c):
    return b.num(b.scalar(args[0], s, r, c))


@fn("COLUMN", "SÜTUN")
def _column(b, args, s, r, c):
    if not args or args[0] is None:
        return float(c)
    v = b.eval(args[0], s, r, c)
    if isinstance(v, RangeVal):
        return float(v.c1)
    raise VALUE


@fn("ROW", "SATIR")
def _row(b, args, s, r, c):
    if not args or args[0] is None:
        return float(r)
    v = b.eval(args[0], s, r, c)
    if isinstance(v, RangeVal):
        return float(v.r1)
    raise VALUE


@fn("ISERROR", "EHATALIYSA")
def _iserror(b, args, s, r, c):
    try:
        v = b.eval(args[0], s, r, c)
        if isinstance(v, RangeVal):
            v = b._implicit(v, r, c)
        return isinstance(v, XLError)
    except XLError:
        return True


@fn("ISNUMBER", "ESAYIYSA")
def _isnumber(b, args, s, r, c):
    try:
        v = b.scalar(args[0], s, r, c)
    except XLError:
        return False
    return isinstance(v, (int, float)) and not isinstance(v, bool)


@fn("ISBLANK", "EBOŞSA")
def _isblank(b, args, s, r, c):
    v = b.eval(args[0], s, r, c)
    if isinstance(v, RangeVal):
        v = v.get(0, 0)
    return v is BLANK


def _table(b, node, s, r, c):
    v = b.eval(node, s, r, c)
    if isinstance(v, RangeVal):
        return v
    if isinstance(v, list):
        return v
    raise NA


def _exact_match_flag(b, node, s, r, c):
    if node is None:
        return False  # bos arguman = 0 = tam eslesme
    v = b.scalar(node, s, r, c)
    return b.truth(v) if not isinstance(v, str) else True


@fn("VLOOKUP", "DÜŞEYARA")
def _vlookup(b, args, s, r, c):
    key = b.scalar(args[0], s, r, c)
    tbl = _table(b, args[1], s, r, c)
    col_i = int(b.num(b.scalar(args[2], s, r, c)))
    approx = True if len(args) < 4 else _exact_match_flag(b, args[3], s, r, c)
    if isinstance(tbl, list):
        first = [row_[0] for row_ in tbl]
        pos = _find(first, key, approx)
        if col_i < 1 or col_i > len(tbl[0]):
            raise REF
        return tbl[pos][col_i - 1]
    if col_i < 1 or col_i > tbl.ncols:
        raise REF
    if not approx:
        k = lookup_key(key if key is not BLANK else 0.0)
        pos = b.exact_index(tbl, True, 0).get(k)
        if pos is None:
            raise NA
    else:
        pos = _approx(tbl.column(0), key)
    v = tbl.get(pos, col_i - 1)
    return v


@fn("HLOOKUP", "YATAYARA")
def _hlookup(b, args, s, r, c):
    key = b.scalar(args[0], s, r, c)
    tbl = _table(b, args[1], s, r, c)
    row_i = int(b.num(b.scalar(args[2], s, r, c)))
    approx = True if len(args) < 4 else _exact_match_flag(b, args[3], s, r, c)
    if isinstance(tbl, list):
        raise VALUE
    if row_i < 1 or row_i > tbl.nrows:
        raise REF
    if not approx:
        pos = b.exact_index(tbl, False, 0).get(lookup_key(key))
        if pos is None:
            raise NA
    else:
        pos = _approx([tbl.get(0, k) for k in range(tbl.ncols)], key)
    return tbl.get(row_i - 1, pos)


def _find(vals, key, approx):
    if not approx:
        k = lookup_key(key)
        for i, v in enumerate(vals):
            if lookup_key(v) == k:
                return i
        raise NA
    return _approx(vals, key)


def _approx(vals, key):
    """Artan sirali listede key'den kucuk-esit son konum (Excel ikili arama mantigi)."""
    lo, hi = 0, len(vals) - 1
    best = None
    kr = _rank(key)
    while lo <= hi:
        mid = (lo + hi) // 2
        v = vals[mid]
        # ayni tipte olmayan/bos degerleri atla
        j = mid
        while j <= hi and (vals[j] is BLANK or isinstance(vals[j], XLError) or _rank(vals[j]) != kr):
            j += 1
        if j > hi:
            hi = mid - 1
            continue
        v = vals[j]
        if compare(v, key) <= 0:
            best = j
            lo = j + 1
        else:
            hi = mid - 1
    if best is None:
        raise NA
    return best


@fn("MATCH", "KAÇINCI")
def _match(b, args, s, r, c):
    key = b.scalar(args[0], s, r, c)
    rng = _table(b, args[1], s, r, c)
    mtype = 1 if len(args) < 3 or args[2] is None else int(b.num(b.scalar(args[2], s, r, c)))
    if isinstance(rng, list):
        vals = [x for row_ in rng for x in row_]
    else:
        if mtype == 0 and not (isinstance(key, str) and any(ch in key for ch in "*?")):
            by_col = rng.ncols == 1
            pos = b.exact_index(rng, by_col, 0).get(lookup_key(key))
            if pos is None:
                raise NA
            return float(pos + 1)
        vals = rng.column(0) if rng.ncols == 1 else [rng.get(0, k) for k in range(rng.ncols)]
    if mtype == 0:
        if isinstance(key, str) and any(ch in key for ch in "*?"):
            pat = re.compile("^" + re.escape(key).replace(r"\*", ".*").replace(r"\?", ".") + "$", re.I)
            for i, v in enumerate(vals):
                if isinstance(v, str) and pat.match(v):
                    return float(i + 1)
            raise NA
        return float(_find(vals, key, False) + 1)
    if mtype == 1:
        return float(_approx(vals, key) + 1)
    # -1: azalan sirali, key'den buyuk-esit en kucuk
    best = None
    for i, v in enumerate(vals):
        if v is BLANK:
            continue
        if compare(v, key) >= 0:
            best = i
        else:
            break
    if best is None:
        raise NA
    return float(best + 1)


@fn("INDEX", "İNDİS")
def _index(b, args, s, r, c):
    rng = _table(b, args[0], s, r, c)
    ri = int(b.num(b.scalar(args[1], s, r, c))) if len(args) > 1 and args[1] is not None else 0
    ci = int(b.num(b.scalar(args[2], s, r, c))) if len(args) > 2 and args[2] is not None else 0
    if isinstance(rng, list):
        if ri == 0:
            ri = 1
        if ci == 0:
            ci = 1
        try:
            return rng[ri - 1][ci - 1]
        except IndexError:
            raise REF from None
    if rng.nrows == 1 and len(args) == 2:
        ci, ri = ri, 1
    if ri == 0 and ci == 0:
        return rng
    if ri == 0:
        return RangeVal(b, rng.sheet, rng.r1, rng.c1 + ci - 1, rng.r2, rng.c1 + ci - 1)
    if ci == 0:
        if rng.ncols == 1:
            ci = 1
        else:
            return RangeVal(b, rng.sheet, rng.r1 + ri - 1, rng.c1, rng.r1 + ri - 1, rng.c2)
    if ri > rng.nrows or ci > rng.ncols or ri < 1 or ci < 1:
        raise REF
    return rng.get(ri - 1, ci - 1)


def _criteria(b, crit):
    """SUMIFS/COUNTIF olcutu -> eslesme fonksiyonu."""
    if isinstance(crit, str):
        m = re.match(r"^(<=|>=|<>|=|<|>)?(.*)$", crit, re.S)
        op, val = m.group(1) or "=", m.group(2)
        try:
            target = b.num(val) if val != "" else val
        except XLError:
            target = val
    else:
        op, target = "=", crit
    if isinstance(target, str) and op in ("=", "<>") and any(ch in target for ch in "*?"):
        pat = re.compile("^" + re.escape(target).replace(r"\*", ".*").replace(r"\?", ".") + "$", re.I | re.S)

        def wild(v):
            ok = isinstance(v, str) and bool(pat.match(v))
            return ok if op == "=" else not ok
        return wild

    def f(v):
        if isinstance(v, XLError):
            return False
        if isinstance(target, float) and isinstance(v, str):
            try:
                v = b.num(v)
            except XLError:
                return op == "<>"
        if target == "" and op == "=":
            return v is BLANK or v == ""
        if (v is BLANK) and isinstance(target, float):
            return op == "<>"
        if _rank(v if v is not BLANK else "") != _rank(target):
            return op == "<>"
        cmp = compare(v, target)
        return {"=": cmp == 0, "<>": cmp != 0, "<": cmp < 0, ">": cmp > 0, "<=": cmp <= 0, ">=": cmp >= 0}[op]
    return f


@fn("SUMIFS", "ÇOKETOPLA")
def _sumifs(b, args, s, r, c):
    sr = _table(b, args[0], s, r, c)
    pairs = []
    for i in range(1, len(args), 2):
        rng = _table(b, args[i], s, r, c)
        crit = b.scalar(args[i + 1], s, r, c)
        pairs.append((rng, _criteria(b, crit)))
    total = 0.0
    for i in range(sr.nrows):
        for j in range(sr.ncols):
            if all(f(rng.get(i, j)) for rng, f in pairs):
                v = sr.get(i, j)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    total += v
    return total


@fn("SUMIF", "ETOPLA")
def _sumif(b, args, s, r, c):
    rng = _table(b, args[0], s, r, c)
    f = _criteria(b, b.scalar(args[1], s, r, c))
    sr = _table(b, args[2], s, r, c) if len(args) > 2 and args[2] is not None else rng
    total = 0.0
    for i in range(rng.nrows):
        for j in range(rng.ncols):
            if f(rng.get(i, j)):
                v = sr.get(i, j)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    total += v
    return total


@fn("COUNTIF", "EĞERSAY")
def _countif(b, args, s, r, c):
    rng = _table(b, args[0], s, r, c)
    f = _criteria(b, b.scalar(args[1], s, r, c))
    return float(sum(1 for v in rng.values() if f(v)))


@fn("SUMPRODUCT", "TOPLA.ÇARPIM")
def _sumproduct(b, args, s, r, c):
    b._array_ctx = getattr(b, "_array_ctx", 0) + 1
    try:
        mats = []
        for a in args:
            v = b.eval(a, s, r, c)
            mats.append(_as_matrix(v))
    finally:
        b._array_ctx -= 1
    total = 0.0
    rows, cols = len(mats[0]), len(mats[0][0])
    for i in range(rows):
        for j in range(cols):
            p = 1.0
            for m in mats:
                x = m[i][j] if i < len(m) and j < len(m[i]) else 0.0
                if isinstance(x, XLError):
                    raise x
                if isinstance(x, bool):
                    x = 1.0 if x else 0.0
                elif not isinstance(x, (int, float)):
                    x = 0.0
                p *= x
            total += p
    return total


@fn("TEXT", "METNEÇEVİR")
def _text_fn(b, args, s, r, c):
    v = b.scalar(args[0], s, r, c)
    return b.text(v)


@fn("NA", "YOKSAY")
def _na(b, args, s, r, c):
    raise NA
