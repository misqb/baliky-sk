"""Balíky SK – správca zásielok: evidencia, sledovanie, spracovanie e-mailov a SMS."""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
from pathlib import Path
from datetime import timedelta

from aiohttp import web
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import dopravcovia as dop
from . import ucenie
from .const import (
    DOMAIN, DOPRAVCOVIA, EVENT_NOVY, EVENT_PENIAZE, EVENT_REKLAMACIA, EVENT_TEXT, EVENT_ULOHA, EVENT_ZDIELANY_TEXT,
    EVENT_ZMENA, INE, O_DENNIK, O_DHL, O_DOPRAVCOVIA, O_IMAP, O_MAPA, O_MIESTA, O_OSOBY, O_PRIPOMIENKY, PREDVOLENE,
    SIGNAL, SPOLOCNY, SPOLOCNY_MENO, STAVY,
    O_ARCHIV, SETRNE, SETRNE_MINUT,
)

_LOGGER = logging.getLogger(__name__)
ARCHIV_MAX = 300
OBR_MAX = 6 * 1024 * 1024
OBR_NAZOV = re.compile(r"^[0-9a-f]{20}\.(jpg|png|webp)$")
VRATKA_TEXT = "Vratka – odniesť na podacie miesto"
PENIAZE_PRVA_DNI = 14     # po koľkých dňoch od odovzdania vratky pripomenúť vrátenie peňazí
PENIAZE_OPAKOVAT_DNI = 3  # potom každé X dni, kým niekto nepotvrdí
REKLAMACIA_LEHOTA_DNI = 30   # zákonná lehota na vybavenie reklamácie (od doručenia predajcovi)
REKLAMACIA_PRVA_DNI = 25     # prvá pripomienka pred koncom lehoty
REKLAMACIA_OPAKOVAT_DNI = 3
REKLAMACIA_VYSLEDKY = {"opravene": "Opravené", "vymenene": "Vymenené za nové", "peniaze": "Vrátené peniaze", "zamietnute": "Zamietnutá"}
NOMINATIM = "https://nominatim.openstreetmap.org/search"


def kedy_dorucene(b) -> str:
    """Čas doručenia podľa dopravcu (posledná udalosť pri stave doručené), inak ''."""
    if b.get("dorucene_kedy"):
        return b["dorucene_kedy"]
    if b.get("stav") == "dorucene":
        d = [str(u.get("datum")) for u in b.get("udalosti") or [] if u.get("datum")]
        if d:
            return max(d)
    return ""


