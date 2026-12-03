"""NAROPEL SATIS (Firebase) verilerini SALT-OKUNUR olarak JSON'a aktarir.

Kullanim:
  FB_USER=omur FB_PASS=... python tools/firebase_export.py data/firebase_export.json

Eski uygulamaya hicbir sey yazilmaz; yalnizca Firestore belgeleri okunur.
"""
import json
import os
import sys
import urllib.request

PROJECT = "naropel-satis"
# Firebase web API anahtari (istemci tarafinda zaten herkese acik olan anahtar)
API_KEY = os.environ.get("FB_API_KEY", "AIzaSyAbpcH53zyh5yZowkgj1jClwMLFSQhtajg")
COLLECTIONS = ["contacts", "copperProducts", "rawMaterials", "recipes", "tradeProducts",
               "quotes", "shipmentTemplates", "users"]
SINGLE_DOCS = ["settings/app", "settings/lme", "rates/latest"]
BASE = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"


def _req(url, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def decode(v):
    """Firestore REST deger bicimini sade Python degerine cevirir."""
    if "nullValue" in v:
        return None
    for k in ("stringValue", "booleanValue", "timestampValue", "referenceValue"):
        if k in v:
            return v[k]
    if "integerValue" in v:
        return int(v["integerValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "mapValue" in v:
        return {k: decode(x) for k, x in v["mapValue"].get("fields", {}).items()}
    if "arrayValue" in v:
        return [decode(x) for x in v["arrayValue"].get("values", [])]
    return None


def doc_to_dict(doc):
    d = {k: decode(v) for k, v in doc.get("fields", {}).items()}
    d["_id"] = doc["name"].rsplit("/", 1)[-1]
    return d


def main(out):
    user = os.environ["FB_USER"].strip().lower()
    email = user if "@" in user else user + "@naropel.local"
    auth = _req(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={API_KEY}",
                {"email": email, "password": os.environ["FB_PASS"], "returnSecureToken": True})
    token = auth["idToken"]
    result = {}
    for col in COLLECTIONS:
        docs, page = [], None
        while True:
            url = f"{BASE}/{col}?pageSize=300" + (f"&pageToken={page}" if page else "")
            try:
                r = _req(url, token=token)
            except Exception as e:  # yetki yoksa koleksiyonu atla
                print(f"  {col}: okunamadi ({e})")
                break
            docs += [doc_to_dict(d) for d in r.get("documents", [])]
            page = r.get("nextPageToken")
            if not page:
                break
        if col == "users":  # sifre alanlarini asla disari tasima
            for d in docs:
                d.pop("password", None)
        result[col] = docs
        print(f"  {col}: {len(docs)} kayit")
    for path in SINGLE_DOCS:
        try:
            result[path] = doc_to_dict(_req(f"{BASE}/{path}", token=token))
            print(f"  {path}: ok")
        except Exception as e:
            print(f"  {path}: okunamadi ({e})")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("Yazildi:", out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/firebase_export.json")
