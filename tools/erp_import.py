"""ERP veritabanina veri aktarimi.

Kullanim:
  python tools/erp_import.py firebase data/firebase_export.json   # NAROPEL SATIS verileri
  python tools/erp_import.py kablo data/excel/YD_Mamul_Teklif_Formu_v13.xlsm "YD Mamul v13"

Veritabani: NAROPEL_DB ortam degiskeni (varsayilan data/naropel.db).
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.db import SessionLocal  # noqa: E402
from app.seed import init_db  # noqa: E402


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("firebase", "kablo"):
        print(__doc__)
        sys.exit(1)
    init_db()
    with SessionLocal() as db:
        if sys.argv[1] == "firebase":
            from app.importer import import_firebase
            with open(sys.argv[2], encoding="utf-8") as fh:
                stats = import_firebase(db, json.load(fh))
            for k, v in stats.items():
                print(f"{k:20} eklenen {v['eklenen']:5}  güncellenen {v['güncellenen']:5}")
        else:
            from app.cable import import_workbook
            name = sys.argv[3] if len(sys.argv) > 3 else os.path.basename(sys.argv[2])
            b = import_workbook(db, sys.argv[2], name, "komut satırı")
            print(f"Kablo hesap kitabı aktarıldı: {b.name} (id {b.id})")


if __name__ == "__main__":
    main()
