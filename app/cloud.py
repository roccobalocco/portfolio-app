"""Cloud mode: who may enter, how much they may ask, the list of allowed people and the instruments still to support.

Active when FIREBASE_PROJECT_ID is set. The server checks the user's ID token and passes that same token to
Firestore, where firestore.rules applies the same limits again. The portfolios are in vault.py."""
import datetime as dt
import ipaddress
import os
import re
import threading
import time
from typing import NamedTuple
from urllib.parse import quote

import httpx
import jwt
from fastapi import HTTPException

from .lang import T

PROJECT = os.environ.get("FIREBASE_PROJECT_ID", "").strip()
API_KEY = os.environ.get("FIREBASE_API_KEY", "").strip()   # public web identifier, not a secret
AUTH_DOMAIN = os.environ.get("FIREBASE_AUTH_DOMAIN", "").strip() or f"{PROJECT}.firebaseapp.com"
CONTROLLER = os.environ.get("PRIVACY_NAME", "").strip(), os.environ.get("PRIVACY_EMAIL", "").strip()  # shown in the privacy notice
PASSWORDS = os.environ.get("PASSWORD_LOGIN", "").strip() == "1"  # only shows the forms: what is really allowed is set in the Firebase console
MAX_SESSION = 30 * 86400  # after 30 days Google login is asked again
FRESH = 300        # deleting the account needs a login made in the last 5 minutes, as Firebase itself asks
RECHECK = 300  # a disabled account, a revoked session or a change made in the Firebase console is noticed within 5 minutes
EMAIL = re.compile(r"[!-.0-?A-~]+@[a-z0-9.-]+")  # it becomes a document name: ASCII, no "/"
_checked = {}  # uid -> (token, time of the last check); only allowed accounts get here
_seen = {}     # email -> time of the last call; only allowed accounts get here
_members = {}  # email -> (document of `allowed` or None, time it was read); also keeps the refusals

PER_ADDRESS = 300         # requests a minute for the page and its files: a first visit takes about 20, and an office or a school shares one address
PER_STRANGER = 10         # /api calls a minute from one address without a valid login
PER_STRANGER_DAY = 100
PER_USER = 60             # /api calls a minute
PER_USER_DAY = 1_000      # `daily` in the allowed document replaces it
PER_CONTROL = 30          # /api/me, /api/account and /api/admin, counted apart: who ran out of calls can still look or leave, an admin can unlock
PER_CONTROL_DAY = 300
PER_USER_TICKETS = 20     # /api/tickets calls a day
RETRY_AFTER = 20 * 3600   # an open ticket is tried again at most once in this time
RETRY_MAX = 10            # tickets tried in one call
RETRY_SECONDS = 60        # start no other lookup after this long: the proxy in front of the server drops slow answers
MAX_TRIES = 3             # then the admin has to act
# Guests have no account: they are counted by address, and all together so that they leave room for the people with an account
PER_GUEST = 90            # calls a minute from one address
PER_GUEST_DAY = 600
PER_GUEST_HEAVY = 10      # backtest, Monte Carlo and frontier, a minute from one address
PER_GUEST_HEAVY_DAY = 80
GUESTS_DAY = 4_000        # all the guests together
GUESTS_HEAVY_DAY = 400
GUESTS_DOWNLOADS = 3_000  # prices and compositions fetched for guests in a day, all together: what is already known is free
DAY = 86400               # windows start at midnight UTC
MAX_ADDRESSES = 10_000
_by_address, _by_user = {}, {}  # (who, seconds) -> (window start, calls); apart, so a flood of addresses never evicts a user
_guests = {}  # totals of all the guests: apart, so a flood of addresses never resets them
_lock = threading.Lock()

# PyJWKClient downloads the keys again for an unknown `kid` at most once every 30 seconds (its default cooldown)
_jwks = jwt.PyJWKClient("https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com",
                        lifespan=3600)
_http = httpx.Client(timeout=20)


def enabled():
    return bool(PROJECT)


def check_config():
    if enabled() and not API_KEY:
        raise RuntimeError("Imposta anche FIREBASE_API_KEY")


def _count(table, who, maximum, seconds):
    """Count one call in a fixed window. Return 0 if allowed, otherwise the seconds until the window ends."""
    # shortcut: counters live in this process and restart with it, move them to a shared store with more than one instance
    now = time.time()
    start = now - now % seconds
    key = (who, seconds)
    with _lock:
        old = table.get(key)
        if old is None or old[0] != start:
            table.pop(key, None)  # re-inserted last: the first key is always the oldest window
            if len(table) >= MAX_ADDRESSES:
                del table[next(iter(table))]
            old = (start, 0)
        if old[1] >= maximum:
            return int(start + seconds - now) + 1
        table[key] = (start, old[1] + 1)
    return 0


