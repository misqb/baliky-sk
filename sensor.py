from __future__ import annotations

import re

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import ciarovy_kod


def pin_typ(b: dict) -> str:
    """Ako ukázať kód pri vyzdvihnutí:
    AlzaBox – kód sa ťuká na displeji (box nič nečíta); DPD – PIN pre kuriéra / zadať v Pickup boxe;
    SPS – kód na klávesnici boxu / ukázať v ParcelShope; Packeta – QR (výdajné miesto), Z-BOX klávesnica/appka;
    GLS balíkomat a Pošta (prepážka, BalíkoBOX) – čiarový kód sa dá naskenovať."""
    d = b.get("dopravca")
    if d == "alza" and b.get("smer", "prijimam") == "prijimam" and not b.get("vratka"):
        return "ziadny"
    if d in ("dpd", "sps") and not b.get("vratka"):
        return "ziadny"
    if d == "packeta":
        return "qr"
    return "ciarovy"


def kurier(b: dict) -> bool:
    """Doručuje kuriér na adresu (nie box / výdajné miesto) – vtedy má zmysel „kam príde kuriér“."""
    import re
    import unicodedata
    if b.get("vratka") or b.get("prevzate") or b.get("smer") == "odosielam" or b.get("stav") in ("na_vydajnom_mieste", "dorucene", "vratene"):
        return False
    m = unicodedata.normalize("NFD", " ".join((b.get("miesto_rucne") or b.get("miesto") or "", b.get("adresa") or "")).lower())
    if re.search(r"box|parcel ?shop|pickup|shop|balikomat|vydaj|odbern|posta|pobock|predajn", "".join(c for c in m if unicodedata.category(c) != "Mn")):
        return False
    return bool(b.get("kam") or b.get("adresa")) or b.get("dopravca") in ("dpd", "dhl")


def pin_rada(b: dict) -> str:
    d, stav = b.get("dopravca"), b.get("stav")
    if not b.get("pin") or b.get("vratka") or b.get("smer") == "odosielam":
        return ""
    if d == "alza":
        return "⌨️ Kód zadaj na displeji AlzaBoxu (alebo otvor box v appke Alza)"
    if d == "dpd":
        if stav == "na_vydajnom_mieste":
            return "⌨️ V DPD boxe zadaj PIN na displeji · na Pickup mieste ukáž PIN (alebo QR z appky myDPD)"
        return ""
    if d == "sps":
        return "⌨️ V SPS boxe zadaj kód na klávesnici · v ParcelShope ho ukáž obsluhe"
    if d == "packeta":
        return "Z-BOX: kód na klávesnici alebo otvor appkou Packeta · výdajné miesto: ukáž QR / povedz heslo"
    if d == "gls":
        if re.search(r"parcel ?shop", (b.get("miesto_rucne") or b.get("miesto") or "") + " " + (b.get("stav_text") or ""), re.I):
            return "🗣️ V ParcelShope povedz PIN (alebo ukáž číslo balíka)"
        return "📷 Čiarový kód naskenuj na balíkomate (alebo zadaj kód na displeji)"
    if d == "posta":
        return "📷 Čiarový kód ukáž na pošte · v BalíkoBOXe zadaj PIN"
    return ""
from .manazer import kedy_dorucene
from . import dopravcovia as dop
from .const import DOMAIN, DOPRAVCOVIA, INE, SIGNAL, SPOLOCNY, SPOLOCNY_MENO, STAVY

PORADIE = ["na_vydajnom_mieste", "odniest", "dorucuje_sa", "na_ceste", "pripravuje_sa", "neznamy", "chyba", "vratene", "dorucene"]
IKONY = {
    "na_vydajnom_mieste": "mdi:package-variant-closed-check",
    "dorucuje_sa": "mdi:truck-fast",
    "na_ceste": "mdi:truck-delivery",
    "pripravuje_sa": "mdi:package-variant",
    "neznamy": "mdi:package-variant",
    "chyba": "mdi:package-variant-remove",
    "vratene": "mdi:package-variant-minus",
    "dorucene": "mdi:package-check",
    "odniest": "mdi:keyboard-return",
    "zrusene": "mdi:cancel",
}


