"""Kimlik dogrulama (JWT) ve modul bazli yetkilendirme."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import secrets

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuditLog, User

SECRET = os.environ.get("NAROPEL_SECRET") or secrets.token_hex(32)
TOKEN_DAYS = int(os.environ.get("NAROPEL_TOKEN_DAYS", "30"))  # "oturum acik kalir"

# Moduller: anahtar -> gorunen ad. Yetki seviyesi: none < read < write
MODULES = {
    "dashboard": "Ana Ekran",
    "contacts": "Cariler",
    "trade": "Ticaret (Bakır / Granül / Al-Sat)",
    "cable": "Kablo Maliyet ve Teklif",
    "sales": "Satış Siparişleri",
    "stock": "Stok",
    "purchasing": "Satın Alma",
    "finance": "Finans",
    "settings": "Ayarlar ve Tanımlar",
    "users": "Kullanıcılar ve Loglar",
}
LEVELS = {"none": 0, "read": 1, "write": 2}

_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
                     "Ç": "c", "Ğ": "g", "İ": "i", "I": "i", "Ö": "o", "Ş": "s", "Ü": "u"})


def normalize_username(name: str) -> str:
    return "".join((name or "").strip().translate(_TR).lower().split())


def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 240_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 240_000)
    return hmac.compare_digest(dk.hex(), h)


def make_token(user: User) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=TOKEN_DAYS)
    return jwt.encode({"sub": str(user.id), "exp": exp}, SECRET, algorithm="HS256")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else request.query_params.get("token", "")
    if not token:
        raise HTTPException(401, "Giriş yapmanız gerekiyor")
    try:
        data = jwt.decode(token, SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Oturum süresi doldu, tekrar giriş yapın") from None
    user = db.get(User, int(data["sub"]))
    if not user or not user.active:
        raise HTTPException(401, "Hesap pasif veya bulunamadı")
    return user


def level(user: User, module: str) -> int:
    if user.role and user.role.is_admin:
        return 2
    perms = (user.role.permissions if user.role else {}) or {}
    return LEVELS.get(perms.get(module, "none"), 0)


def permissions_of(user: User) -> dict:
    return {m: ("write" if level(user, m) == 2 else "read" if level(user, m) == 1 else "none") for m in MODULES}


def require(module: str, write: bool = False):
    def dep(user: User = Depends(current_user)) -> User:
        if level(user, module) < (2 if write else 1):
            raise HTTPException(403, f"Bu işlem için '{MODULES.get(module, module)}' yetkiniz yok")
        return user
    return dep


def audit(db: Session, user: User | None, action: str, entity: str = "", entity_id="", message: str = ""):
    db.add(AuditLog(user_id=user.id if user else None, username=user.display_username if user else "",
                    action=action, entity=entity, entity_id=str(entity_id or ""), message=message))
