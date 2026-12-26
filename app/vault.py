"""Encrypted per-user storage on Firestore, one document per table.

users/{uid}               revs: table -> revision id of its current content
users/{uid}/data/{table}  data: version byte + nonce + AES-256-GCM(gzip(JSON))

Requests carry the user's own token, so firestore.rules keep users apart; the encryption is a second barrier."""
import base64
import binascii
import gzip
import hashlib
import json
import os
import threading
import uuid
from collections import OrderedDict
from typing import NamedTuple

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import HTTPException

from . import cloud
from .lang import T

MAX_DOC = 1_000_000  # Firestore: 1 MiB per document
MAX_RAW = 8_000_000  # before compression: every request expands it again
MAX_CACHE = 32_000_000  # bytes, all users together: the free server has 512 MB of memory
VERSION = b"\x01"  # first byte of every blob, so a later key or format can be told apart
NONCE = 12

_cache = OrderedDict()  # (uid, table) -> (revision, blob); ciphertext only, least recently used first
_cache_lock = threading.Lock()


class State(NamedTuple):
    """What load() saw; save() writes only the differences from it."""
    version: str | None  # updateTime of the meta document, None for a new user
    revs: dict           # table -> revision
    seen: dict           # table -> digest of the content


class _Mismatch(Exception):
    """The table documents are not the ones the meta document names."""