def nastavenia_karty(m) -> dict:
    """Ľudia, miesta a dopravcovia pre kartu – aby sa v nej nič nezadávalo druhýkrát."""
    return {
        "osoby": [{"id": k, "meno": x["meno"], "farba": x.get("farba") or [14, 165, 233], "vyzdvihuje": x.get("vyzdvihuje", True)}
                  for k, x in m.osoby.items()] + [{"id": SPOLOCNY, "meno": SPOLOCNY_MENO, "farba": [100, 116, 139], "vyzdvihuje": False}],
        "miesta": [{"id": k, "nazov": x["nazov"], "ikona": x.get("ikona") or "📍", "farba": x.get("farba") or [34, 197, 94]}
                   for k, x in m.miesta_dor.items()] + [{"id": INE, "nazov": "Iné", "ikona": "📍", "farba": [100, 116, 139]}],
        "dopravcovia": DOPRAVCOVIA,
    }


def zoznam(m):
    out = []
    for b in m.baliky.values():
        s = m.suradnice(b)
        out.append({
            "cislo": b["cislo"],
            "nazov": b.get("nazov") or b["cislo"],
            "od": b.get("od", ""),
            "dopravca": DOPRAVCOVIA.get(b["dopravca"], b["dopravca"]),
            "stav": b["stav"],
            "stav_nazov": STAVY.get(b["stav"], b["stav"]),
            "stav_text": b.get("stav_text", ""),
            "miesto": m.miesto(b),
            "lat": s[0] if s else None,
            "lon": s[1] if s else None,
            "ulozene_do": b.get("ulozene_do", ""),
            "ocakavane": b.get("ocakavane", ""),
            "zmena": b.get("zmena", ""),
            "dorucene_kedy": kedy_dorucene(b),
            "aktualizovane": b.get("aktualizovane", ""),
            "prevzate": b.get("prevzate", False),
            "zdroj": b.get("zdroj", ""),
            "heslo": b.get("heslo", ""),
            "odkaz": b.get("odkaz", ""),
            "link": "" if b.get("vratka") and not b.get("udalosti") else (dop.lidl_link(b["lidl_obj"], b["cislo"]) if b.get("lidl_obj") and b["dopravca"] not in ("posta", "packeta", "gls", "sps") else (dop.link(b["dopravca"], b["cislo"]) or "")),
            "vratka": bool(b.get("vratka")),
            "peniaze": bool(b.get("peniaze")),
            "caka_peniaze": m.caka_peniaze(b),
            "zrusene": bool(b.get("zrusene")),
            "suma": b.get("suma", ""),
            "peniaze_lehota": int(b.get("peniaze_lehota") or 14),
            "reklamacia": bool(b.get("reklamacia")),
            "rma": b.get("rma", ""),
            "caka_reklamacia": m.caka_reklamacia(b),
            "reklamacia_dni": m.reklamacia_dni(b) if m.caka_reklamacia(b) else None,
            "peniaze_dni": m.peniaze_dni(b) if m.caka_peniaze(b) else None,
            "peniaze_vratene": b.get("peniaze_vratene", ""),
            "peniaze_potvrdil": b.get("peniaze_potvrdil", ""),
            "prevzate_kedy": b.get("prevzate_kedy", ""),
            "obrazok": b.get("obrazok", ""),
            "smer": b.get("smer", "prijimam"),
            "majitel": b.get("majitel", "spolocny"),
            "majitel_meno": m.meno(b.get("majitel", SPOLOCNY)),
            "vyzdvihne": b.get("vyzdvihne", ""),
            "vyzdvihne_meno": m.meno(b.get("vyzdvihne", "")),
            "pin": b.get("pin", ""),
            "pin_typ": pin_typ(b),
            "pin_rada": pin_rada(b),
            "pin_kod": ciarovy_kod.data_uri(b.get("pin", "")) if pin_typ(b) == "ciarovy" else "",
            # odosielaný balík / vratka cez Poštu – čiarový kód podacieho čísla na ukázanie pri podaní
            "cislo_kod": ciarovy_kod.data_uri(b["cislo"]) if (b.get("smer") == "odosielam" or b.get("vratka")) and b["dopravca"] == "posta"
                         and not b.get("prevzate") and b["stav"] in ("odniest", "pripravuje_sa", "neznamy", "chyba") else "",
            "ikona": IKONY.get(b["stav"], "mdi:package-variant"),
            "posledne": b.get("udalosti", [])[-3:],
            "pripomienky": b.get("pripomienky") or "predvolene",
            "dopravca_kod": b["dopravca"],
            "miesto_rucne": b.get("miesto_rucne", ""),
            "pripomienky_rezim": m.rezim_pripomienky(b),
            "pripomenut_dnes": m.pripomenut_dnes(b),
            "dni_do_konca": m.dni_do_konca(b),
            "kurier": kurier(b),
            "kam": b.get("kam", ""),
            "kam_nazov": m.kam_nazov(b.get("kam", "")),
            "adresa": b.get("adresa", ""),
        })
    out.sort(key=lambda x: (x["prevzate"], PORADIE.index(x["stav"]) if x["stav"] in PORADIE else 9, x["zmena"] or ""))
    return out