class Manazer:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        o = {**PREDVOLENE, **entry.options}
        self.moznosti = o
        self.osoby: dict[str, dict] = {x["id"]: x for x in o[O_OSOBY]}
        self.miesta_dor: dict[str, dict] = {x["id"]: x for x in o[O_MIESTA]}
        self.sledovane: set[str] = set(o[O_DOPRAVCOVIA])
        self._stiahnute: dict = {}  # číslo → kedy sa naposledy sťahoval stav
        dop.DHL_KLUC = (o[O_DHL] or "").strip()
        self.store = Store(hass, 1, f"{DOMAIN}.data")
        self.baliky: dict[str, dict] = {}
        self.geo: dict[str, list | None] = {}
        self.archiv: dict[str, dict] = {}
        self._lock = asyncio.Lock()
        self._geo_lock = asyncio.Lock()
        self.adresy = {k: (x.get("adresa") or "").strip() for k, x in self.miesta_dor.items()}  # kam -> adresa
        self.store_emaily = Store(hass, 1, f"{DOMAIN}.emaily")
        self.emaily: list[dict] = []  # denník prijatých e-mailov (najnovšie prvé)
        self.pravidla: list[dict] = []  # čo používateľ naučil (ucenie.py)
        self.texty: list[dict] = []  # posledné SMS a texty o balíkoch
        self.spolocne: list[dict] = []  # pravidlá dodané s integráciou

    # ---------- ľudia a miesta z nastavení ----------
    def meno(self, osoba: str) -> str:
        if osoba == SPOLOCNY:
            return SPOLOCNY_MENO
        return self.osoby.get(osoba, {}).get("meno", "")

    def je_osoba(self, osoba) -> bool:
        return osoba == SPOLOCNY or osoba in self.osoby

    def osoba_id(self, hodnota) -> str:
        """Interné ID osoby z ID alebo mena (v službách sa dá použiť oboje); neznáma = chyba."""
        v = str(hodnota or "").strip()
        if not v or v.lower() in ("nikto", "none"):
            return ""
        if v in self.osoby or v == SPOLOCNY:
            return v
        for k, x in self.osoby.items():
            if x["meno"].lower() == v.lower():
                return k
        if v.lower() == SPOLOCNY_MENO.lower():
            return SPOLOCNY
        raise ServiceValidationError(f"Neznáma osoba: {v}")

    def kam_nazov(self, kam: str) -> str:
        return "Iné" if kam == INE else self.miesta_dor.get(kam, {}).get("nazov", "")

    def kam_z_adresy(self, adresa: str) -> str:
        for kam, vzor in self.adresy.items():
            if vzor and dop.zhoda_adresy(adresa, vzor):
                return kam
        return "ine"

    async def nacitaj(self):
        d = await self.store.async_load() or {}
        self.baliky = d.get("baliky", {})
        self.geo = {k: v for k, v in d.get("geo", {}).items() if v}  # nenájdené skús znova po reštarte
        self.archiv = d.get("archiv", {})
        for b in list(self.baliky.values()) + list(self.archiv.values()):
            if not b.get("dorucene_kedy") and b.get("stav") == "dorucene":
                b["dorucene_kedy"] = kedy_dorucene(b)
        for b in list(self.baliky.values()) + list(self.archiv.values()):  # osoba / miesto medzitým odstránené v nastaveniach
            if not self.je_osoba(b.get("majitel", SPOLOCNY)):
                b["majitel"] = SPOLOCNY
            if b.get("vyzdvihne") and b["vyzdvihne"] not in self.osoby:
                b["vyzdvihne"] = ""
            if b.get("kam") and b["kam"] != INE and b["kam"] not in self.miesta_dor:
                b["kam"] = ""
        for b in self.baliky.values():  # adresa z e-mailu → kam vždy podľa aktuálnych nastavení
            if b.get("adresa"):
                b["kam"] = self.kam_z_adresy(b["adresa"])

    @callback
    def uloz(self):
        self.store.async_delay_save(lambda: {"baliky": self.baliky, "geo": self.geo, "archiv": self.archiv}, 2)
        async_dispatcher_send(self.hass, SIGNAL)

    async def uloz_hned(self) -> None:
        """Pred vypnutím / znovunačítaním integrácie – nečakaj na odložené uloženie."""
        await self.store.async_save({"baliky": self.baliky, "geo": self.geo, "archiv": self.archiv})
        await self.store_emaily.async_save(self._emaily_data())

    # ---------- operácie ----------
    async def pridat(self, cislo, nazov="", dopravca="auto", od="", ocakavane=None, miesto="", zdroj="ručne", smer="prijimam", majitel=SPOLOCNY, pin="", vratka=False, peniaze=False, reklamacia=False, rma=""):
        if vratka or reklamacia:
            smer = "odosielam"
        c = dop.norm_cislo(cislo) if cislo else f"M{int(dt_util.utcnow().timestamp())}"
        if not dopravca or dopravca == "auto":
            dopravca = dop.detekuj(c) if cislo else "ine"
        if c in self.archiv and c not in self.baliky:
            if zdroj != "ručne":  # starý e-mail/SMS o balíku z histórie – ignoruj
                _LOGGER.info("Balík %s je v histórii – ignorujem (%s)", c, zdroj)
                return c
            self.obnovit(c)
        b = self.baliky.get(c)
        if b:  # už existuje – iba doplniť
            for k, v in (("nazov", nazov), ("od", od), ("ocakavane", ocakavane), ("miesto_rucne", miesto)):
                if v:
                    b[k] = str(v)
            if b.get("prevzate") and zdroj == "ručne":
                b["prevzate"] = False
                self._zrus_storno(b)
            if zdroj == "ručne" and smer in ("prijimam", "odosielam"):
                b["smer"] = smer
            if zdroj == "ručne" and self.je_osoba(majitel):
                b["majitel"] = majitel
            if pin:
                b["pin"] = str(pin).strip()
            if vratka and zdroj == "ručne":
                self._nastav_vratku(b, True)
            if peniaze and b.get("vratka"):
                b["peniaze"] = True
            if reklamacia and zdroj == "ručne":
                b["reklamacia"] = True
                b["smer"] = "odosielam"
            if rma:
                b["rma"] = str(rma).strip()
        else:
            b = self.baliky[c] = {
                "cislo": c,
                "dopravca": dopravca,
                "nazov": nazov or "",
                "od": od or "",
                "ocakavane": str(ocakavane) if ocakavane else "",
                "miesto_rucne": miesto or "",
                "zdroj": zdroj,
                "pridane": dt_util.now().isoformat(timespec="seconds"),
                "stav": "neznamy" if dopravca in self.sledovane else "na_ceste",
                "stav_text": "" if dopravca in self.sledovane else (
                    "Objednávka – číslo zásielky doplním z e-mailu/SMS" if dopravca == "alza" else "Stav doplním z e-mailu alebo SMS"),
                "miesto": "",
                "udalosti": [],
                "prevzate": False,
                "smer": smer if smer in ("prijimam", "odosielam") else "prijimam",
                "majitel": majitel if self.je_osoba(majitel) else SPOLOCNY,
                "vyzdvihne": "",
                "pin": str(pin or "").strip(),
            }
            if reklamacia and not vratka:
                b["reklamacia"] = True
                b["rma"] = str(rma or "").strip()
            if vratka:
                self._nastav_vratku(b, True)
                b["peniaze"] = bool(peniaze)
            if zdroj != "ručne":
                self.hass.bus.async_fire(EVENT_NOVY, self._event_data(b))
        b["link"] = "" if b.get("vratka") else (dop.link(b["dopravca"], c) or "")
        await self._geokoduj(b)
        self.uloz()
        await self.aktualizuj_jeden(c)
        self.uloz()
        return c

    async def upravit(self, cislo, **kw):
        c = dop.norm_cislo(cislo)
        b = self.baliky.get(c)
        if not b:
            raise ServiceValidationError(f"Balík {cislo} neexistuje")
        nove = dop.norm_cislo(kw.pop("nove_cislo", None) or "") or c
        dopravca = kw.pop("dopravca", None)
        if nove != c:  # oprava čísla zásielky -> začni sledovať odznova
            if nove in self.baliky:
                raise ServiceValidationError(f"Balík {nove} už existuje")
            b = self.baliky.pop(c)
            b.update(cislo=nove, udalosti=[], miesto="", ulozene_do="", stav="neznamy", stav_text="")
            b.pop("aktualizovane", None)
            b.pop("chyba", None)
            self.baliky[nove] = b
            if not dopravca or dopravca == "auto":
                dopravca = dop.detekuj(nove)
        if dopravca and dopravca != "auto" and dopravca != b["dopravca"]:
            b["dopravca"] = dopravca
            if nove == c:
                b.update(udalosti=[], miesto="", stav="neznamy", stav_text="")
        vratka = kw.pop("vratka", None)
        peniaze = kw.pop("peniaze", None)
        if vratka is not None and bool(vratka) != bool(b.get("vratka")):
            self._nastav_vratku(b, bool(vratka))
        if peniaze is not None:
            b["peniaze"] = bool(peniaze) and bool(b.get("vratka") or b.get("zrusene"))
        reklamacia = kw.pop("reklamacia", None)
        if reklamacia is not None:
            b["reklamacia"] = bool(reklamacia) and not b.get("vratka")
            if b["reklamacia"]:
                b["smer"] = "odosielam"
            else:
                for k in ("reklamacia_vybavena", "reklamacia_vysledok", "reklamacia_potvrdil", "reklamacia_notif"):
                    b.pop(k, None)
        if b.get("vratka") and b["stav"] != "odniest" and not b.get("prevzate") and not b.get("udalosti"):
            b.update(stav="odniest", stav_text=VRATKA_TEXT)
        if b["dopravca"] not in self.sledovane and b["stav"] == "neznamy":
            b.update(stav="na_ceste", stav_text="Stav doplním z e-mailu alebo SMS")
        b["link"] = "" if b.get("vratka") else (dop.link(b["dopravca"], nove) or "")
        for k, v in kw.items():
            if v is None:
                continue
            if k == "miesto":
                b["miesto_rucne"] = str(v).strip()
            elif k == "stav":
                if v:
                    self._nastav_stav(b, v, STAVY.get(v, v) + " (ručne)")
            elif k == "smer":
                if v in ("prijimam", "odosielam") and not b.get("vratka"):
                    b["smer"] = v
            elif k == "majitel":
                if v and self.je_osoba(self.osoba_id(v)):
                    b["majitel"] = self.osoba_id(v)
            elif k == "pin":
                novy_pin = str(v).strip()
                if novy_pin != b.get("pin", "") and novy_pin and b.get("vyzdvihne") and "vyzdvihne" not in kw:
                    b["pin"] = novy_pin
                    d = self._event_data(b)
                    d["od_koho"] = "PIN doplnený –"
                    self.hass.bus.async_fire(EVENT_ULOHA, d)
                b["pin"] = novy_pin
            elif k == "vyzdvihne":
                self.zaukolovat(b["cislo"], v, uloz=False)
            elif k == "kam":
                if v == "" or v == INE or v in self.miesta_dor:
                    b["kam"] = v
            elif k == "peniaze_lehota":
                b["peniaze_lehota"] = int(v)
                b.pop("peniaze_notif", None)
            elif k == "adresa":
                b["adresa"] = str(v).strip()
                if b["adresa"] and not kw.get("kam"):
                    b["kam"] = self.kam_z_adresy(b["adresa"])
            else:
                b[k] = str(v).strip()
        await self._geokoduj(b)
        self.uloz()
        if nove != c or dopravca or vratka is not None:
            await self.aktualizuj_jeden(nove)
            self.uloz()
        return nove

    def _nastav_vratku(self, b, zap):
        """Vratka do e-shopu – bez sledovania, čaká sa na odnesenie (kód/QR/PIN)."""
        if zap:
            b["vratka"] = True
            b["smer"] = "odosielam"
            b["udalosti"] = []
            b["miesto"] = ""
            b.pop("chyba", None)
            b["stav"] = "odniest"  # bez notifikácie zmeny
            b["stav_text"] = VRATKA_TEXT
            b["zmena"] = dt_util.now().isoformat(timespec="seconds")
        else:
            b["vratka"] = False
            b["peniaze"] = False
            b["stav"] = "neznamy" if b["dopravca"] in self.sledovane else "na_ceste"
            b["stav_text"] = "" if b["dopravca"] in self.sledovane else "Stav doplním z e-mailu alebo SMS"

    # ---------- obrázky (QR / screenshot) ----------
    @property
    def obr_dir(self) -> Path:
        return Path(self.hass.config.path(f"{DOMAIN}_obrazky"))

    def _zmaz_obrazok(self, b):
        n = b.pop("obrazok", None) if b else None
        if n and OBR_NAZOV.match(n):
            p = self.obr_dir / n
            self.hass.async_add_executor_job(lambda: p.unlink(missing_ok=True))

    async def nastav_obrazok(self, cislo, data: bytes | None):
        b = self.baliky.get(dop.norm_cislo(cislo)) or self.archiv.get(dop.norm_cislo(cislo))
        if not b:
            raise web.HTTPNotFound(text="Balík neexistuje")
        if data:
            if data[:3] == b"\xff\xd8\xff":
                ext = "jpg"
            elif data[:8] == b"\x89PNG\r\n\x1a\n":
                ext = "png"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                ext = "webp"
            else:
                raise web.HTTPUnsupportedMediaType(text="Podporované sú JPG, PNG, WebP")
            n = f"{secrets.token_hex(10)}.{ext}"
            d = self.obr_dir

            def _zapis():
                d.mkdir(exist_ok=True)
                (d / n).write_bytes(data)
            await self.hass.async_add_executor_job(_zapis)
            self._zmaz_obrazok(b)
            b["obrazok"] = n
        else:
            self._zmaz_obrazok(b)
        self.uloz()

    def zaukolovat(self, cislo, kto, od_koho="", uloz=True):
        b = self.baliky.get(dop.norm_cislo(cislo))
        if not b:
            return
        kto = self.osoba_id(kto)
        if kto == b.get("vyzdvihne", ""):
            return
        b["vyzdvihne"] = kto
        if kto:
            d = self._event_data(b)
            d["od_koho"] = od_koho
            self.hass.bus.async_fire(EVENT_ULOHA, d)
        if uloz:
            self.uloz()

    def prevzate(self, cislo, hodnota=True):
        b = self.baliky.get(dop.norm_cislo(cislo))
        if b:
            b["prevzate"] = hodnota
            if hodnota:
                b["vyzdvihne"] = ""
            else:
                self._zrus_storno(b)
            b["prevzate_kedy"] = dt_util.now().isoformat(timespec="seconds") if hodnota else ""
            self.uloz()

    def stornovat(self, cislo, zaplatena=False, lehota=None, suma=""):
        """Objednávka zrušená. Zaplatená ostane medzi odoslanými, kým sa nepotvrdí vrátenie peňazí; nezaplatená ide do histórie."""
        b = self.baliky.get(dop.norm_cislo(cislo))
        if not b:
            raise ServiceValidationError(f"Balík {cislo} neexistuje")
        if not b.get("zrusene"):
            b["pred_zrusenim"] = [b.get("stav"), b.get("stav_text", "")]
        ted = dt_util.now().isoformat(timespec="seconds")
        b.update(stav="zrusene", stav_text="Objednávka zrušená", zrusene=ted, zmena=ted, prevzate=True, prevzate_kedy=ted, vyzdvihne="",
                 pin="", peniaze=bool(zaplatena), peniaze_vratene="", peniaze_lehota=int(lehota or PENIAZE_PRVA_DNI), suma=str(suma or "").strip())
        b.pop("peniaze_notif", None)
        if zaplatena:
            self.uloz()
        else:
            self.archivovat(b["cislo"])

    @staticmethod
    def _zrus_storno(b):
        """Vrátenie zrušenej objednávky medzi aktívne."""
        if b.pop("zrusene", None):
            b["stav"], b["stav_text"] = b.pop("pred_zrusenim", None) or ("na_ceste", "")
            b["peniaze"] = False

    def archivovat(self, cislo):
        b = self.baliky.pop(dop.norm_cislo(cislo), None)
        if b is None:
            return
        b["archivovane"] = dt_util.now().isoformat(timespec="seconds")
        b["udalosti"] = b.get("udalosti", [])[-6:]
        b.pop("_kluce", None)
        self.archiv[b["cislo"]] = b
        if len(self.archiv) > ARCHIV_MAX:  # najstaršie preč
            for k in sorted(self.archiv, key=lambda k: self.archiv[k].get("archivovane", ""))[: len(self.archiv) - ARCHIV_MAX]:
                self._zmaz_obrazok(self.archiv.pop(k))
        self.uloz()

    def obnovit(self, cislo):
        c = dop.norm_cislo(cislo)
        b = self.archiv.pop(c, None)
        if b is None:
            if c in self.baliky:  # prevzatý, ešte nearchivovaný
                self.prevzate(c, False)
            return
        b.pop("archivovane", None)
        self._zrus_storno(b)
        b["prevzate"] = False
        b["prevzate_kedy"] = ""
        self.baliky[b["cislo"]] = b
        self.uloz()

    def zmazat_z_historie(self, cislo):
        b = self.archiv.pop(dop.norm_cislo(cislo), None)
        if b is not None:
            self._zmaz_obrazok(b)
            self.uloz()

    def odstranit(self, cislo):
        b = self.baliky.pop(dop.norm_cislo(cislo), None)
        if b is not None:
            self._zmaz_obrazok(b)
            self.uloz()

    # ---------- vrátenie peňazí za vratku ----------
    @staticmethod
    def caka_peniaze(b) -> bool:
        return bool((b.get("vratka") or b.get("zrusene")) and b.get("peniaze") and b.get("prevzate") and not b.get("peniaze_vratene"))

    @staticmethod
    def peniaze_dni(b):
        t = dt_util.parse_datetime(b.get("prevzate_kedy") or "")
        return (dt_util.now().date() - dt_util.as_local(t).date()).days if t else None

    def potvrdit_peniaze(self, cislo, kto="", hodnota=True):
        c = dop.norm_cislo(cislo)
        b = self.baliky.get(c) or self.archiv.get(c)
        if not b:
            return
        if hodnota:
            b["peniaze_vratene"] = dt_util.now().isoformat(timespec="seconds")
            b["peniaze_potvrdil"] = kto if self.je_osoba(kto) else ""
        else:
            b["peniaze_vratene"] = ""
            b["peniaze_potvrdil"] = ""
        b.pop("peniaze_notif", None)
        d = self._event_data(b)
        d["akcia"] = "potvrdene" if hodnota else "zrusene"
        self.hass.bus.async_fire(EVENT_PENIAZE, d)
        self.uloz()

    async def kontrola_peniaze(self, *_):
        """Ak peniaze za vratku neprišli do 14 dní od odovzdania, pripomínaj každé 3 dni."""
        dnes = dt_util.now().date()
        zmena = False
        for b in list(self.baliky.values()) + list(self.archiv.values()):
            if not self.caka_peniaze(b):
                continue
            dni = self.peniaze_dni(b)
            if dni is None or dni < int(b.get("peniaze_lehota") or PENIAZE_PRVA_DNI):
                continue
            posl = dt_util.parse_datetime(b.get("peniaze_notif") or "")
            if posl and (dnes - dt_util.as_local(posl).date()).days < PENIAZE_OPAKOVAT_DNI:
                continue
            b["peniaze_notif"] = dt_util.now().isoformat(timespec="seconds")
            d = self._event_data(b)
            d["akcia"] = "pripomienka"
            d["dni"] = dni
            self.hass.bus.async_fire(EVENT_PENIAZE, d)
            zmena = True
        if zmena:
            self.uloz()

    # ---------- reklamácia ----------
    @staticmethod
    def reklamacia_od(b):
        """Kedy reklamovaný tovar dorazil k predajcovi – odtiaľ beží 30-dňová lehota."""
        k = kedy_dorucene(b) or b.get("dorucene_kedy") or b.get("prevzate_kedy") or (b.get("zmena") if b.get("stav") == "dorucene" else "")
        return dt_util.parse_datetime(k) if k else None

    def caka_reklamacia(self, b) -> bool:
        return bool(b.get("reklamacia") and not b.get("reklamacia_vybavena")
                    and (b.get("stav") == "dorucene" or b.get("prevzate")))

    def reklamacia_dni(self, b):
        t = self.reklamacia_od(b)
        return (dt_util.now().date() - dt_util.as_local(t).date()).days if t else None

    def reklamacia_vybavit(self, cislo, vysledok="", kto="", hodnota=True):
        c = dop.norm_cislo(cislo)
        b = self.baliky.get(c) or self.archiv.get(c)
        if not b:
            return
        if hodnota:
            b["reklamacia_vybavena"] = dt_util.now().isoformat(timespec="seconds")
            b["reklamacia_vysledok"] = vysledok if vysledok in REKLAMACIA_VYSLEDKY else ""
            b["reklamacia_potvrdil"] = kto if self.je_osoba(kto) else ""
            b["prevzate"] = True
            if not b.get("prevzate_kedy"):
                b["prevzate_kedy"] = dt_util.now().isoformat(timespec="seconds")
        else:
            for k in ("reklamacia_vybavena", "reklamacia_vysledok", "reklamacia_potvrdil"):
                b.pop(k, None)
        b.pop("reklamacia_notif", None)
        d = self._event_data(b)
        d["akcia"] = "vybavena" if hodnota else "zrusene"
        d["vysledok"] = REKLAMACIA_VYSLEDKY.get(b.get("reklamacia_vysledok", ""), "")
        self.hass.bus.async_fire(EVENT_REKLAMACIA, d)
        self.uloz()

    async def kontrola_reklamacia(self, *_):
        """Od 25. dňa po doručení predajcovi pripomínaj každé 3 dni, kým nie je vybavená."""
        dnes = dt_util.now().date()
        zmena = False
        for b in list(self.baliky.values()) + list(self.archiv.values()):
            if not self.caka_reklamacia(b):
                continue
            dni = self.reklamacia_dni(b)
            if dni is None or dni < REKLAMACIA_PRVA_DNI:
                continue
            posl = dt_util.parse_datetime(b.get("reklamacia_notif") or "")
            if posl and (dnes - dt_util.as_local(posl).date()).days < REKLAMACIA_OPAKOVAT_DNI:
                continue
            b["reklamacia_notif"] = dt_util.now().isoformat(timespec="seconds")
            d = self._event_data(b)
            d["akcia"] = "pripomienka"
            d["dni"] = dni
            d["zostava"] = REKLAMACIA_LEHOTA_DNI - dni
            self.hass.bus.async_fire(EVENT_REKLAMACIA, d)
            zmena = True
        if zmena:
            self.uloz()

    # ---------- stav ----------
    def _event_data(self, b, predosly=None):
        return {
            "cislo": b["cislo"],
            "nazov": b.get("nazov") or b["cislo"],
            "dopravca": DOPRAVCOVIA.get(b["dopravca"], b["dopravca"]),
            "stav": b["stav"],
            "stav_nazov": STAVY.get(b["stav"], b["stav"]),
            "stav_text": b.get("stav_text", ""),
            "miesto": self.miesto(b),
            "ulozene_do": b.get("ulozene_do") or "",
            "predosly": predosly,
            "smer": b.get("smer", "prijimam"),
            "majitel": b.get("majitel", "spolocny"),
            "majitel_meno": self.meno(b.get("majitel", SPOLOCNY)),
            "vyzdvihne": b.get("vyzdvihne", ""),
            "vyzdvihne_meno": self.meno(b.get("vyzdvihne", "")),
            "pin": b.get("pin", ""),
            "vratka": bool(b.get("vratka")),
            "peniaze": bool(b.get("peniaze")),
            "zrusene": bool(b.get("zrusene")),
            "suma": b.get("suma", ""),
            "reklamacia": bool(b.get("reklamacia")),
            "rma": b.get("rma", ""),
            "prevzate_kedy": b.get("prevzate_kedy", ""),
            "od": b.get("od", ""),
            "link": "" if b.get("vratka") else (b.get("odkaz") or dop.link(b["dopravca"], b["cislo"]) or ""),
            "heslo": b.get("heslo", ""),
            "mapa": ("https://www.google.com/maps/search/?api=1&query={},{}".format(*self.suradnice(b))
                     if self.suradnice(b) else ""),
            "kod_obr": self._kod_obr(b),
        }

    @staticmethod
    def _kod_obr(b) -> str:
        """URL obrázka čiarového kódu do notifikácie: PIN (kde sa kód skenuje) alebo podacie číslo zásielky na Pošte."""
        from .sensor import pin_typ
        pin = re.sub(r"\s", "", b.get("pin") or "")
        if pin and pin_typ(b) == "ciarovy" and re.fullmatch(r"[A-Za-z0-9\-]{3,40}", pin):
            return f"/api/baliky_sk/kod/{pin}.png"
        if (b.get("smer") == "odosielam" or b.get("vratka")) and b.get("dopravca") == "posta":
            return f"/api/baliky_sk/kod/{b['cislo']}.png"
        return ""

    def rezim_pripomienky(self, b) -> str:
        r = b.get("pripomienky") or "predvolene"
        if r == "predvolene":
            r = self.moznosti[O_PRIPOMIENKY]
        return r

    def pracovny_den(self, den) -> bool:
        if den.weekday() >= 5:
            return False
        try:
            import holidays  # noqa: PLC0415
            return den not in holidays.country_holidays(self.hass.config.country or "SK", years=den.year)
        except Exception:  # noqa: BLE001
            return True

    def dni_do_konca(self, b):
        try:
            return (dt_util.parse_date(str(b.get("ulozene_do", ""))[:10]) - dt_util.now().date()).days
        except Exception:  # noqa: BLE001
            return None

    def pripomenut_dnes(self, b) -> bool:
        if b.get("prevzate"):
            return False
        if not (b.get("vratka") and b["stav"] == "odniest") and (b["stav"] != "na_vydajnom_mieste" or b.get("smer") == "odosielam"):
            return False
        r, dnes, zost = self.rezim_pripomienky(b), dt_util.now().date(), self.dni_do_konca(b)
        if r == "vypnute":
            return False
        if r == "denne":
            return True
        if r == "pred_lehotou" and zost is not None:
            return 0 <= zost <= 3
        return self.pracovny_den(dnes)  # pracovne, alebo pred_lehotou bez známej lehoty

    def _nastav_stav(self, b, stav, text, tichy=False):
        if b.get("zrusene"):
            return
        pred = b.get("stav")
        b["stav"] = stav
        b["stav_text"] = text
        if pred != stav:
            b["zmena"] = dt_util.now().isoformat(timespec="seconds")
            if pred is not None and not tichy:
                self.hass.bus.async_fire(EVENT_ZMENA, self._event_data(b, pred))

    def _stav_z_oznamenia(self, b, zs) -> bool:
        """Stav z textu oznámenia – len pre dopravcov, ktorých nevieme sledovať (DPD, Alza, DHL bez kľúča…), a nikdy dozadu."""
        if not zs or b.get("prevzate") or b.get("vratka"):
            return False
        dpd_partner = b["dopravca"] == "chronopost" and bool(b.get("partner"))  # na Slovensku doručuje DPD – stav aj z appky myDPD
        if b["dopravca"] in self.sledovane and not dpd_partner and not (b["dopravca"] == "dhl" and not dop.DHL_KLUC) \
                and not (b["dopravca"] in SETRNE and b.get("chyba")):  # keď web GLS/SPS neodpovedá, platí e-mail a SMS
            return False  # stav dodá sledovanie dopravcu
        st, txt = zs
        poradie = ["neznamy", "pripravuje_sa", "na_ceste", "dorucuje_sa", "na_vydajnom_mieste", "dorucene"]
        if st in poradie and b.get("stav") in poradie and poradie.index(st) < poradie.index(b["stav"]):
            return False
        if b.get("stav") == st and b.get("stav_text") == txt:
            return False
        if dpd_partner:
            kedy = getattr(self, "_oznam_cas", None) or dt_util.now()
            b["dpd"] = {"stav": st, "text": txt, "cas": kedy.strftime("%Y-%m-%dT%H:%M:%S")}
            b["udalosti"] = [*(b.get("udalosti") or []), {"datum": b["dpd"]["cas"], "text": txt, "miesto": "DPD"}]
        self._nastav_stav(b, st, txt)
        return True

    @staticmethod
    def miesto(b) -> str:
        return b.get("miesto_rucne") or b.get("miesto") or ""

    async def aktualizuj_jeden(self, cislo, b=None, tichy=False):
        b = b or self.baliky.get(cislo)
        if not b or (b.get("vratka") and b["dopravca"] not in self.sledovane):
            return  # vratka u dopravcu, ktorého vieme sledovať (Pošta…), sa sleduje od podania
        # Lidl objednávka: stav z Lidl sledovania – len ak dopravcu nevieme sledovať priamo (DPD…); Pošta/Packeta ostávajú na svojom
        cez_lidl = "lidl" in self.sledovane and bool(b.get("lidl_obj")) and (b["dopravca"] not in self.sledovane or (b["dopravca"] == "dhl" and not dop.DHL_KLUC))
        if not cez_lidl:
            if b["dopravca"] not in self.sledovane:
                return
            if b["dopravca"] == "dhl" and not dop.DHL_KLUC:
                return  # bez API kľúča len odkaz
        # prevzaté už nesleduj – okrem odoslaných, kým ich dopravca nedoručí (kvôli času doručenia)
        if b.get("prevzate") and not (b.get("smer") == "odosielam" and b.get("stav") != "dorucene"):
            return
        if not cez_lidl:
            self._stiahnute[cislo] = dt_util.utcnow()
        session = async_get_clientsession(self.hass)
        try:
            res = await (dop.lidl(session, b["lidl_obj"], cislo) if cez_lidl else dop.FETCH[b["dopravca"]](session, cislo))
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Balík %s (%s): chyba sťahovania: %s", cislo, b["dopravca"], err)
            b["chyba"] = str(err)[:200]
            return
        b.pop("chyba", None)
        kluce = res.pop("_kluce", None)
        if kluce and not b.get("_kluce"):
            _LOGGER.info("Balík %s (%s) – kľúče odpovede: %s", cislo, b["dopravca"], kluce)
            b["_kluce"] = kluce
        stav = res.get("stav", "neznamy")
        if cez_lidl and stav == b.get("stav") and str(b.get("stav_text", "")).startswith("Doručenie "):
            res["stav_text"] = b["stav_text"]  # časové okno z e-mailu/SMS dopravcu je presnejšie než „Kuriér zásielku vezie“
        if stav == "chyba" and b.get("udalosti"):
            return  # dočasný výpadok – nechaj posledný známy stav
        if (d := b.get("dpd")) and res.get("udalosti") and b["dopravca"] == "chronopost":
            # novší stav z appky DPD neprepíš starším z Chronopostu
            rad = ["neznamy", "pripravuje_sa", "na_ceste", "dorucuje_sa", "na_vydajnom_mieste", "dorucene"]
            skor = stav in rad and d["stav"] in rad and rad.index(stav) <= rad.index(d["stav"])
            if skor and (d.get("prednost") or res["udalosti"][-1]["datum"] <= d["cas"]):
                res["udalosti"] = sorted([*res["udalosti"], {"datum": d["cas"], "text": d["text"], "miesto": "DPD"}], key=lambda x: x["datum"])
                stav, res["stav_text"] = d["stav"], d["text"]
        if b.get("vratka") and (stav in ("chyba", "neznamy") or not res.get("udalosti")):
            return  # vratka ešte nepodaná – ostáva „odniesť“
        if b.get("vratka") and not b.get("prevzate") and not b.get("auto_odovzdane"):
            # dopravca hlási podanie → vratka je odnesená (od toho sa ráta aj čakanie na peniaze)
            b["prevzate"] = True
            b["auto_odovzdane"] = True  # len raz – keď to používateľ zruší, nechaj tak
            b["vyzdvihne"] = ""
            b["prevzate_kedy"] = dt_util.now().isoformat(timespec="seconds")
            tichy = True  # podanie nehlás – vieš o ňom
        if res.get("udalosti"):
            b["udalosti"] = res["udalosti"]
            if not b.get("od") and res.get("od"):
                b["od"] = res["od"]
        if res.get("miesto") or (b["dopravca"] == "chronopost" and stav in ("na_ceste", "dorucuje_sa")):
            b["miesto"] = res.get("miesto") or ""
            if res.get("gps"):
                self.geo[res["miesto"]] = [float(res["gps"][0]), float(res["gps"][1])]
        if res.get("partner"):
            b["partner"] = res["partner"]
        if res.get("ulozene_do"):
            b["ulozene_do"] = str(res["ulozene_do"])
        if res.get("ocakavane") and b.get("stav") != "dorucene":
            b["ocakavane"] = str(res["ocakavane"])
        self._nastav_stav(b, stav, res.get("stav_text") or STAVY.get(stav, stav), tichy)
        if stav == "dorucene" and not b.get("dorucene_kedy"):
            b["dorucene_kedy"] = kedy_dorucene(b)
        b["aktualizovane"] = dt_util.now().isoformat(timespec="seconds")
        await self._geokoduj(b)

    def _este_nie(self, cislo, b) -> bool:
        """GLS a SPS čítaj najviac raz za hodinu (ostatných pri každom kole)."""
        t = self._stiahnute.get(cislo)
        return bool(b and b["dopravca"] in SETRNE and t and dt_util.utcnow() - t < timedelta(minutes=SETRNE_MINUT))

    async def aktualizuj(self, *_):
        async with self._lock:
            # archivácia starých
            limit = dt_util.now() - timedelta(hours=float(self.moznosti[O_ARCHIV]))
            for c, b in list(self.baliky.items()):
                kedy = b.get("prevzate_kedy") or (b.get("zmena") if b["stav"] == "dorucene" else None)
                if (b.get("prevzate") or b["stav"] == "dorucene") and kedy and not self.caka_peniaze(b) and not self.caka_reklamacia(b):
                    t = dt_util.parse_datetime(kedy)
                    if t and t < limit:
                        self.archivovat(c)
            for c in list(self.baliky):
                if self._este_nie(c, self.baliky.get(c)):
                    continue
                await self.aktualizuj_jeden(c)
                await asyncio.sleep(1)
            # odoslané v histórii, ktoré ešte neboli doručené – dosleduj čas doručenia (max 30 dní)
            hranica = dt_util.now() - timedelta(days=30)
            for c, b in list(self.archiv.items()):
                t = dt_util.parse_datetime(b.get("archivovane") or "")
                if b.get("smer") == "odosielam" and b.get("stav") not in ("dorucene", "vratene") and t and t > hranica and not self._este_nie(c, b):
                    await self.aktualizuj_jeden(c, b, tichy=True)
                    await asyncio.sleep(1)
            self.uloz()

    # ---------- mapa ----------
    async def _geokoduj(self, b):
        m = self.miesto(b)
        if not m or not self.moznosti[O_MAPA]:
            return
        if m in self.geo:
            return
        q = m
        if b["dopravca"] == "posta" and not b.get("miesto_rucne") and "pošt" not in m.lower():
            q = f"pošta {m}"
        async with self._geo_lock:
            try:
                session = async_get_clientsession(self.hass)
                async with session.get(
                    NOMINATIM,
                    params={"q": q, "format": "json", "limit": 1, "countrycodes": "sk,cz", "accept-language": "sk"},
                    headers={"User-Agent": dop.UA},
                    timeout=dop.TIMEOUT,
                ) as r:
                    data = await r.json(content_type=None) if r.status == 200 else []
                # náhradné dopyty: bez názvu prevádzky, číslo domu „63/3914“ -> „63“ (Nominatim súpisné/orientačné nepozná)
                zaloha = []
                if "," in q:
                    zaloha.append(q.split(",", 1)[1].strip())
                bez_lomky = re.sub(r"\b(\d+)/\d+\b", r"\1", zaloha[0] if zaloha else q)
                if bez_lomky not in zaloha and bez_lomky != q:
                    zaloha.append(bez_lomky)
                for zq in zaloha:
                    if data:
                        break
                    await asyncio.sleep(1.1)
                    async with session.get(
                        NOMINATIM,
                        params={"q": zq, "format": "json", "limit": 1, "countrycodes": "sk,cz"},
                        headers={"User-Agent": dop.UA},
                        timeout=dop.TIMEOUT,
                    ) as r:
                        data = await r.json(content_type=None) if r.status == 200 else []
                self.geo[m] = [float(data[0]["lat"]), float(data[0]["lon"])] if data else None
                _LOGGER.info("Geokódovanie '%s' -> %s", q, self.geo[m])
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Geokódovanie '%s' zlyhalo: %s", q, err)
            await asyncio.sleep(1.1)

    def suradnice(self, b):
        return self.geo.get(self.miesto(b)) if self.miesto(b) else None

    # ---------- SMS / zdieľaný text ----------
    def _osoba_zariadenia(self, device_id):
        if not device_id:
            return "", ""
        from homeassistant.helpers import device_registry as dr
        reg = dr.async_get(self.hass)
        # mobile_app.share posiela device_id appky (identifikátor mobile_app), nie ID z registra zariadení
        dev = reg.async_get(device_id) or reg.async_get_device(identifiers={("mobile_app", device_id)})
        if not dev:
            return "", ""
        meno = dev.name_by_user or dev.name or ""
        for k, x in self.osoby.items():
            if dev.id in (x.get("telefony") or []):
                return k, meno
        return "", meno

    def _uzavrety(self, cislo) -> bool:
        c = dop.norm_cislo(cislo)
        return bool(self.baliky[c].get("zrusene")) if c in self.baliky else c in self.archiv

    def _alza_zrusena(self, z) -> list[str]:
        """E-mail Alzy o zrušení / vrátení platby → storno a sledovanie peňazí. Neznámu alebo už vyzdvihnutú objednávku nemení."""
        c = z["cislo"]
        b = self.baliky.get(c)
        if not b and (a := self.archiv.get(c)) and a.get("zrusene") and z["druh"] == "peniaze" and not a.get("peniaze_vratene"):
            b = self.baliky[c] = self.archiv.pop(c)  # storno bolo v histórii ako nezaplatené, ale peniaze sa vracajú
            b.pop("archivovane", None)
        if not b or z["ciastocne"] or b.get("vratka") or b.get("peniaze_vratene") or (b.get("prevzate") and not b.get("zrusene")):
            return []
        meno = b.get("nazov") or c
        if z["druh"] == "zrusena":
            if b.get("zrusene"):
                return []
            plati = z["zaplatena"] or bool(b.get("zaplatena_vopred"))
            self.stornovat(c, plati, None, z["suma"])
            return [f"❌ Objednávka {meno} je zrušená" + (" · čaká sa na vrátenie peňazí" if plati else "")]
        den, n = dt_util.now().date(), z["dni"] or 3
        while n > 0:
            den += timedelta(days=1)
            n -= den.weekday() < 5
        text = "Alza odoslala peniaze" + (f", prídu do {z['dni']} prac. dní" if z["dni"] else "")
        if b.get("zrusene"):  # lehota beží od odoslania peňazí
            b["peniaze"] = True
            b["prevzate_kedy"] = dt_util.now().isoformat(timespec="seconds")
            b["suma"] = z["suma"] or b.get("suma", "")
            b.pop("peniaze_notif", None)
        else:
            self.stornovat(c, True, None, z["suma"])
        b["peniaze_lehota"] = (den - dt_util.now().date()).days + 1
        b["stav_text"] = text
        self.uloz()
        return [f"💶 {meno} – zrušená, {text}" + (f" ({z['suma']} €)" if z["suma"] else "")]

    async def _najdi_v_texte(self, text):
        """Čísla zásielok v texte + už sledované čísla; objednávku (Alza) zlúči s novým číslom zásielky."""
        partneri = {b["partner"]: c for c, b in self.baliky.items() if b.get("partner")}  # DPD číslo Chronopost zásielky → ten istý balík
        najdene = [(partneri[c], self.baliky[partneri[c]]["dopravca"]) if c in partneri else (c, d) for c, d in dop.cisla_z_textu(text)]
        cisty = dop.norm_cislo(text)
        for c in list(self.baliky):  # už sledované čísla spomenuté v texte
            if len(c) >= 8 and c in cisty and c not in dict(najdene):
                najdene.append((c, self.baliky[c]["dopravca"]))
        objednavky = [c for c, d in najdene if d == "alza" and c in self.baliky and not self.baliky[c].get("zrusene")]
        nove = [(c, d) for c, d in najdene if c not in self.baliky and d != "alza"]
        if len(objednavky) == 1 and len(nove) == 1:
            obj, (trk, dopravca) = objednavky[0], nove[0]
            _LOGGER.info("Balíky – objednávka %s má číslo zásielky %s (%s)", obj, trk, dopravca)
            await self.upravit(obj, nove_cislo=trk, dopravca=dopravca)
            b = self.baliky[trk]
            if not b.get("nazov") or b["nazov"] == obj:
                b["nazov"] = f"Alza {obj}"
            najdene = [(trk, dopravca)]
            await self.aktualizuj_jeden(trk)
        return najdene

    TEXTY_MAX = 30

    def _zapis_text(self, text, zdroj, vysledok, poznamka=""):
        """Posledné správy o balíkoch (SMS, appky, vložený text) – aby sa dalo ukázať, čo sa rozpoznalo zle. Iné správy sa neukladajú."""
        if not self.moznosti[O_DENNIK] or not (vysledok or poznamka or zdroj == "vložené" or dop.o_baliku(text)):
            return
        text = text.strip()[:1500]
        self.texty = [{"id": secrets.token_hex(4), "cas": dt_util.now().isoformat(timespec="seconds"), "zdroj": zdroj, "text": text,
                       "vysledok": [str(x)[:300] for x in (vysledok or [])], "poznamka": poznamka},
                      *(x for x in self.texty if x["text"] != text)][:self.TEXTY_MAX]
        self.store_emaily.async_delay_save(self._emaily_data, 2)

    async def nauc_text(self, text, znak="", veta="", ignorovat=False, stav="", dopravca="", **hodnoty) -> dict:
        """Učenie zo SMS / textu. znak = slovo, podľa ktorého sa takáto správa spozná (predvolene dopravca)."""
        text = str(text or "")
        znak = znak.strip() or next((z for z in ("alza", "packeta", "zasielkovna", "dpd", "gls", "sps", "dhl", "slovenska posta", "posta")
                                     if ucenie.od_znaku(z, text)), "")
        od = ucenie.od_znaku(znak, text)
        if not od:
            return {"ok": False, "chyba": "Doplň slovo, podľa ktorého takú správu spoznám, napríklad názov obchodu. Musí byť v texte."}
        naucene, nenajdene = [], []
        if ignorovat or stav:
            if v := ucenie.vzor_vety(veta, text):
                ucenie.pridaj(self.pravidla, {"id": secrets.token_hex(4), "od": od, "pole": "ignoruj" if ignorovat else "stav",
                                              "predmet": v, **({} if ignorovat else {"stav": stav})})
                naucene.append("ignoruj" if ignorovat else "stav")
            else:
                return {"ok": False, "chyba": "Skopíruj z textu aj vetu, podľa ktorej to spoznám (aspoň dve slová)."}
        if not ignorovat:
            for pole in ucenie.POLIA:
                if not (h := str(hodnoty.get(pole) or "").strip()):
                    continue
                if p := ucenie.nauc(od, pole, h, text, dopravca if dopravca in DOPRAVCOVIA else ""):
                    ucenie.pridaj(self.pravidla, p)
                    naucene.append(pole)
                else:
                    nenajdene.append(pole)
        if not naucene:
            return {"ok": False, "chyba": "Z týchto údajov sa nedalo nič naučiť. Skopíruj ich presne tak, ako sú v texte.", "nenajdene": nenajdene}
        self.store_emaily.async_delay_save(self._emaily_data, 2)
        v = await self.spracuj_text(text, "vložené", potvrdit=False)
        return {"ok": True, "od": od, "naucene": naucene, "nenajdene": nenajdene, "vysledok": v or []}

    async def spracuj_text(self, text, zdroj, device_id=None, potvrdit=True, nazov="", od="", naucene=None):
        """E-mail má pravidlá už použité; pri SMS, appkách a vloženom texte sa použijú tu."""
        if zdroj == "e-mail":
            return await self._spracuj_text(text, zdroj, device_id, potvrdit, nazov, od, naucene)
        text = str(text or "")
        nau = ucenie.pouzi_text([*self.pravidla, *self.spolocne], text)
        if nau.get("ignoruj"):
            self._zapis_text(text, zdroj, [], "ignorované podľa naučeného pravidla")
            return ["Správa sa ignoruje podľa naučeného pravidla."] if zdroj == "vložené" else None
        v = await self._spracuj_text(text, zdroj, device_id, potvrdit, nau.get("nazov") or nazov, od, nau)
        self._zapis_text(text, zdroj, v)
        return v

    async def _spracuj_text(self, text, zdroj, device_id=None, potvrdit=True, nazov="", od="", naucene=None):
        """Vytiahne z textu (SMS/e-mail) čísla zásielok a PIN. Vráti zhrnutie a pošle udalosť baliky_sk_text."""
        text = str(text or "")
        osoba, zariadenie = self._osoba_zariadenia(device_id)
        if zr := dop.alza_zrusenie(text):  # skôr než sa z textu spraví „odoslaná“ objednávka
            sprava = self._alza_zrusena(zr)
            _LOGGER.info("Balíky – Alza %s %s: %s", zr["druh"], zr["cislo"], sprava or "bez zmeny")
            if sprava and potvrdit:
                self.hass.bus.async_fire(EVENT_TEXT, {"zdroj": zdroj, "device_id": device_id or "", "osoba": osoba, "zariadenie": zariadenie,
                                                "sprava": "\n".join(sprava), "cisla": [zr["cislo"]]})
            return sprava or (["Zrušená objednávka alebo vrátená platba – nesledujem ju."] if zdroj in ("zdieľané", "vložené") else None)
        nau = naucene or {}
        najdene = await self._najdi_v_texte(text)
        alza = dop.alza_objednavka(text)
        if nau.get("cislo"):  # číslo podľa naučeného pravidla má prednosť pred všetkým, čo sa v texte našlo
            c = dop.norm_cislo(nau["cislo"])
            najdene, alza = [(c, nau.get("dopravca") or (self.baliky[c]["dopravca"] if c in self.baliky else dop.detekuj(c)))], None
        # zrušené a balíky z histórie neoživuj neskorším e-mailom („objednávka stornovaná“, „peniaze odoslané“…)
        hotove = [c for c in [x[0] for x in najdene] + ([alza["cislo"]] if alza else []) if self._uzavrety(c)]
        if hotove:
            najdene = [x for x in najdene if x[0] not in hotove]
            alza = None if alza and alza["cislo"] in hotove else alza
            if not najdene and not alza:
                return ["Balík je zrušený alebo v histórii – nič nemením."] if zdroj in ("zdieľané", "vložené") else None
        alza_pin = ""
        if alza and alza["nazov"] and (not nazov or re.search(r"objedn", nazov, re.I)):
            nazov = alza["nazov"]
        if alza and not [c for c, d in najdene if d != "alza"]:
            # Alza bez čísla zásielky (AlzaExpres / ešte neodoslané) – sleduj samotnú objednávku
            c = alza["cislo"]
            nova = c not in self.baliky
            if nova:
                await self.pridat(c, nazov=alza["nazov"] or f"Alza {c}", dopravca="alza", od="Alza.sk", zdroj=zdroj,
                                  ocakavane=alza["ocakavane"] or None, majitel=osoba or SPOLOCNY)
            b = self.baliky[c]
            if re.search(r"platbu\s+sme\s+.{0,20}prijali", dop._bez_diakritiky(text)):
                b["zaplatena_vopred"] = True
            if alza["ocakavane"]:
                b["ocakavane"] = alza["ocakavane"]
            if alza.get("miesto"):
                b["miesto"] = alza["miesto"]
                if alza.get("gps"):
                    self.geo[alza["miesto"]] = list(alza["gps"])
            if alza.get("ulozene_do"):
                b["ulozene_do"] = alza["ulozene_do"]
            alza_pin = dop.pin_z_textu(text, []) if alza["stav"] == "na_vydajnom_mieste" else ""
            if alza_pin:  # PIN ešte pred udalosťou zmeny stavu – nech je v notifikácii
                b["pin"] = alza_pin
            if not nova or alza["stav"] != "pripravuje_sa":
                self._nastav_stav(b, alza["stav"], alza["stav_text"])
            self.uloz()
            najdene = [x for x in najdene if x[0] != c]
            vysledok_alza = [("🛒 Nová Alza objednávka " if nova else "🛒 Alza objednávka ") + f"{b.get('nazov') or c} · {alza['stav_text']}"
                             + (f" · 📍 {alza['miesto']}" if alza.get("miesto") else "")
                             + (f" · ⏳ do {alza['ulozene_do']}" if alza.get("ulozene_do") else "")
                             + (f" · 📅 {alza['ocakavane']}" if alza["ocakavane"] and not alza.get("ulozene_do") else "")]
            if alza_pin:
                vysledok_alza.append(f"🔑 PIN {alza_pin} uložený k balíku {b.get('nazov') or c}")
        else:
            vysledok_alza = []
        pred = None if (vysledok_alza or najdene) else dop.predajna_objednavka(text, od)
        if pred:
            # osobný odber v predajni – sleduj objednávku (bez dopravcu)
            c = dop.norm_cislo(pred["cislo"])
            nova = c not in self.baliky
            if nova and pred["stav"] == "dorucene":
                pred = None  # vyzdvihnutie objednávky, ktorú nesledujeme
            else:
                if nova:
                    meno = pred["nazov"] or nazov or f"Objednávka {c}"
                    if pred["platba"]:
                        meno = f"{meno} ({pred['platba']})"
                    await self.pridat(c, nazov=meno, dopravca="ine", od=pred["obchod"] or od, zdroj=zdroj, majitel=osoba or SPOLOCNY)
                b = self.baliky[c]
                if pred["miesto"]:
                    b["miesto"] = pred["miesto"]
                if pred["ulozene_do"]:
                    b["ulozene_do"] = pred["ulozene_do"]
                self._nastav_stav(b, pred["stav"], pred["stav_text"])
                if pred["stav"] == "dorucene":
                    self.prevzate(c)
                self.uloz()
                vysledok_alza = [("🏬 Nová objednávka na predajni " if nova else "🏬 Objednávka ") + f"{b.get('nazov') or c} · {pred['stav_text']}"
                                 + (f" · 📍 {pred['miesto']}" if pred["miesto"] else "")
                                 + (f" · ⏳ do {pred['ulozene_do']}" if pred["ulozene_do"] else "")]
        pin = dop.pin_z_textu(text, [c for c, _ in najdene]) if not pred else ""
        pin = nau.get("pin") or pin
        deleg = dop.packeta_delegovanie(text)
        if deleg and len(najdene) == 1 and dop.norm_cislo(najdene[0][0]) == dop.norm_cislo(deleg["cislo"]):
            pin = deleg["kod"] or pin  # kód na klávesnicu Z-BOXu (pri výdajnom mieste nie je – stačí heslo)
        else:
            deleg = None
        datum, datum_typ = dop.datum_z_textu_typ(text)
        expir = datum if datum_typ == "lehota" else ""
        if not expir and (lp := re.search(r"(?:vyzdvihn|pick\s*up|collect)[^.\n]{0,60}?(?:v\s+lehote|do|within)\s+(\d{1,2})\s+(pracovn\w*|kalendarn\w*|working|business)?\s*(?:dn|dni|days)", dop._bez_diakritiky(text))):
            # „vyzdvihnite v lehote 5 pracovných dní“ – od dnes
            d, n, prac = dt_util.now().date(), int(lp.group(1)), bool(lp.group(2)) and not lp.group(2).startswith("kalend")
            while n > 0:
                d += timedelta(days=1)
                if not prac or d.weekday() < 5:
                    n -= 1
            expir = d.isoformat()
        ocak = datum if datum_typ == "dorucenie" else ""
        adresa = dop.adresa_z_textu(text)
        zs = (nau["stav"], STAVY[nau["stav"]]) if nau.get("stav") in STAVY else dop.stav_z_textu(text)
        napoveda = dop.napoveda_dopravcu(text)
        vysledok, cisla = list(vysledok_alza), ([alza["cislo"]] if alza else [dop.norm_cislo(pred["cislo"])]) if vysledok_alza else []
        if not od and len(najdene) == 1:  # SMS / zdieľaný text: „Odosielateľ: …“ (aj GLS tabuľka)
            od = dop.odosielatel_z_textu(text)
            if od and not nazov:
                nazov = od
        for cislo, dopravca in najdene[:5]:
            nove = cislo not in self.baliky
            if nove:
                await self.pridat(cislo, nazov=nazov, od=od, dopravca=dopravca, zdroj=zdroj, majitel=osoba or SPOLOCNY,
                                  pin=pin if len(najdene) == 1 else "")
            elif pin and len(najdene) == 1:
                await self.upravit(cislo, pin=pin)
            b = self.baliky[cislo]
            if not nove and nazov and len(najdene) == 1 and b.get("nazov", "") in ("", b.get("od", "")):
                b["nazov"] = nazov  # doteraz len meno odosielateľa (balík z integrácie DPD) → produkt z e-mailu
            if deleg:
                b["heslo"], b["odkaz"] = deleg["heslo"], deleg["odkaz"]
                self.uloz()
            if expir and len(najdene) == 1:
                b["ulozene_do"] = expir
            if ocak and len(najdene) == 1 and b.get("stav") != "dorucene":
                b["ocakavane"] = ocak
            zmena_stavu = len(najdene) == 1 and self._stav_z_oznamenia(b, zs)
            mv = (nau.get("miesto") or dop.miesto_vydaja(text)) if len(najdene) == 1 else ""
            if mv and not b.get("miesto_rucne"):
                b["miesto"] = mv
            if adresa and len(najdene) == 1:
                zmena_adresy = bool(b.get("adresa")) and dop._adr_kluc(b["adresa"]) != dop._adr_kluc(adresa)
                b["adresa"] = adresa
                if zmena_adresy:  # presmerovanie – nová adresa platí aj pre „kam“
                    b["kam"] = self.kam_z_adresy(adresa)
                elif not b.get("kam"):
                    b["kam"] = self.kam_z_adresy(adresa)
            if nove and osoba:
                b["majitel"] = osoba
            lm = next((x for x in dop.R_LIDL_TRACK.finditer(text) if dop.norm_cislo(x.group(2)) == cislo), None)
            if lm and b.get("lidl_obj") != lm.group(1):
                b["lidl_obj"] = lm.group(1)
                async def _obnov(c=cislo):
                    await self.aktualizuj_jeden(c)
                    self.uloz()
                self.hass.async_create_task(_obnov())
            cisla.append(cislo)
            vysledok.append(("📦 Nový balík " if nove else "📦 Balík ") + (b.get("nazov") or cislo)
                            + (f" ({dop.norm_cislo(cislo)})" if b.get("nazov") else "")
                            + (f" · 🔑 PIN {pin}" if pin and len(najdene) == 1 else "")
                            + (f" · ⏳ do {expir}" if expir and len(najdene) == 1 else "")
                            + (f" · 📅 {ocak}" if ocak and len(najdene) == 1 else "")
                            + (f" · {b['stav_text']}" if zmena_stavu else ""))
        def _doplnit(b):
            """Miesto a stav podľa naučeného pravidla k balíku, ktorý sa našiel bez čísla zásielky."""
            if nau.get("miesto") and not b.get("miesto_rucne"):
                b["miesto"] = nau["miesto"]
            return f" · {b['stav_text']}" if nau.get("stav") and self._stav_z_oznamenia(b, zs) else ""

        if nau.get("znak") and not najdene and not vysledok_alza:
            # správa bez čísla: balík, ktorý má spoznávacie slovo v obchode, názve alebo dopravcovi
            kand = [b for b in self.baliky.values() if not b.get("prevzate") and not b.get("vratka") and b.get("smer", "prijimam") == "prijimam"
                    and b["stav"] != "dorucene" and nau["znak"] in dop._bez_diakritiky(" ".join((b.get("od", ""), b.get("nazov", ""), DOPRAVCOVIA.get(b["dopravca"], ""))))]
            if len(kand) == 1:
                b = kand[0]
                if pin:
                    await self.upravit(b["cislo"], pin=pin)
                if expir:
                    b["ulozene_do"] = expir
                txt_stav = _doplnit(b)
                cisla.append(b["cislo"])
                vysledok.append(f"📦 {b.get('nazov') or b['cislo']}" + (f" · 🔑 PIN {pin}" if pin else "") + (f" · 📍 {nau['miesto']}" if nau.get("miesto") else "") + txt_stav)
                pin, zs = "", None
        if zs and not najdene and not vysledok_alza and napoveda:
            # oznámenie bez čísla (napr. appka myDPD) – priraď k jedinému aktívnemu balíku toho dopravcu
            kand = [b for b in self.baliky.values() if (b["dopravca"] == napoveda or (napoveda == "dpd" and b["dopravca"] == "chronopost" and b.get("partner")))
                    and not b.get("prevzate")
                    and not b.get("vratka") and b.get("smer", "prijimam") == "prijimam" and b["stav"] != "dorucene"]
            if len(kand) == 1 and self._stav_z_oznamenia(kand[0], zs):
                if ocak:
                    kand[0]["ocakavane"] = ocak
                cisla.append(kand[0]["cislo"])
                vysledok.append(f"📦 {kand[0].get('nazov') or kand[0]['cislo']} · {kand[0]['stav_text']}")
            elif len(kand) > 1:
                vysledok.append(f"❓ Stav „{zs[1]}“ – neviem ku ktorému z {len(kand)} balíkov ({napoveda}).")
        if pin and pin == alza_pin:
            pin = ""  # už uložený k Alza objednávke
        if pin and not najdene and not nau.get("pin") and not dop.o_baliku(text):
            pin = ""  # správa nie je o balíku
        if pin and not najdene:
            kandidati = [
                b for b in self.baliky.values()
                if not b.get("prevzate") and b.get("smer", "prijimam") == "prijimam"
                and b["stav"] in ("na_vydajnom_mieste", "dorucuje_sa", "na_ceste", "neznamy")
                and (not napoveda or b["dopravca"] == napoveda)
            ]
            bez_pinu = [b for b in kandidati if not b.get("pin")]
            vyber = bez_pinu if bez_pinu else kandidati
            caka = [b for b in vyber if b["stav"] == "na_vydajnom_mieste"]
            if len(caka) == 1:
                vyber = caka
            if len(vyber) == 1:
                await self.upravit(vyber[0]["cislo"], pin=pin)
                if expir:
                    vyber[0]["ulozene_do"] = expir
                elif ocak:
                    vyber[0]["ocakavane"] = ocak
                txt_stav = _doplnit(vyber[0])
                cisla.append(vyber[0]["cislo"])
                vysledok.append(f"🔑 PIN {pin} uložený k balíku {vyber[0].get('nazov') or vyber[0]['cislo']}{txt_stav}")
            else:
                vysledok.append(f"🔑 Našiel som PIN {pin}, ale neviem ku ktorému balíku ({len(vyber)} možností) – doplň ho v dashboarde.")
        if cisla:
            self.uloz()
        if not vysledok and zdroj not in ("zdieľané", "vložené"):
            return None
        if not vysledok and zdroj == "zdieľané":
            # nie je to balík → zdieľaný text pre iné automatizácie (prečítanie na repre…), bez „❓“ notifikácie
            self.hass.bus.async_fire(EVENT_ZDIELANY_TEXT, {
                "text": " ".join(text.split())[:1000], "osoba": osoba, "zariadenie": zariadenie, "device_id": device_id or "",
            })
            return []
        if not vysledok:
            vysledok.append("❓ V texte som nenašiel číslo zásielky ani PIN.")
        _LOGGER.info("Balíky – text (%s, %s): %s", zdroj, zariadenie, vysledok)
        if potvrdit:
            self.hass.bus.async_fire(EVENT_TEXT, {
                "zdroj": zdroj, "device_id": device_id or "", "osoba": osoba, "zariadenie": zariadenie,
                "sprava": "\n".join(vysledok), "cisla": cisla,
            })
        return vysledok

    async def share_udalost(self, event):
        d = event.data
        text = " ".join(str(d.get(k) or "") for k in ("subject", "text", "url", "entered"))
        await self.spracuj_text(text, "zdieľané", d.get("device_id"))  # bez balíka → udalosť zdielany_text

    PORADIE_ALZA = {"pripravuje_sa": 0, "neznamy": 0, "na_ceste": 1, "dorucuje_sa": 2, "na_vydajnom_mieste": 3, "dorucene": 4}

    def _alza_bez_cisla(self, text: str) -> str:
        """Upozornenie appky Alza bez čísla objednávky → číslo jedinej aktívnej Alza objednávky, ktorej stav sa posunie."""
        if dop.alza_zrusenie(text):
            return ""  # bez čísla nevieme, ktorá objednávka – počkaj na e-mail
        res = dop.alza_objednavka(text + " objednávka č. 0000000000")
        if not res or res["stav_text"] == "Objednávka prijatá":
            return ""  # reklama / neznámy text – nič nemeniť
        novy = self.PORADIE_ALZA.get(res["stav"], 0)
        kand = [c for c, b in self.baliky.items() if b.get("dopravca") == "alza" and not b.get("vratka") and not b.get("reklamacia") and b.get("smer", "prijimam") == "prijimam"
                and self.PORADIE_ALZA.get(b.get("stav"), 0) < novy]
        if res["stav"] == "na_vydajnom_mieste":
            # „pripravená na vyzdvihnutie“ len pre objednávku, ktorá ide na výdajné miesto (AlzaBox/predajňa z e-mailu),
            # nie pre doručenie kuriérom / ešte neodoslanú
            kand = [c for c in kand if (self.baliky[c].get("miesto") or self.baliky[c].get("miesto_rucne"))
                    and self.baliky[c].get("stav") in ("na_ceste", "dorucuje_sa")]
        if len(kand) != 1:
            _LOGGER.info("Balíky – Alza upozornenie bez čísla (%s): kandidátov %d, nepriradené", res["stav_text"], len(kand))
            return ""
        return kand[0]

    async def notifikacia_zmena(self, event):
        eid = event.data.get("entity_id", "")
        if not eid.startswith("sensor.") or not eid.endswith("_last_notification"):
            return
        new = event.data.get("new_state")
        if not new:
            return
        a = new.attributes
        pkg = str(a.get("package", "")).lower()
        # aplikácie dopravcov (telefón / tablet) – ich web sa nedá sledovať
        appka = next((n for k, n in (("dpd", "DPD"), ("alza", "Alza")) if k in pkg), "")
        if not appka and "messag" not in pkg and "sms" not in pkg and "mms" not in pkg:
            return
        text = f"{a.get('android.title') or ''} {a.get('android.bigText') or a.get('android.text') or ''}"
        if appka:
            text = f"{appka}: {text}"
        kluc = (eid, text)
        if getattr(self, "_posledna_sms", None) == kluc:
            return
        self._posledna_sms = kluc
        dev = None
        from homeassistant.helpers import entity_registry as er
        ent = er.async_get(self.hass).async_get(eid)
        if ent:
            dev = ent.device_id
        if appka:
            _LOGGER.info("Balíky – upozornenie appky %s (%s): %s", appka, pkg, text[:200])
            if appka == "Alza" and not dop.R_ALZA_OBJ.search(dop._bez_diakritiky(text)):
                c = self._alza_bez_cisla(text)
                if not c:
                    return
                text = f"{text} objednávka č. {c}"
            try:  # čas samotného upozornenia (po reštarte HA sa to isté spracuje znova)
                self._oznam_cas = dt_util.as_local(dt_util.utc_from_timestamp(int(a.get("post_time")) / 1000))
            except (TypeError, ValueError):
                self._oznam_cas = None
            try:
                await self.spracuj_text(text, f"appka {appka}", dev, potvrdit=False)
            finally:
                self._oznam_cas = None
        else:
            await self.spracuj_text(text, "SMS", dev)

    # ---------- e-mail ----------
    EMAILY_MAX = 200

    def _emaily_data(self) -> dict:
        return {"emaily": self.emaily, "pravidla": self.pravidla, "texty": self.texty}

    async def nauc_email(self, entry_id: str, uid: str, ignorovat=False, stav="", dopravca="", **hodnoty) -> dict:
        """Naučí sa z príkladu a e-mail hneď spracuje znova."""
        r = await self._imap_fetch(entry_id, uid)
        if not r:
            return {"ok": False, "chyba": "E-mail sa v schránke nenašiel."}
        text, predmet = str(r.get("text", "")), str(r.get("subject", ""))
        od = ucenie.odosielatel(str(r.get("sender", "")), text)
        if not od:
            return {"ok": False, "chyba": "V e-maile sa nedá zistiť odosielateľ."}
        naucene, nenajdene = [], []
        if ignorovat or stav:
            ucenie.pridaj(self.pravidla, {"id": secrets.token_hex(4), "od": od, "pole": "ignoruj" if ignorovat else "stav",
                                          "predmet": ucenie.vzor_predmetu(predmet), **({} if ignorovat else {"stav": stav})})
            naucene.append("ignoruj" if ignorovat else "stav")
        if not ignorovat:
            for pole in ucenie.POLIA:
                if not (h := str(hodnoty.get(pole) or "").strip()):
                    continue
                if p := ucenie.nauc(od, pole, h, text, dopravca if dopravca in DOPRAVCOVIA else ""):
                    ucenie.pridaj(self.pravidla, p)
                    naucene.append(pole)
                else:
                    nenajdene.append(pole)
        if not naucene:
            return {"ok": False, "chyba": "Z týchto údajov sa nedalo nič naučiť. Skopíruj ich presne tak, ako sú v e-maile.", "nenajdene": nenajdene}
        self.store_emaily.async_delay_save(self._emaily_data, 2)
        v = await self.email_znova(entry_id, uid)
        return {"ok": True, "od": od, "naucene": naucene, "nenajdene": nenajdene, "vysledok": v.get("vysledok") or []}

    def zmaz_pravidlo(self, ident: str) -> None:
        self.pravidla = [p for p in self.pravidla if p["id"] != ident]
        self.store_emaily.async_delay_save(self._emaily_data, 2)

    async def nacitaj_emaily(self):
        d = await self.store_emaily.async_load() or {}
        self.emaily = d.get("emaily", [])
        self.pravidla = d.get("pravidla", [])
        self.texty = d.get("texty", [])
        self.spolocne = await self.hass.async_add_executor_job(ucenie.spolocne)

    def _zapis_email(self, d: dict, vysledok, poznamka: str = "") -> None:
        if not self.moznosti[O_DENNIK]:
            return
        kluc = (str(d.get("entry_id", "")), str(d.get("uid", "")))
        zaznam = {
            "entry_id": kluc[0], "uid": kluc[1],
            "datum": str(d.get("date") or ""), "prijate": dt_util.now().isoformat(timespec="seconds"),
            "od": str(d.get("sender", ""))[:120], "predmet": str(d.get("subject", ""))[:200],
            "ucet": str(d.get("username", ""))[:80],
            "vysledok": [str(x)[:300] for x in (vysledok or [])], "poznamka": poznamka,
            "ukazka": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(d.get("text", ""))))[:400].strip(),
        }
        if kluc[1]:
            self.emaily = [e for e in self.emaily if (e.get("entry_id"), e.get("uid")) != kluc]
        self.emaily.insert(0, zaznam)
        self.emaily.sort(key=lambda e: e.get("datum") or e.get("prijate") or "", reverse=True)
        del self.emaily[self.EMAILY_MAX:]
        self.store_emaily.async_delay_save(self._emaily_data, 2)

    def imap_entry(self) -> str:
        """Schránka zvolená v nastaveniach (config entry integrácie IMAP); prázdne = e-maily sa nespracúvajú."""
        return self.moznosti[O_IMAP] or ""

    async def _imap_fetch(self, entry_id: str, uid: str) -> dict | None:
        try:
            r = await self.hass.services.async_call("imap", "fetch", {"entry": entry_id, "uid": str(uid)},
                                                    blocking=True, return_response=True)
        except Exception:  # noqa: BLE001
            return None
        return dict(r or {}) or None

    async def email_znova(self, entry_id: str, uid: str):
        r = await self._imap_fetch(entry_id, uid)
        if not r:
            return {"ok": False, "chyba": "E-mail sa v schránke nenašiel"}
        r.update(entry_id=entry_id, uid=str(uid))
        v = await self.spracuj_email(r, znova=True)
        return {"ok": True, "vysledok": v}

    async def imap_udalost(self, event):
        d = event.data
        if not self.imap_entry() or d.get("entry_id") != self.imap_entry():
            return  # iná schránka, než je zvolená v nastaveniach
        await self.spracuj_email(dict(d))

    async def spracuj_email(self, d: dict, znova: bool = False):
        text = f"{d.get('subject', '')}\n{d.get('text', '')}"
        od = re.sub(r"<.*?>", "", str(d.get("sender", ""))).strip().strip('"') or str(d.get("sender", ""))
        predmet = re.sub(r"^\s*(?:fwd?|fw|re|tr|pres)\s*:\s*", "", str(d.get("subject", "")), flags=re.I)[:80]
        m = re.search(r"(?im)^\s*(?:from|od|von)\s*:\s*\"?([^<\n\"]+)", str(d.get("text", "")))
        if m:  # preposlaný e-mail – pôvodný odosielateľ
            od = m.group(1).strip()
        eshop = dop.odosielatel_z_textu(str(d.get("text", "")))
        if eshop:  # oznámenie dopravcu – skutočný odosielateľ je e-shop
            od = eshop
        produkt = dop.produkt_z_textu(str(d.get("subject", "")), str(d.get("text", "")))
        if produkt:
            predmet = produkt
        elif dop.vseobecny_predmet(predmet):
            predmet = eshop or ""
        nau = ucenie.pouzi([*self.pravidla, *self.spolocne], ucenie.odosielatel(str(d.get("sender", "")), str(d.get("text", ""))), str(d.get("subject", "")), str(d.get("text", "")))
        if nau.get("ignoruj"):
            self._zapis_email(d, [], "ignorované podľa naučeného pravidla")
            return []
        predmet = nau.get("nazov") or predmet
        try:
            vysledok = await self.spracuj_text(text, "e-mail", None, potvrdit=False, nazov=predmet, od=od, naucene=nau)
        except Exception as err:  # noqa: BLE001
            self._zapis_email(d, [], f"chyba spracovania: {err}"[:200])
            raise
        if vysledok:
            _LOGGER.info("Balíky – e-mail (%s): %s", d.get("username", ""), vysledok)
        self._zapis_email(d, vysledok, "spracované znova ručne" if znova else "")
        return vysledok or []
