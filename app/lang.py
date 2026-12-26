"""Language of each request, from Accept-Language. The Italian text is the key: words/<language>.json has the translations, shared with build.mjs."""
import json
import re
from contextvars import ContextVar, copy_context
from pathlib import Path


def read(folder):  # the same files as build.mjs
    return {f.stem: json.loads(f.read_text("utf-8")) for f in sorted(folder.glob("*.json")) if re.fullmatch(r"(?!it)[a-z]{2}\.json", f.name)}


WORDS = read(Path(__file__).parent / "words")
LANGS = ("it", *WORDS)
LABELS = {*json.loads((Path(__file__).parent / "words/labels.json").read_text("utf-8"))}  # stored in Italian, translated where they are shown
PORTFOLIOS = {"Attuale", "Attuale senza obbligazioni", "Laboratorio", "Pesi uguali"}  # the names that the app gives
current = ContextVar("lang", default="it")


def pick(header):
    """The language with the highest weight among ours, the first one if equal."""
    best, top = "en" if "en" in LANGS else "it", 0
    for part in (header or "").split(","):
        m = re.fullmatch(r"([a-z]+)(?:-[a-z0-9-]+)?\s*(?:;\s*q=([01](?:\.[0-9]{0,3})?))?", part.strip().lower())
        if m and m[1] in LANGS and float(m[2] or 1) > top:
            best, top = m[1], float(m[2] or 1)
    return best


def T(text, *args):
    text = WORDS.get(current.get(), {}).get(text, text)
    return re.sub(r"\{([0-9]+)\}", lambda m: str(args[int(m[1])]) if int(m[1]) < len(args) else m[0], text)


def number(x):
    """With the decimal separator of the language."""
    return str(x) if current.get() == "en" else str(x).replace(".", ",")


def percent(x, digits=0):
    return number(f"{x * 100:.{digits}f}") + ("\u00a0%" if current.get() in ("de", "es") else "%")


def label(x, known=LABELS):
    return WORDS.get(current.get(), {}).get(x, x) if x in known else x


def portfolio(name):
    """The other names were written by the user, also when they are the ones of a region."""
    return label(name, PORTFOLIOS)


def each(f):
    """What f() gives in every language."""
    return [(c := copy_context()).run(current.set, code) and c.run(f) for code in LANGS]