KRATKE_MENA = {"posta": "Pošta", "alza": "Alza"}
WIDGET_PRAZDNY = "Žiadne balíky"


def widget_riadky(m) -> list[str]:
    """Krátky zoznam pre widget v telefóne: „DPD PIN 1234 (Práca)“.
    Najprv čo čaká na vyzdvihnutie, potom čo sa dnes doručuje, nakoniec kuriér na ceste.
    Balík do boxu / na výdajné miesto sa ukáže, až keď tam je (DPD na ceste ešte nepozná spôsob doručenia)."""
    out = []
    for stav in ("na_vydajnom_mieste", "dorucuje_sa", "na_ceste"):
        for b in m.baliky.values():
            if b["stav"] != stav or b.get("prevzate") or b.get("vratka") or b.get("smer", "prijimam") != "prijimam":
                continue
            domov = kurier(b)
            if stav == "na_ceste" and (not domov or b["dopravca"] == "dpd"):
                continue
            kam = b.get("kam", "")
            kde = ""
            if domov or stav == "dorucuje_sa":
                kde = (m.kam_nazov(kam) if kam and kam != INE else "") or b.get("adresa") or ""
            kde = " ".join((kde or m.miesto(b) or ("Výdajné miesto" if stav == "na_vydajnom_mieste" else "Kuriér")).split(",")[0].split())
            d = b["dopravca"]
            meno = (b.get("od") if d == "ine" else "") or KRATKE_MENA.get(d) or DOPRAVCOVIA.get(d, d)
            kod = f" PIN {b['pin']}" if b.get("pin") else f" heslo {b['heslo']}" if b.get("heslo") else ""
            out.append(f"{meno}{kod} ({kde})")
    return out


async def async_setup_entry(hass, entry, async_add_entities):
    m = hass.data[DOMAIN]
    async_add_entities([BalikySensor(m), VyzdvihnutSensor(m), OdoslaneSensor(m), HistoriaSensor(m), WidgetSensor(m)])


class _Base(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = False

    def __init__(self, m):
        self.m = m

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self._upd))

    @callback
    def _upd(self):
        self.async_write_ha_state()


class BalikySensor(_Base):
    _attr_name = "Balíky"
    _attr_unique_id = f"{DOMAIN}_aktivne"
    _attr_icon = "mdi:package-variant-closed"
    _attr_native_unit_of_measurement = "ks"
    _unrecorded_attributes = frozenset({"baliky", "podla_miesta", "podla_stavu", "osoby", "miesta", "dopravcovia"})

    @property
    def native_value(self):
        return sum(1 for b in self.m.baliky.values()
                   if not b.get("prevzate") and b["stav"] != "dorucene" and b.get("smer", "prijimam") == "prijimam")

    @property
    def extra_state_attributes(self):
        z = zoznam(self.m)
        miesta, stavy = {}, {}
        for b in z:
            if b["prevzate"]:
                continue
            miesta.setdefault(b["miesto"] or "Neznáme miesto", []).append(b["cislo"])
            stavy.setdefault(b["stav"], []).append(b["cislo"])
        return {"integracia": DOMAIN, "druh": "aktivne", "baliky": z, "podla_miesta": miesta, "podla_stavu": stavy, **nastavenia_karty(self.m)}