def _too_many(wait, detail=None, headers={}):
    return HTTPException(429, detail or T("Troppe richieste: riprova tra {0} secondi", wait), headers={"Retry-After": str(wait), **headers})


def address(headers, peer):
    # Render sits behind Cloudflare, which sets CF-Connecting-IP itself; the first X-Forwarded-For entry can be forged by the caller
    addr = headers.get("cf-connecting-ip") or peer or ""
    try:
        ip = ipaddress.ip_address(addr)
        if ip.version == 6:  # one customer usually owns a whole /64
            addr = str(ipaddress.ip_network((int(ip), 64), strict=False))
    except ValueError:
        addr = addr[:64]
    return addr


def limit_address(addr):
    if wait := _count(_by_address, ("page", addr), PER_ADDRESS, 60):
        raise _too_many(wait)


def limit_stranger(addr):
    """An /api call without a valid login."""
    wait = _count(_by_address, ("api", addr), PER_STRANGER, 60) or _count(_by_address, ("api", addr), PER_STRANGER_DAY, DAY)
    if wait:
        raise _too_many(wait)


def guests_allowed():
    """Guests may enter only when the privacy notice can say who handles the data."""
    name, email = CONTROLLER
    return enabled() and bool(name) and EMAIL.fullmatch(email.lower()) is not None


def _hours_left():
    wait = int(DAY - time.time() % DAY) + 1
    hours = -(-wait // 3600)
    return wait, T("riprova tra circa {0} ore", hours) if hours > 1 else T("riprova tra circa un'ora")


def limit_guest(addr, heavy=False):
    """A call of a guest. The address comes first: one person cannot use up the total for everybody."""
    if not guests_allowed():
        raise HTTPException(403, T("L'uso senza account non è attivo"))
    kind, minute, day, total = ("heavy", PER_GUEST_HEAVY, PER_GUEST_HEAVY_DAY, GUESTS_HEAVY_DAY) if heavy else ("guest", PER_GUEST, PER_GUEST_DAY, GUESTS_DAY)
    if wait := _count(_by_address, (kind, addr), minute, 60):
        raise _too_many(wait)
    if _count(_by_address, (kind, addr), day, DAY):
        wait, when = _hours_left()
        raise _too_many(wait, T("Da questa rete per oggi sono finiti i calcoli lunghi (backtest, Monte Carlo e frontiera) senza account: {0}", when) if heavy
                        else T("Da questa rete per oggi sono finite le richieste senza account: {0}", when))
    if _count(_guests, kind, total, DAY):
        wait, when = _hours_left()
        raise _too_many(wait, T("Per oggi sono finiti i calcoli lunghi (backtest, Monte Carlo e frontiera) per chi usa l'app senza account: {0}", when) if heavy
                        else T("Per oggi sono finite le richieste per chi usa l'app senza account: {0}", when))


def guest_downloads(n):
    """Count `n` prices or files about to be fetched for a guest."""
    # shortcut: one step each under the lock, n is at most a few hundred
    for _ in range(n):
        if _count(_guests, "downloads", GUESTS_DOWNLOADS, DAY):
            wait, when = _hours_left()
            raise _too_many(wait, T("Per oggi i nuovi prezzi per chi usa l'app senza account sono finiti: {0}", when))


def quota(email):
    """(calls made today, daily limit) of one account."""
    now = time.time()
    with _lock:
        start, used = _by_user.get((("data", email), DAY), (None, 0))
        doc = _members.get(email, (None, 0))[0]
    daily = doc["daily"] if doc else None
    return used if start == now - now % DAY else 0, PER_USER_DAY if daily is None else daily


def quota_headers(email):
    used, limit = quota(email)
    return {"X-Quota-Used": str(used), "X-Quota-Limit": str(limit)}


def _day_over(email):
    wait, when = _hours_left()
    return _too_many(wait, T("Limite giornaliero di richieste raggiunto: chiedi all'amministratore di sbloccarti, oppure {0}", when), quota_headers(email))


def _limit_user(email, control):
    """Raise 429 when one account makes too many calls, whatever its address."""
    who = ("control" if control else "data", email)
    if wait := _count(_by_user, who, PER_CONTROL if control else PER_USER, 60):
        raise _too_many(wait, headers=quota_headers(email))
    if control:
        if wait := _count(_by_user, who, PER_CONTROL_DAY, DAY):
            raise _too_many(wait, headers=quota_headers(email))
    # the limit known so far: an expired cache entry still counts, so no read is needed to refuse
    elif _count(_by_user, who, quota(email)[1], DAY):
        raise _day_over(email)


class Caller(NamedTuple):
    uid: str
    token: str
    email: str
    role: str
    auth_time: int = 0  # when the person last proved who they are


def enter(header, addr, control=False):
    """Return the Caller of an /api request or raise. Order: signature, limits, then Firestore and Firebase."""
    try:
        claims, token = _verify(header)
    except HTTPException as e:
        if e.status_code != 503:
            limit_stranger(addr)
        raise
    email = claims["email"].lower()
    _limit_user(email, control)
    doc = _member(email, token)
    if not doc or doc["status"] != "active" or doc["role"] not in ("user", "admin"):
        limit_stranger(addr)
        raise HTTPException(403, T("Questo account non è autorizzato"))
    used, limit = quota(email)
    if not control and used > limit:  # a lower limit just read
        raise _day_over(email)
    _check_account(claims, token)
    _seen[email] = time.time()
    return Caller(claims["sub"], token, email, doc["role"], claims["auth_time"])


def _verify(header):
    """Return (claims, token) for a valid `Authorization: Bearer <Firebase ID token>` header."""
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, T("Accesso richiesto"))
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=PROJECT, leeway=10,
                            issuer=f"https://securetoken.google.com/{PROJECT}",
                            options={"require": ["exp", "iat", "sub", "aud", "iss", "auth_time"]})
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, T("Servizio di accesso non raggiungibile, riprova"))
    except jwt.PyJWTError:
        raise HTTPException(401, T("Sessione non valida o scaduta: accedi di nuovo"))
    email = claims.get("email")
    if not claims["sub"] or claims.get("email_verified") is not True or not isinstance(email, str) or not EMAIL.fullmatch(email.lower()):
        raise HTTPException(403, T("Questo account non è autorizzato"))
    if not isinstance(claims["auth_time"], int) or not -10 <= time.time() - claims["auth_time"] <= MAX_SESSION:
        raise HTTPException(401, T("Sessione scaduta: accedi di nuovo"))
    return claims, token


