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


def _navestia(pred: str) -> list[str]:
    """Možné návestia od najkratšieho: len posledná veta bez čísel (adresa či dátum pred ňou sú nabudúce iné), potom dlhšie."""
    dlhe = _navestie(pred)
    kratke = re.split(r"[.!?;,]\s+|\S*#\S*\s*", dlhe)[-1].strip()
    return [x for x in dict.fromkeys((kratke, dlhe)) if len(re.sub(r"[^a-z]", "", x)) >= 3]


def _vytiahni(p: dict, r: list[str]) -> str:
    for i, riadok in enumerate(r):
        for kus in _kusy(p, r, i, riadok):
            if h := _hodnota(p, kus):
                return h
    return ""


def _kusy(p: dict, r: list[str], i: int, riadok: str) -> list[str]:
    """Texty hneď za každým výskytom návestia."""
    n = _norm(riadok)
    if p["kde"] == "pod":
        return [r[i + 1]] if n.endswith(p["pred"]) and i + 1 < len(r) else []
    return [riadok[m.end():] for m in re.finditer(r"(?<![a-z])" + re.escape(p["pred"]), n)]


def _hodnota(p: dict, kus: str) -> str:
    kus = kus.lstrip(" :#=-–.„\"'([")
    if p["pole"] in ("cislo", "pin"):
        m = re.match(rf"({p['tvar']})(?![A-Za-z0-9])", kus, re.I)
        return re.sub(r"[ \-]", "", m.group(1)).upper() if m else ""
    if p.get("koniec"):
        kus = kus.split(p["koniec"], 1)[0]
    kus = kus.strip(" .,;“\"'")
    return kus if 2 <= len(kus) <= 160 else ""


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
            navestia, kde = _navestia(_norm(riadok[:m.start()])), "riadok"
            if not navestia:
                if not i or re.search(r"[a-z]", _norm(riadok[:m.start()])):
                    continue
                navestia, kde = _navestia(_norm(r[i - 1])), "pod"
            for pred in navestia:
                p = {"od": od, "pole": pole, "pred": pred, "kde": kde}
                if pole in ("cislo", "pin"):
                    p["tvar"] = _tvar(pole, hodnota)
                    if pole == "cislo" and dopravca:
                        p["dopravca"] = dopravca
                    konce = [None]
                else:
                    za = riadok[m.end():]  # čím hodnota končí: „ (“, „,“, „ do“ … – prvé, čo na príklade funguje
                    konce = [k.group(0) for v in (r"\s*[^\w\s]", r"\s*[^\w\s]?\s*\S+(?=\s|$)", r"\s*\S+\s+\S+(?=\s|$)")
                             if (k := re.match(v, za)) and not re.search(r"\d", k.group(0))] if za.strip(" .,;“\"'") else [""]
                for koniec in konce:
                    if koniec is not None:
                        p["koniec"] = koniec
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


# ---------- SMS, upozornenia appiek a vložený text ----------
# odosielateľ sa nedá zistiť ako pri e-maile, preto pravidlo platí pre správy s určitým slovom: od = „sms:dpd“
SMS = "sms:"


def _ma_slovo(znak: str, text: str) -> bool:
    return bool(znak) and re.search(rf"(?<![a-z#]){re.escape(znak)}(?![a-z#])", text) is not None


def od_znaku(znak: str, text: str) -> str:
    """„sms:<slovo>“, ak je slovo v texte naozaj."""
    z = " ".join(_norm(znak or "").split())
    return SMS + z if len(re.sub(r"[^a-z]", "", z)) >= 3 and _ma_slovo(z, " ".join(_norm(text).split())) else ""


def vzor_vety(veta: str, text: str) -> str:
    v = " ".join(riadky(_norm(veta or "")))
    return v if len(re.sub(r"[^a-z]", "", v)) >= 6 and v in " ".join(riadky(_norm(text))) else ""


def pouzi_text(pravidla: list[dict], text: str) -> dict:
    cely, r, out = " ".join(riadky(_norm(text))), riadky(text), {}
    for p in pravidla:  # out["znak"] = slovo, podľa ktorého sa hľadá balík, keď v správe nie je číslo
        if not str(p.get("od", "")).startswith(SMS) or not _ma_slovo(p["od"][len(SMS):], cely):
            continue
        if p["pole"] in ("stav", "ignoruj"):
            if p["predmet"] in cely:
                out.setdefault("znak", p["od"][len(SMS):])
                if p["pole"] == "ignoruj":
                    return {"ignoruj": True}
                out.setdefault("stav", p["stav"])
        elif p["pole"] in POLIA and p["pole"] not in out and (h := _vytiahni(p, r)):
            out.setdefault("znak", p["od"][len(SMS):])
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
