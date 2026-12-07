"""SQLite veritabaninin tutarli yedegini alir (calisan uygulamayi durdurmadan). Son 30 yedek saklanir."""
import datetime as dt
import glob
import os
import sqlite3

SRC, DST, KEEP = "/data/naropel.db", "/backups", 30
os.makedirs(DST, exist_ok=True)
target = os.path.join(DST, f"naropel-{dt.datetime.now():%Y%m%d-%H%M}.db")
with sqlite3.connect(SRC) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
for old in sorted(glob.glob(os.path.join(DST, "naropel-*.db")))[:-KEEP]:
    os.remove(old)
print("yedek:", target)