def _check_account(claims, token):
    """The signature alone stays valid for an hour after the account is disabled or its sessions are revoked: ask Firebase."""
    uid = claims["sub"]
    last = _checked.get(uid)
    if last and last[0] == token and time.time() - last[1] < RECHECK:
        return
    try:
        r = _http.post("https://identitytoolkit.googleapis.com/v1/accounts:lookup", params={"key": API_KEY}, json={"idToken": token})
        users = r.json().get("users") or [] if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, T("Servizio di accesso non raggiungibile, riprova"))
    if r.status_code == 400 and "API_KEY" not in r.text and "API key" not in r.text:  # TOKEN_EXPIRED, USER_DISABLED, USER_NOT_FOUND...
        raise HTTPException(401, T("Sessione revocata o account disattivato: accedi di nuovo"))
    if r.status_code != 200:
        raise HTTPException(503, T("Controllo dell'accesso non riuscito ({0}): verifica FIREBASE_API_KEY e le sue restrizioni", r.status_code))
    u = users[0] if users else {}
    if u.get("localId") != uid or u.get("disabled") or claims["auth_time"] < int(u.get("validSince") or 0):
        raise HTTPException(401, T("Sessione revocata o account disattivato: accedi di nuovo"))
    _checked[uid] = (token, time.time())


# ------------------------------------------------------------------ people allowed to enter: allowed/{email}
def _firestore(method, token, path, **kw):
    """Call Firestore with the caller's token. None: no such document, or it is not in the state the call requires."""
    url = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents{path}"
    try:
        r = _http.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kw)
        # "The database (default) does not exist" is a wrong setup; a missing document names its path, which contains "databases"
        if ((r.status_code == 404 and "the database" not in r.text.lower())
                or (method != "GET" and (r.status_code == 409 or (r.status_code == 400 and "FAILED_PRECONDITION" in r.text)))):
            return None
        if r.status_code == 200:
            return r.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, T("Archivio non raggiungibile, riprova"))
    if r.status_code == 403:
        raise HTTPException(503, T("Firestore rifiuta l'accesso: pubblica firestore.rules e controlla la raccolta allowed"))
    if r.status_code == 429:
        raise HTTPException(503, T("Limite gratuito dell'archivio esaurito per oggi: riprova domani"))
    raise HTTPException(503, T("Archivio: operazione non riuscita ({0})", r.status_code))