class VyzdvihnutSensor(_Base):
    _attr_name = "Balíky na vyzdvihnutie"
    _attr_unique_id = f"{DOMAIN}_na_vyzdvihnutie"
    _attr_icon = "mdi:package-variant-closed-check"
    _attr_native_unit_of_measurement = "ks"

    @property
    def native_value(self):
        return sum(1 for b in self.m.baliky.values()
                   if not b.get("prevzate") and b["stav"] == "na_vydajnom_mieste" and b.get("smer", "prijimam") == "prijimam")


class WidgetSensor(_Base):
    """Krátky text pre widget na ploche telefónu. Stav = jeden riadok, atribút text = každý balík na svojom riadku."""
    _attr_name = "Balíky widget"
    _attr_unique_id = f"{DOMAIN}_widget"
    _attr_icon = "mdi:package-variant-closed"
    _unrecorded_attributes = frozenset({"text"})

    @property
    def native_value(self):
        s = " · ".join(widget_riadky(self.m)) or WIDGET_PRAZDNY
        return s if len(s) <= 255 else s[:254] + "…"  # stav v HA má najviac 255 znakov

    @property
    def extra_state_attributes(self):
        r = widget_riadky(self.m)
        return {"text": "\n".join(r) or WIDGET_PRAZDNY, "pocet": len(r)}


class OdoslaneSensor(_Base):
    _attr_name = "Balíky odoslané"
    _attr_unique_id = f"{DOMAIN}_odoslane"
    _attr_icon = "mdi:package-variant-closed-plus"
    _attr_native_unit_of_measurement = "ks"

    @property
    def native_value(self):
        return sum(1 for b in self.m.baliky.values()
                   if not b.get("prevzate") and b["stav"] != "dorucene" and b.get("smer") == "odosielam")


class HistoriaSensor(_Base):
    """História – prevzaté/doručené balíky presunuté z aktívneho zoznamu."""
    _attr_name = "Balíky história"
    _attr_unique_id = f"{DOMAIN}_historia"
    _attr_icon = "mdi:history"
    _attr_native_unit_of_measurement = "ks"
    _unrecorded_attributes = frozenset({"baliky"})

    @property
    def native_value(self):
        return len(self.m.archiv)

    @property
    def extra_state_attributes(self):
        out = []
        for b in self.m.archiv.values():
            out.append({
                "cislo": b["cislo"], "nazov": b.get("nazov") or b["cislo"], "od": b.get("od", ""),
                "dopravca": DOPRAVCOVIA.get(b["dopravca"], b["dopravca"]), "stav_nazov": STAVY.get(b["stav"], b["stav"]),
                "miesto": self.m.miesto(b) or (b.get("udalosti") or [{}])[-1].get("miesto", ""),
                "smer": b.get("smer", "prijimam"), "majitel": b.get("majitel", "spolocny"),
                "majitel_meno": self.m.meno(b.get("majitel", SPOLOCNY)),
                "pridane": b.get("pridane", ""), "prevzate_kedy": kedy_dorucene(b) or b.get("prevzate_kedy") or b.get("zmena", ""),
                "kedy_od_dopravcu": bool(kedy_dorucene(b)),
                "vratka": bool(b.get("vratka")), "peniaze": bool(b.get("peniaze")),
                "zrusene": bool(b.get("zrusene")), "suma": b.get("suma", ""),
                "peniaze_vratene": b.get("peniaze_vratene", ""), "peniaze_potvrdil": b.get("peniaze_potvrdil", ""),
                "reklamacia": bool(b.get("reklamacia")), "rma": b.get("rma", ""),
                "reklamacia_vybavena": b.get("reklamacia_vybavena", ""), "reklamacia_vysledok": b.get("reklamacia_vysledok", ""),
                "archivovane": b.get("archivovane", ""), "zdroj": b.get("zdroj", ""),
                "heslo": b.get("heslo", ""),
                "odkaz": b.get("odkaz", ""),
                "link": "" if b.get("vratka") and not b.get("udalosti") else (dop.lidl_link(b["lidl_obj"], b["cislo"]) if b.get("lidl_obj") and b["dopravca"] not in ("posta", "packeta", "gls", "sps") else (dop.link(b["dopravca"], b["cislo"]) or "")),
                "vratka": bool(b.get("vratka")), "obrazok": b.get("obrazok", ""),
            })
        out.sort(key=lambda x: x["prevzate_kedy"] or x["archivovane"], reverse=True)
        return {"integracia": DOMAIN, "druh": "historia", "baliky": out}
