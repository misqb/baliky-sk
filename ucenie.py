"""Učenie na príkladoch: používateľ pri e-maile označí správne údaje a pravidlo si zapamätá, kde u toho odosielateľa sú.

Žiadna AI ani internet. Pravidlo = odosielateľ + text tesne pred hodnotou + tvar hodnoty.
"""
from __future__ import annotations

import json
import re
import secrets
import unicodedata
from pathlib import Path

POLIA = ("cislo", "pin", "miesto", "nazov")
MAX_PRAVIDIEL = 200
_SMETI = re.compile("[​‌‍⁠﻿­͏*]")
_ODKAZ = re.compile(r"<?https?://\S+")
_VERZALKY = re.compile(r"[A-Z0-9][A-Z0-9 \-]*", re.I)


def spolocne() -> list[dict]:
    """Pravidlá od používateľov, ktoré autor skontroloval a sú súčasťou vydania (pravidla.json)."""
    try:
        d = json.loads((Path(__file__).parent / "pravidla.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for p in d if isinstance(d, list) else []:
        try:
            if p["pole"] in POLIA:
                ok = bool(p["od"] and len(p["pred"]) >= 3 and p["kde"] in ("riadok", "pod")) and re.compile(p.get("tvar", "x")) is not None \
                    and (p["pole"] not in ("cislo", "pin") or bool(p["tvar"]))
            else:
                ok = p["pole"] in ("stav", "ignoruj") and bool(p["od"] and p["predmet"]) and (p["pole"] == "ignoruj" or bool(p["stav"]))
        except (KeyError, TypeError, re.error):
            ok = False
        if ok:
            out.append(p)
    return out


def _norm(t: str) -> str:
    """Bez diakritiky, malé písmená, číslice ako # – s rovnakou dĺžkou, aby sedeli pozície."""
    out = []
    for ch in t:
        z = unicodedata.normalize("NFD", ch.lower())[:1] or ch
        out.append("#" if z.isdigit() else z)
    return "".join(out)


def riadky(text: str) -> list[str]:
    t = _ODKAZ.sub(" ", _SMETI.sub("", (text or "").replace("\r", "").replace(" ", " ")))
    return [r for r in (re.sub(r"[ \t]+", " ", x).strip() for x in t.split("\n")) if r and r not in ("<", ">")]


def odosielatel(sender: str, text: str) -> str:
    """Doména pôvodného odosielateľa (aj z preposlaného e-mailu), napr. „obchod.sk“."""
    m = re.search(r"(?im)^[\s>*]*(?:from|od|von)\s*:\**\s*(.+)$", text or "")
    for zdroj in ((m.group(1) if m else ""), sender or ""):
        if a := re.search(r"@([\w-]+(?:\.[\w-]+)+)", zdroj):
            casti = a.group(1).lower().split(".")
            return ".".join(casti[-3:] if len(casti) > 2 and len(casti[-2]) <= 3 else casti[-2:])  # obchod.co.uk
    return ""


def vzor_predmetu(predmet: str) -> str:
    p = re.sub(r"^\s*(?:(?:fwd?|fw|re|tr|pres)\s*:\s*)+", "", predmet or "", flags=re.I)
    return re.sub(r"#+", "#", re.sub(r"\s+", " ", _norm(p))).strip()[:120]


def _tvar(pole: str, hodnota: str) -> str:
    h = re.sub(r"[ \-]", "", hodnota)
    n = len(h)
    if pole == "pin":
        return rf"\d(?:[ \-]?\d){{{max(2, n - 2)},{n}}}" if h.isdigit() else rf"(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{{{n}}}"
    if h.isdigit():
        return rf"\d(?:[ \-]?\d){{{n - 1}}}"
    if m := re.fullmatch(r"([A-Za-z]{1,4})(\d+)([A-Za-z]{0,3})", h):  # Z1234567890, RR123456789SK
        zac = m.group(1) if len(m.group(1)) == 1 else rf"[A-Za-z]{{{len(m.group(1))}}}"
        return rf"{zac}[ \-]?\d(?:[ \-]?\d){{{len(m.group(2)) - 1}}}" + (rf"[ \-]?[A-Za-z]{{{len(m.group(3))}}}" if m.group(3) else "")
    return rf"[A-Za-z0-9](?:[ \-]?[A-Za-z0-9]){{{n - 1}}}"


def _navestie(pred: str) -> str:
    """Posledné slová pred hodnotou, najviac 40 znakov."""
    pred = pred.rstrip()
    if len(pred) > 40:
        pred = pred[-40:]
        pred = pred[pred.find(" ") + 1:] if " " in pred else pred
    return pred


def _vytiahni(p: dict, r: list[str]) -> str:
    for i, riadok in enumerate(r):
        n = _norm(riadok)
        if p["kde"] == "pod":
            if not n.endswith(p["pred"]) or i + 1 >= len(r):
                continue
            kus = r[i + 1]
        else:
            j = n.find(p["pred"])
            if j < 0:
                continue
            kus = riadok[j + len(p["pred"]):]
        kus = kus.lstrip(" :#=-–.„\"'([")
        if p["pole"] in ("cislo", "pin"):
            if m := re.match(rf"({p['tvar']})(?![A-Za-z0-9])", kus, re.I):
                return re.sub(r"[ \-]", "", m.group(1)).upper()
        else:
            if p.get("koniec"):
                kus = kus.split(p["koniec"], 1)[0]
            kus = kus.strip(" .,;“\"'")
            if 2 <= len(kus) <= 160:
                return kus
    return ""


def nauc(od: str, pole: str, hodnota: str, text: str, dopravca: str = "") -> dict | None:
    """Pravidlo z príkladu; None = hodnota v texte nie je alebo pred ňou nie je nič, podľa čoho ju nabudúce nájsť."""
    hodnota = " ".join((hodnota or "").split())
    if not od or pole not in POLIA or len(re.sub(r"\W", "", hodnota)) < 3:
        return None
    if pole in ("cislo", "pin"):
        if not _VERZALKY.fullmatch(hodnota):
            return None
        hladaj = r"[ \-]?".join(re.escape(z) for z in re.sub(r"[ \-]", "", hodnota))
        hladaj = rf"(?<![A-Za-z0-9]){hladaj}(?![A-Za-z0-9])"
        ocakavane = re.sub(r"[ \-]", "", hodnota).upper()
    else:
        hladaj = re.escape(hodnota).replace(r"\ ", r"\s+")
        ocakavane = hodnota.strip(" .,;“\"'")
    r = riadky(text)
    for i, riadok in enumerate(r):
        for m in re.finditer(hladaj, riadok, re.I):
            pred, kde = _navestie(_norm(riadok[:m.start()])), "riadok"
            if len(re.sub(r"[^a-z]", "", pred)) < 3:
                if not i or re.search(r"[a-z]", _norm(riadok[:m.start()])):
                    continue
                pred, kde = _navestie(_norm(r[i - 1])), "pod"
                if len(re.sub(r"[^a-z]", "", pred)) < 3:
                    continue
            p = {"od": od, "pole": pole, "pred": pred, "kde": kde}
            if pole in ("cislo", "pin"):
                p["tvar"] = _tvar(pole, hodnota)
            else:
                za = riadok[m.end():]
                k = re.match(r"\s*[^\w\s]", za)  # čím hodnota končí: „ (“, „,“ …
                if za.strip(" .,;“\"'") and not k:
                    continue
                p["koniec"] = k.group(0) if za.strip(" .,;“\"'") else ""
            if pole == "cislo" and dopravca:
                p["dopravca"] = dopravca
            if _vytiahni(p, r).upper() == ocakavane.upper():  # pravidlo musí na príklade naozaj fungovať
                return {"id": secrets.token_hex(4), **p}
    return None


def pouzi(pravidla: list[dict], od: str, predmet: str, text: str) -> dict:
    """Údaje podľa naučených pravidiel: cislo, dopravca, pin, miesto, nazov, stav alebo ignoruj=True."""
    moje = [p for p in pravidla if p.get("od") == od] if od else []
    if not moje:
        return {}
    vp, out, r = vzor_predmetu(predmet), {}, riadky(text)
    for p in moje:
        if p["pole"] == "ignoruj" and p["predmet"] == vp:
            return {"ignoruj": True}
        if p["pole"] == "stav" and p["predmet"] == vp:
            out.setdefault("stav", p["stav"])
        elif p["pole"] in POLIA and p["pole"] not in out and (h := _vytiahni(p, r)):
            out[p["pole"]] = h
            if p["pole"] == "cislo" and p.get("dopravca"):
                out["dopravca"] = p["dopravca"]
    return out


def pridaj(pravidla: list[dict], p: dict) -> None:
    """Nové pravidlo nahradí staré na to isté; najnovšie má prednosť."""
    kluc = ("od", "pole", "pred", "predmet")
    pravidla[:] = [p] + [x for x in pravidla if any(x.get(k) != p.get(k) for k in kluc)
                         and not (p["pole"] in ("stav", "ignoruj") and x["pole"] in ("stav", "ignoruj")
                                  and x["od"] == p["od"] and x.get("predmet") == p["predmet"])]
    del pravidla[MAX_PRAVIDIEL:]