def _master():
    try:
        key = base64.b64decode(os.environ.get("DATA_KEY", "").strip(), validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise RuntimeError("Imposta DATA_KEY: 32 byte casuali in base64, la chiave che cifra i dati degli utenti")
    return key


def check_config():
    _master()


def _cipher(uid):
    return AESGCM(HKDF(hashes.SHA256(), 32, salt=None, info=b"portfolio-vault:" + uid.encode()).derive(_master()))


def _bound_to(uid, table, rev):
    return json.dumps([uid, table, rev]).encode()  # JSON: no two triples give the same bytes


def _seal(cipher, uid, table, rev, raw):
    nonce = os.urandom(NONCE)
    return VERSION + nonce + cipher.encrypt(nonce, gzip.compress(raw), _bound_to(uid, table, rev))


def _open(cipher, uid, table, rev, blob):
    if blob[:1] != VERSION or len(blob) <= NONCE + 17:
        raise _Mismatch
    try:
        return gzip.decompress(cipher.decrypt(blob[1:1 + NONCE], blob[1 + NONCE:], _bound_to(uid, table, rev)))
    except InvalidTag:
        raise _Mismatch


def _raw(rows):
    return json.dumps(rows, separators=(",", ":")).encode()


def _digest(raw):
    return hashlib.sha256(raw).digest()


def _cached(uid, table, rev):
    with _cache_lock:
        hit = _cache.get((uid, table))
        if not hit or hit[0] != rev:
            return None
        _cache.move_to_end((uid, table))
        return hit[1]


def _remember(uid, table, rev, blob):
    with _cache_lock:
        _cache.pop((uid, table), None)
        _cache[uid, table] = (rev, blob)
        size = sum(len(b) for _, b in _cache.values())
        while size > MAX_CACHE:
            size -= len(_cache.popitem(last=False)[1][1])


def _name(uid, table=None):
    return f"projects/{cloud.PROJECT}/databases/(default)/documents/users/{uid}" + (f"/data/{table}" if table else "")


def _post(method, token, body, lost=None):
    url = f"https://firestore.googleapis.com/v1/projects/{cloud.PROJECT}/databases/(default)/documents:{method}"
    try:
        r = cloud._http.post(url, headers={"Authorization": f"Bearer {token}"}, json=body)
    except httpx.HTTPError:
        raise HTTPException(503, lost or T("Archivio non raggiungibile, riprova"))
    if r.status_code == 403:
        raise HTTPException(503, T("Firestore rifiuta l'accesso: pubblica firestore.rules e crea il documento allowed/<tua email>"))
    return r


def _get(token, names):
    """Return {name: document} for the documents that exist."""
    r = _post("batchGet", token, {"documents": names})
    if r.status_code != 200:  # a missing document is not an error here, so 404 means the database itself
        raise HTTPException(503, T("Lettura dall'archivio non riuscita ({0}): controlla Firestore e le regole", r.status_code))
    return {x["found"]["name"]: x["found"] for x in r.json() if "found" in x}


def _read(uid, token):
    meta = _get(token, [_name(uid)]).get(_name(uid))
    if meta is None:
        return {}, State(None, {}, {})
    revs = meta.get("fields", {}).get("revs", {}).get("mapValue", {}).get("fields", {})
    revs = {t: v.get("stringValue") for t, v in revs.items()}
    if not revs or not all(revs.values()):  # save() never writes this
        raise _Mismatch
    blobs = {t: _cached(uid, t, rev) for t, rev in revs.items()}
    missing = [t for t, blob in blobs.items() if blob is None]
    docs = _get(token, [_name(uid, t) for t in missing]) if missing else {}
    for t in missing:
        try:
            blobs[t] = base64.b64decode(docs[_name(uid, t)]["fields"]["data"]["bytesValue"])
        except (KeyError, binascii.Error):
            raise _Mismatch
    cipher, tables, seen = _cipher(uid), {}, {}
    for t, rev in revs.items():
        raw = _open(cipher, uid, t, rev, blobs[t])
        tables[t], seen[t] = json.loads(raw), _digest(raw)
    for t in missing:  # only what decrypted correctly
        _remember(uid, t, revs[t], blobs[t])
    return tables, State(meta["updateTime"], revs, seen)


def load(uid, token):
    """Return (tables, state). A new user gets ({}, state). Never returns part of the data."""
    for _ in range(2):  # a save between the two reads looks like a mismatch: the second try sees it complete
        try:
            return _read(uid, token)
        except _Mismatch:
            pass
    raise HTTPException(503, T("I dati salvati sono incompleti o non decifrabili: nulla è stato modificato, controlla DATA_KEY e l'archivio"))


def save(uid, token, tables, state):
    """Write the tables that differ from `state`, all or nothing, only if nobody saved since."""
    empty = _digest(_raw([]))  # an empty table that was never stored stays unstored
    cipher, blobs, revs = _cipher(uid), {}, dict(state.revs)
    for t, rows in tables.items():
        raw = _raw(rows)
        if _digest(raw) == state.seen.get(t, empty):
            continue
        revs[t] = uuid.uuid4().hex
        blobs[t] = _seal(cipher, uid, t, revs[t], raw)
        if len(blobs[t]) > MAX_DOC or len(raw) > MAX_RAW:
            raise HTTPException(413, T("Portafoglio troppo grande per l'archivio gratuito"))
    if not blobs:
        return
    writes = [{"update": {"name": _name(uid), "fields": {"revs": {"mapValue": {"fields": {t: {"stringValue": r} for t, r in revs.items()}}}}},
               "currentDocument": {"updateTime": state.version} if state.version else {"exists": False}}]
    writes += [{"update": {"name": _name(uid, t), "fields": {"data": {"bytesValue": base64.b64encode(b).decode()}}}} for t, b in blobs.items()]
    r = _post("commit", token, {"writes": writes})
    if (r.status_code in (409, 412) or (r.status_code == 400 and "FAILED_PRECONDITION" in r.text)
            or (r.status_code == 404 and "the database" not in r.text.lower())):  # 404: the meta document was deleted meanwhile
        raise HTTPException(409, T("I dati sono cambiati da un'altra finestra: ricarica la pagina e riprova"))
    if r.status_code != 200:
        raise HTTPException(503, T("Salvataggio non riuscito ({0}): nessuna modifica registrata", r.status_code))
    for t, b in blobs.items():
        _remember(uid, t, revs[t], b)


def delete(uid, token, tables, also=()):
    """Delete all the documents of one user, and the documents named in `also`, in one commit: all or nothing."""
    meta = _get(token, [_name(uid)]).get(_name(uid), {})
    stored = meta.get("fields", {}).get("revs", {}).get("mapValue", {}).get("fields", {})
    names = [_name(uid), *(_name(uid, t) for t in sorted({*tables, *stored})), *also]  # deleting a missing document is not an error
    r = _post("commit", token, {"writes": [{"delete": n} for n in names]},
              T("L'archivio non ha risposto: non è certo che i dati siano stati eliminati, riprova"))
    if r.status_code != 200:
        raise HTTPException(503, T("Eliminazione non riuscita ({0}): nulla è stato eliminato, riprova", r.status_code))
    with _cache_lock:
        for key in [k for k in _cache if k[0] == uid]:
            del _cache[key]
