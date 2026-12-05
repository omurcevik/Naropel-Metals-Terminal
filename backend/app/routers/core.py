"""Giris, kullanicilar/roller, tanim listeleri, ayarlar, dosyalar ve loglar."""
from __future__ import annotations

import datetime as dt
import json
import urllib.request
import xml.etree.ElementTree as ET

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, FileAsset, Lookup, Role, Setting, User
from ..security import (MODULES, audit, current_user, hash_password, make_token, normalize_username,
                        permissions_of, require, verify_password)

router = APIRouter(prefix="/api", tags=["genel"])

# Ekrandan yonetilen listeler (anahtar -> baslik)
LOOKUP_LISTS = {
    "incoterms": "Teslim Şekilleri (Incoterms)",
    "payment_terms": "Ödeme Şartları",
    "loading_places": "Yükleme Yerleri",
    "origins": "Menşei",
    "packing_types": "Ambalaj / Paketleme",
    "units": "Birimler",
    "copper_categories": "Bakır Ürün Kategorileri",
    "vat_notes": "KDV / Muafiyet Notları",
    "validity_notes": "Geçerlilik Notları",
    "cable_brands": "Kablo Markaları",
    "cable_designs": "Kablo Dizaynları",
}


# ---- Giris ----------------------------------------------------------------------------------------
@router.post("/auth/login")
def login(data: dict, db: Session = Depends(get_db)):
    uname = normalize_username(data.get("username", ""))
    user = db.scalar(select(User).where(User.username == uname))
    if not user or not user.password_hash or not verify_password(data.get("password", ""), user.password_hash):
        db.add(AuditLog(action="loginFailed", username=uname, message="Hatalı giriş denemesi"))
        db.commit()
        raise HTTPException(401, "Kullanıcı adı veya şifre hatalı")
    if not user.active:
        raise HTTPException(403, "Hesabınız pasif durumda. Yönetici ile görüşün.")
    user.last_login_at = dt.datetime.utcnow()
    audit(db, user, "login", "session", user.id, f"{user.display_username} giriş yaptı")
    db.commit()
    return {"token": make_token(user), "user": me_payload(user)}


