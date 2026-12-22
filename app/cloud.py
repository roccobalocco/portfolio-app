"""Cloud mode: Firebase login and per-user storage on Firestore.

Active when FIREBASE_PROJECT_ID is set. The server holds no secret: it checks the user's ID token and
passes that same token to Firestore, where firestore.rules lets each user reach only their own document."""
import base64
import gzip
import json
import os

import httpx
import jwt
from fastapi import HTTPException

PROJECT = os.environ.get("FIREBASE_PROJECT_ID", "").strip()
API_KEY = os.environ.get("FIREBASE_API_KEY", "").strip()   # public web identifier, not a secret
AUTH_DOMAIN = os.environ.get("FIREBASE_AUTH_DOMAIN", "").strip() or f"{PROJECT}.firebaseapp.com"
ALLOWED = {e.strip().lower() for e in os.environ.get("ALLOWED_EMAILS", "").split(",") if e.strip()}
MAX_DOC = 1_000_000  # Firestore: 1 MiB per document

_jwks = jwt.PyJWKClient("https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com",
                        lifespan=3600)
_http = httpx.Client(timeout=20)


def enabled():
    return bool(PROJECT)


def check_config():
    if enabled() and not (API_KEY and ALLOWED):
        raise RuntimeError("Imposta anche FIREBASE_API_KEY e ALLOWED_EMAILS (email ammesse, separate da virgola)")


def authenticate(header):
    """Return (uid, token) for a valid `Authorization: Bearer <Firebase ID token>` header."""
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Accesso richiesto")
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=PROJECT, leeway=10,
                            issuer=f"https://securetoken.google.com/{PROJECT}",
                            options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, "Servizio di accesso non raggiungibile, riprova")
    except jwt.PyJWTError:
        raise HTTPException(401, "Sessione non valida o scaduta: accedi di nuovo")
    if not claims["sub"] or not claims.get("email_verified") or (claims.get("email") or "").lower() not in ALLOWED:
        raise HTTPException(403, "Questo account non è autorizzato")
    return claims["sub"], token


def _request(method, uid, token, **kw):
    url = (f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents/portfolios/{uid}")
    try:
        return _http.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kw)
    except httpx.HTTPError:
        raise HTTPException(503, "Archivio non raggiungibile, riprova")


def load(uid, token):
    """Return (data, version). Version is None when the user has no document yet."""
    r = _request("GET", uid, token)
    if r.status_code == 404 and "database" not in r.text.lower():
        return {}, None
    if r.status_code != 200:
        raise HTTPException(503, f"Lettura dall'archivio non riuscita ({r.status_code}): controlla Firestore e le regole")
    d = r.json()
    return json.loads(gzip.decompress(base64.b64decode(d["fields"]["data"]["bytesValue"]))), d["updateTime"]


def save(uid, token, data, version):
    """Write the document only if nobody changed it since `version`."""
    blob = gzip.compress(json.dumps(data, separators=(",", ":")).encode())
    if len(blob) > MAX_DOC:
        raise HTTPException(413, "Portafoglio troppo grande per l'archivio gratuito")
    params = {"currentDocument.updateTime": version} if version else {"currentDocument.exists": "false"}
    body = {"fields": {"data": {"bytesValue": base64.b64encode(blob).decode()}}}
    r = _request("PATCH", uid, token, params=params, json=body)
    if r.status_code in (409, 412) or (r.status_code == 400 and "FAILED_PRECONDITION" in r.text):
        raise HTTPException(409, "I dati sono cambiati da un'altra finestra: ricarica la pagina e riprova")
    if r.status_code != 200:
        raise HTTPException(503, f"Salvataggio non riuscito ({r.status_code}): nessuna modifica registrata")