def _allowed(method, token, email="", **kw):
    return _firestore(method, token, "/allowed" + (email and "/" + quote(email, safe="")), **kw)


def entry_name(email):
    return f"projects/{PROJECT}/databases/(default)/documents/allowed/{email}"


def _pages(token, path):
    """All the documents of a collection."""
    page = None
    while True:
        r = _firestore("GET", token, path, params={"pageSize": 300, **({"pageToken": page} if page else {})}) or {}
        yield from r.get("documents", [])
        page = r.get("nextPageToken")
        if not page:
            return


def _parse(d):
    f = d.get("fields", {})
    try:
        daily = max(0, int(f["daily"]["integerValue"]))
    except (KeyError, ValueError):
        daily = None
    return {"role": f.get("role", {}).get("stringValue"), "status": f.get("status", {}).get("stringValue"), "daily": daily}


def _remember(email, doc, at):
    with _lock:
        _members.pop(email, None)
        if len(_members) >= MAX_ADDRESSES:
            del _members[next(iter(_members))]
        _members[email] = (doc, at)


def _member(email, token):
    """The caller's own document, None if missing."""
    before = _members.get(email)
    if before and time.time() - before[1] < RECHECK:
        return before[0]
    d = _allowed("GET", token, email)
    doc = _parse(d) if d else None
    if _members.get(email) is before:  # otherwise an admin changed it meanwhile: the next call reads again
        _remember(email, doc, time.time())
    return doc


def clean_email(email):
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise HTTPException(400, T("email non valida"))
    return email


def _row(email, doc):
    used, limit = quota(email)
    seen = _seen.get(email)
    return {"email": email, **doc, "limit": limit, "used": used, "at_limit": used >= limit,
            "last_seen": seen and dt.datetime.fromtimestamp(seen, dt.timezone.utc).isoformat(timespec="seconds")}


def list_users(token):
    out = []
    for d in _pages(token, "/allowed"):
        email, doc = d["name"].rsplit("/", 1)[1], _parse(d)
        _remember(email, doc, time.time())
        out.append(_row(email, doc))
    return out


def set_user(token, email, doc):
    fields = {"role": {"stringValue": doc["role"]}, "status": {"stringValue": doc["status"]}}
    if doc["daily"] is not None:
        fields["daily"] = {"integerValue": str(doc["daily"])}
    _allowed("PATCH", token, email, json={"fields": fields})
    _remember(email, doc, 0)  # time 0: the next call reads it again
    return _row(email, doc)


def remove_user(token, email):
    _allowed("DELETE", token, email)
    _remember(email, None, 0)


def forget(uid, email):
    """After the account is deleted, or when it may be: the next call reads everything again."""
    _remember(email, None, 0)
    _seen.pop(email, None)
    _checked.pop(uid, None)


def reset_user(email):
    with _lock:
        _by_user.pop((("data", email), DAY), None)


# ------------------------------------------------------------------ instruments without a price: tickets/{ISIN}
# Anonymous on purpose: a ticket never says who asked, and `created` is only a day, because a time could be matched
# with the last call of a user.
ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
_retrying = threading.Lock()
_manual = (0, None)  # (time of the count, tickets waiting for the admin)


def clean_isin(isin):
    isin = isin.strip().upper()
    if ISIN.fullmatch(isin):
        digits = "".join(str(int(c, 36)) for c in isin)[::-1]  # Luhn on the letters turned into numbers
        if sum(int(d) for d in digits[::2]) + sum(sum(divmod(2 * int(d), 10)) for d in digits[1::2]) in range(0, 1000, 10):
            return isin
    raise HTTPException(400, T("ISIN non valido: controlla di averlo scritto per intero e senza errori"))


def _utc(seconds):
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).isoformat(timespec="seconds")


def _ticket(d):
    f = d.get("fields", {})
    return {"isin": d["name"].rsplit("/", 1)[1], "status": f.get("status", {}).get("stringValue"),
            "tries": int(f.get("tries", {}).get("integerValue", 0)),
            **{k: f.get(k, {}).get("stringValue") for k in ("created", "last_try", "symbol")}}


def get_ticket(token, isin):
    d = _firestore("GET", token, "/tickets/" + isin)
    return _ticket(d) if d else None