def me_payload(user: User):
    return {"id": user.id, "username": user.display_username, "full_name": user.full_name,
            "role": user.role.name if user.role else "", "is_admin": bool(user.role and user.role.is_admin),
            "permissions": permissions_of(user)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return me_payload(user)


@router.post("/auth/change-password")
def change_password(data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not verify_password(data.get("old_password", ""), user.password_hash):
        raise HTTPException(400, "Mevcut şifre hatalı")
    new = data.get("new_password", "")
    if len(new) < 6:
        raise HTTPException(400, "Şifre en az 6 karakter olmalı")
    user.password_hash = hash_password(new)
    audit(db, user, "update", "user", user.id, "Şifre değiştirildi")
    db.commit()
    return {"ok": True}


# ---- Kullanicilar ve roller --------------------------------------------------------------------------
def user_dict(u: User):
    return {"id": u.id, "username": u.display_username, "full_name": u.full_name, "email": u.email,
            "role_id": u.role_id, "role": u.role.name if u.role else "", "active": u.active,
            "has_password": bool(u.password_hash),
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}


@router.get("/modules")
def modules(user: User = Depends(current_user)):
    return MODULES


@router.get("/users")
def list_users(db: Session = Depends(get_db), user: User = Depends(require("users"))):
    return [user_dict(u) for u in db.scalars(select(User).order_by(User.username))]


@router.post("/users")
def create_user(data: dict, db: Session = Depends(get_db), user: User = Depends(require("users", True))):
    uname = normalize_username(data.get("username", ""))
    if not uname:
        raise HTTPException(422, "Kullanıcı adı zorunlu")
    if db.scalar(select(User).where(User.username == uname)):
        raise HTTPException(422, "Bu kullanıcı adı zaten kullanılıyor")
    pw = data.get("password", "")
    if len(pw) < 6:
        raise HTTPException(422, "Şifre en az 6 karakter olmalı")
    u = User(username=uname, display_username=data.get("username").strip(), full_name=data.get("full_name", ""),
             email=data.get("email", ""), role_id=data.get("role_id"), active=data.get("active", True),
             password_hash=hash_password(pw))
    db.add(u)
    db.flush()
    audit(db, user, "create", "user", u.id, f"{u.display_username} kullanıcısı oluşturuldu")
    db.commit()
    return user_dict(u)


@router.put("/users/{uid}")
def update_user(uid: int, data: dict, db: Session = Depends(get_db), user: User = Depends(require("users", True))):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    for k in ("full_name", "email", "role_id", "active"):
        if k in data:
            setattr(u, k, data[k])
    if data.get("password"):
        if len(data["password"]) < 6:
            raise HTTPException(422, "Şifre en az 6 karakter olmalı")
        u.password_hash = hash_password(data["password"])
    if u.id == user.id and data.get("active") is False:
        raise HTTPException(422, "Kendi hesabınızı pasif yapamazsınız")
    audit(db, user, "update", "user", u.id, f"{u.display_username} kullanıcısı güncellendi")
    db.commit()
    return user_dict(u)


@router.get("/roles")
def list_roles(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [{"id": r.id, "name": r.name, "is_admin": r.is_admin, "permissions": r.permissions or {}}
            for r in db.scalars(select(Role).order_by(Role.name))]


@router.post("/roles")
def save_role(data: dict, db: Session = Depends(get_db), user: User = Depends(require("users", True))):
    r = db.get(Role, data["id"]) if data.get("id") else Role()
    r.name = data.get("name", "").strip() or "Yeni Rol"
    r.is_admin = bool(data.get("is_admin"))
    r.permissions = {k: v for k, v in (data.get("permissions") or {}).items() if k in MODULES and v in ("none", "read", "write")}
    db.add(r)
    db.flush()
    audit(db, user, "update", "role", r.id, f"{r.name} rolü kaydedildi")
    db.commit()
    return {"id": r.id, "name": r.name, "is_admin": r.is_admin, "permissions": r.permissions}


# ---- Tanim listeleri -------------------------------------------------------------------------------
def lookup_dict(x: Lookup):
    return {"id": x.id, "list_key": x.list_key, "value": x.value, "label": x.label or x.value,
            "sort": x.sort, "active": x.active, "meta": x.meta or {}}


@router.get("/lookups")
def lookups(db: Session = Depends(get_db), user: User = Depends(current_user)):
    out = {k: {"title": t, "items": []} for k, t in LOOKUP_LISTS.items()}
    for x in db.scalars(select(Lookup).order_by(Lookup.list_key, Lookup.sort, Lookup.value)):
        out.setdefault(x.list_key, {"title": x.list_key, "items": []})["items"].append(lookup_dict(x))
    return out


@router.post("/lookups/{list_key}")
def add_lookup(list_key: str, data: dict, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    value = (data.get("value") or "").strip()
    if not value:
        raise HTTPException(422, "Değer boş olamaz")
    if db.scalar(select(Lookup).where(Lookup.list_key == list_key, Lookup.value == value)):
        raise HTTPException(422, "Bu değer listede zaten var")
    last = db.scalar(select(Lookup.sort).where(Lookup.list_key == list_key).order_by(Lookup.sort.desc()))
    x = Lookup(list_key=list_key, value=value, label=data.get("label") or value, sort=(last or 0) + 10,
               meta=data.get("meta") or {})
    db.add(x)
    db.flush()
    audit(db, user, "create", "lookup", x.id, f"{LOOKUP_LISTS.get(list_key, list_key)}: {value}")
    db.commit()
    return lookup_dict(x)


@router.put("/lookups/item/{lid}")
def update_lookup(lid: int, data: dict, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    x = db.get(Lookup, lid)
    if not x:
        raise HTTPException(404, "Kayıt bulunamadı")
    for k in ("value", "label", "sort", "active", "meta"):
        if k in data:
            setattr(x, k, data[k])
    db.commit()
    return lookup_dict(x)


@router.delete("/lookups/item/{lid}")
def delete_lookup(lid: int, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    x = db.get(Lookup, lid)
    if x:
        audit(db, user, "delete", "lookup", lid, f"{x.list_key}: {x.value}")
        db.delete(x)
        db.commit()
    return {"ok": True}


@router.post("/lookups/{list_key}/reorder")
def reorder_lookup(list_key: str, data: dict, db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    for i, lid in enumerate(data.get("ids", [])):
        x = db.get(Lookup, lid)
        if x and x.list_key == list_key:
            x.sort = (i + 1) * 10
    db.commit()
    return {"ok": True}


# ---- Ayarlar ---------------------------------------------------------------------------------------
PUBLIC_SETTINGS = ("company", "sequences", "rates", "lme", "quote_defaults", "bank_accounts", "shipment_templates")


def get_setting(db: Session, key: str, default=None) -> dict:
    s = db.get(Setting, key)
    return s.value if s else (default if default is not None else {})


def put_setting(db: Session, key: str, value: dict):
    s = db.get(Setting, key) or Setting(key=key)
    s.value = value
    db.add(s)


SEQ_DEFAULTS = {"invoice": "FTR-"}


def next_number(db: Session, seq: str) -> str:
    seqs = get_setting(db, "sequences")
    cfg = seqs.get(seq, {"prefix": SEQ_DEFAULTS.get(seq, seq.upper() + "-"), "last": 0})
    cfg["last"] = int(cfg.get("last", 0)) + 1
    seqs[seq] = cfg
    put_setting(db, "sequences", dict(seqs))
    return f"{cfg.get('prefix', '')}{cfg['last']}"


def peek_number(db: Session, seq: str) -> str:
    cfg = get_setting(db, "sequences").get(seq, {"prefix": SEQ_DEFAULTS.get(seq, seq.upper() + "-"), "last": 0})
    return f"{cfg.get('prefix', '')}{int(cfg.get('last', 0)) + 1}"


@router.get("/settings")
def all_settings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {k: get_setting(db, k) for k in PUBLIC_SETTINGS}


@router.put("/settings/{key}")
def save_setting(key: str, value: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    module = "trade" if key in ("rates", "lme") else "settings"
    require(module, True)(user)
    if key not in PUBLIC_SETTINGS:
        raise HTTPException(404, "Ayar bulunamadı")
    if key == "lme":
        old = get_setting(db, "lme")
        hist = dict(old.get("history", {}))
        if value.get("perTon"):
            hist[dt.date.today().isoformat()] = value["perTon"]
        value["history"] = dict(sorted(hist.items())[-400:])
        value["updatedAt"] = dt.datetime.utcnow().isoformat()
        value["updatedBy"] = user.display_username
    if key == "rates":
        value["updatedAt"] = dt.datetime.utcnow().isoformat()
        value["updatedBy"] = user.display_username
    put_setting(db, key, value)
    audit(db, user, "update", "setting", key, f"{key} ayarı güncellendi")
    db.commit()
    return value


@router.post("/settings/rates/fetch")
def fetch_rates(db: Session = Depends(get_db), user: User = Depends(require("trade", True))):
    """TCMB'den kurlari ceker (ag erisimi yoksa anlasilir hata doner)."""
    try:
        with urllib.request.urlopen("https://www.tcmb.gov.tr/kurlar/today.xml", timeout=15) as r:
            root = ET.fromstring(r.read())
        rates = {}
        for cur in root.findall("Currency"):
            code = cur.get("CurrencyCode")
            sell = cur.findtext("ForexSelling")
            buy = cur.findtext("ForexBuying")
            if code in ("USD", "EUR", "GBP") and sell:
                rates[code] = {"buy": float(buy or sell), "sell": float(sell)}
        source = "TCMB"
    except Exception:  # noqa: BLE001
        try:
            with urllib.request.urlopen("https://open.er-api.com/v6/latest/USD", timeout=15) as r:
                data = json.loads(r.read())
            tr = data["rates"]["TRY"]
            rates = {"USD": {"buy": tr, "sell": tr},
                     "EUR": {"buy": tr / data["rates"]["EUR"], "sell": tr / data["rates"]["EUR"]},
                     "GBP": {"buy": tr / data["rates"]["GBP"], "sell": tr / data["rates"]["GBP"]}}
            source = "ExchangeRate-API"
        except Exception:  # noqa: BLE001
            raise HTTPException(503, "Kurlar hiçbir kaynaktan alınamadı. Kurları elle girebilirsiniz.") from None
    value = get_setting(db, "rates")
    value.update({"usdTry": rates["USD"]["sell"], "eurTry": rates["EUR"]["sell"],
                  "gbpTry": rates.get("GBP", {}).get("sell"), "source": source,
                  "fetchedAt": dt.datetime.utcnow().isoformat(), "manual": False})
    put_setting(db, "rates", value)
    audit(db, user, "rateUpdate", "setting", "rates", f"Kurlar {source} kaynağından güncellendi")
    db.commit()
    return value


# ---- Dosyalar (logo, gorsel) ---------------------------------------------------------------------------
@router.post("/files")
async def upload_file(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(require("settings", True))):
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, "Dosya 8 MB'den büyük olamaz")
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(415, "Yalnızca görsel dosyaları yüklenebilir")
    f = FileAsset(filename=file.filename or "gorsel", mime=file.content_type, data=data)
    db.add(f)
    db.commit()
    return {"id": f.id, "filename": f.filename, "url": f"/api/files/{f.id}"}


@router.get("/files/{fid}")
def get_file(fid: int, db: Session = Depends(get_db)):
    f = db.get(FileAsset, fid)
    if not f:
        raise HTTPException(404, "Dosya bulunamadı")
    return Response(f.data, media_type=f.mime, headers={"Cache-Control": "max-age=86400"})


@router.get("/files")
def list_files(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [{"id": f.id, "filename": f.filename, "url": f"/api/files/{f.id}"}
            for f in db.scalars(select(FileAsset).order_by(FileAsset.id.desc()))]


# ---- Loglar ----------------------------------------------------------------------------------------
@router.get("/logs")
def logs(q: str = "", limit: int = 300, db: Session = Depends(get_db), user: User = Depends(require("users"))):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 2000))
    if q:
        like = f"%{q}%"
        stmt = stmt.where((AuditLog.message.ilike(like)) | (AuditLog.username.ilike(like)) | (AuditLog.entity.ilike(like)))
    return [{"id": x.id, "at": x.at.isoformat(), "username": x.username, "action": x.action,
             "entity": x.entity, "entity_id": x.entity_id, "message": x.message} for x in db.scalars(stmt)]
