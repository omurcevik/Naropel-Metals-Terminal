"""Hesap motorunu Excel'in kaydettigi degerlerle hucre hucre karsilastirir.

Kullanim: python tools/validate_excel.py dosya.xlsm [Sayfa1,Sayfa2] [rapor.json]
"""
import collections
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.calc.engine import BLANK, Formula, XLError  # noqa: E402
from app.calc.xlsx_loader import load_book, load_cached  # noqa: E402


def same(a, b):
    if isinstance(a, XLError):
        return isinstance(b, str) and b.upper() == a.code
    if isinstance(b, str) and b.startswith("#") and b.upper() in ("#N/A", "#VALUE!", "#REF!", "#DIV/0!", "#NAME?", "#NUM!"):
        return False
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    if a is BLANK:
        a = ""
    if isinstance(a, (int, float)) and b == "":
        return a == 0
    return str(a) == str(b)


def main():
    path = sys.argv[1]
    only = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] else None
    report = sys.argv[3] if len(sys.argv) > 3 else None
    t = time.time()
    book = load_book(path)
    cached = load_cached(path, only)
    print(f"yukleme {time.time()-t:.1f}s, AST sayisi {len(book._ast_cache)}")
    t = time.time()
    stats = collections.defaultdict(lambda: [0, 0])
    bad = collections.defaultdict(list)
    for sname, sh in book.sheets.items():
        if only and sname not in only:
            continue
        for (r, c), raw in sh.cells.items():
            if not isinstance(raw, Formula):
                continue
            exp = cached.get((sname, r, c))
            if exp is None:
                continue
            got = book.value(sname, r, c)
            ok = same(got, exp)
            stats[sname][0] += 1
            stats[sname][1] += ok
            if not ok:
                bad[sname].append((r, c, raw.text[:200], repr(got)[:60], repr(exp)[:60]))
    print(f"hesaplama {time.time()-t:.1f}s, dongu {len(book.cycles)}")
    total = [0, 0]
    for s, (n, ok) in stats.items():
        total[0] += n
        total[1] += ok
        print(f"  {s}: {ok}/{n} = %{100*ok/max(n,1):.2f}")
    print(f"TOPLAM: {total[1]}/{total[0]} = %{100*total[1]/max(total[0],1):.3f}")
    if report:
        json.dump({s: v[:300] for s, v in bad.items()}, open(report, "w"), ensure_ascii=False, indent=0)


if __name__ == "__main__":
    threading.stack_size(1024 * 1024 * 1024)
    th = threading.Thread(target=main)
    th.start()
    th.join()