def open_ticket(token, email, isin):
    """The ticket of this ISIN, created if missing; `new` says if this call created it."""
    if wait := _count(_by_user, ("tickets", email), PER_USER_TICKETS, DAY):
        raise _too_many(wait, T("Puoi segnalare al massimo {0} titoli al giorno: riprova domani", PER_USER_TICKETS))
    ticket = get_ticket(token, isin)
    if ticket:
        return {**ticket, "new": False}
    fields = {"status": {"stringValue": "open"}, "tries": {"integerValue": "0"}, "created": {"stringValue": _utc(time.time())[:10]}}
    d = _firestore("POST", token, "/tickets", params={"documentId": isin}, json={"fields": fields})
    ticket = _ticket(d) if d else get_ticket(token, isin)  # None: somebody else created it meanwhile
    if not ticket:
        raise HTTPException(503, T("Segnalazione non riuscita, riprova"))
    return {**ticket, "new": bool(d)}


def _sorted(tickets):
    order = {"manual": 0, "open": 1, "done": 2}
    tickets = sorted(tickets, key=lambda t: t["created"] or "", reverse=True)
    return sorted(tickets, key=lambda t: order.get(t["status"], 0))


def _counted(tickets):
    global _manual
    _manual = (time.time(), sum(t["status"] == "manual" for t in tickets))
    return _sorted(tickets)


def list_tickets(token):
    return _counted([_ticket(d) for d in _pages(token, "/tickets")])


def manual_tickets(token):
    """How many tickets wait for the admin."""
    global _manual
    if _manual[1] is None or time.time() - _manual[0] >= RECHECK:
        at = time.time()
        where = {"fieldFilter": {"field": {"fieldPath": "status"}, "op": "EQUAL", "value": {"stringValue": "manual"}}}
        r = _firestore("POST", token, ":runAggregationQuery", json={"structuredAggregationQuery": {
            "structuredQuery": {"from": [{"collectionId": "tickets"}], "where": where}, "aggregations": [{"alias": "n", "count": {}}]}})
        _manual = (at, next((int(x["result"]["aggregateFields"]["n"]["integerValue"]) for x in r or [] if "result" in x), 0))
    return _manual[1]


def _change_ticket(token, isin, values, version=None):
    """Write some fields (None removes one). None: the ticket is gone or, with `version`, has changed since."""
    global _manual
    fields = {k: {"integerValue": str(v)} if isinstance(v, int) else {"stringValue": v} for k, v in values.items() if v is not None}
    d = _firestore("PATCH", token, "/tickets/" + isin, json={"fields": fields}, params={
        "updateMask.fieldPaths": list(values), **({"currentDocument.updateTime": version} if version else {"currentDocument.exists": "true"})})
    _manual = (0, None)
    return _ticket(d) if d else None


def set_ticket(token, isin, symbol):
    """Close it with a symbol or, without one, start again from zero."""
    ticket = _change_ticket(token, isin, {"status": "done", "symbol": symbol} if symbol
                            else {"status": "open", "symbol": None, "tries": 0, "last_try": None})
    if not ticket:
        raise HTTPException(404, T("Segnalazione non trovata: ricarica la pagina"))
    return ticket


def remove_ticket(token, isin):
    global _manual
    _firestore("DELETE", token, "/tickets/" + isin)
    _manual = (0, None)


def retry_tickets(token, find):
    """Look again for the open tickets not tried recently; find(isin) returns a symbol that has a quote, or ""."""
    if not _retrying.acquire(blocking=False):  # another window is already at it
        return list_tickets(token)
    try:
        started, tickets, versions = time.time(), {}, {}
        for d in _pages(token, "/tickets"):
            t = _ticket(d)
            tickets[t["isin"]], versions[t["isin"]] = t, d["updateTime"]
        due = [t for t in tickets.values() if t["status"] == "open" and (t["last_try"] or "") < _utc(started - RETRY_AFTER)]
        for t in sorted(due, key=lambda t: t["last_try"] or "")[:RETRY_MAX]:
            if time.time() - started > RETRY_SECONDS:
                break
            isin, tries, symbol = t["isin"], t["tries"] + 1, find(t["isin"])
            values = {"status": "done", "symbol": symbol} if symbol else {"status": "manual" if tries >= MAX_TRIES else "open"}
            new = _change_ticket(token, isin, {**values, "tries": tries, "last_try": _utc(time.time())}, versions[isin])
            tickets[isin] = new or get_ticket(token, isin)  # changed by the admin during the lookup: their choice stays
        return _counted([t for t in tickets.values() if t])
    finally:
        _retrying.release()
