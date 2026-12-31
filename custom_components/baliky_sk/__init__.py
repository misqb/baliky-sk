"""Balíky SK – sledovanie zásielok slovenských dopravcov pre celú domácnosť."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import voluptuous as vol
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval

from . import dopravcovia as dop
from .const import (
    DOMAIN, DOPRAVCOVIA, INE, O_PARCEL, O_UPOZORNENIA_TEL, O_ZDIELANIE, PLATFORMS, SIGNAL, SPOLOCNY, STATIKA, STAVY, VERZIA,
)
from .http import KodView, NahratView, ObrazokView
from .manazer import REKLAMACIA_VYSLEDKY, Manazer
from .notifikacie import Notifikacie
from .parcel import ParcelZdroj

INTERVAL = timedelta(minutes=20)
SLUZBY = ("nauc", "nauc_text", "pravidlo_zmazat", "stornovat", "pridat", "upravit", "zaukolovat", "prevzate", "odstranit", "historia", "aktualizovat", "spracuj_text",
          "peniaze_vratene", "reklamacia_vybavena", "emaily", "email_znova")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    m = Manazer(hass, entry)
    await m.nacitaj()
    await m.nacitaj_emaily()
    hass.data[DOMAIN] = m

    if not hass.data.get(f"{DOMAIN}_web"):  # cesty a karty stačí zaregistrovať raz za beh HA
        hass.data[f"{DOMAIN}_web"] = True
        for v in (ObrazokView, NahratView, KodView):
            hass.http.register_view(v())
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIKA, str(Path(__file__).parent / "frontend"), True)])
        for f in ("baliky-sk-card.js", "baliky-sk-emaily-card.js"):
            add_extra_js_url(hass, f"{STATIKA}/{f}?v={VERZIA}")

    _sluzby(hass, m)
    entry.async_on_unload(entry.add_update_listener(_zmena_moznosti))
    entry.async_on_unload(hass.bus.async_listen("imap_content", m.imap_udalost))
    if m.moznosti[O_ZDIELANIE]:
        entry.async_on_unload(hass.bus.async_listen("mobile_app.share", m.share_udalost))
    if m.moznosti[O_UPOZORNENIA_TEL]:
        @callback
        def _je_notif(d) -> bool:
            return str(d.get("entity_id", "")).endswith("_last_notification")

        entry.async_on_unload(hass.bus.async_listen("state_changed", m.notifikacia_zmena, event_filter=_je_notif))

    @callback
    def _polnoc(_now):  # prepočítať „pripomenúť dnes“ / dni do konca
        async_dispatcher_send(hass, SIGNAL)

    entry.async_on_unload(async_track_time_interval(hass, m.aktualizuj, INTERVAL))
    entry.async_on_unload(async_track_time_change(hass, _polnoc, hour=0, minute=0, second=30))
    entry.async_on_unload(async_track_time_change(hass, m.kontrola_peniaze, hour=10, minute=0, second=0))
    entry.async_on_unload(async_track_time_change(hass, m.kontrola_reklamacia, hour=10, minute=0, second=20))
    Notifikacie(hass, entry, m).spusti()
    if m.moznosti[O_PARCEL]:
        ParcelZdroj(hass, m, m.moznosti[O_PARCEL]).spusti(entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, m.aktualizuj(), f"{DOMAIN}_prva_aktualizacia")
    return True


async def _zmena_moznosti(hass: HomeAssistant, entry: ConfigEntry) -> None:
    dop.DHL_CACHE.clear()
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    m: Manazer = hass.data.pop(DOMAIN)
    await m.uloz_hned()
    for s in SLUZBY:
        hass.services.async_remove(DOMAIN, s)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Po odstránení integrácie zmaž aj uložené balíky a denník e-mailov (obrázky ostanú v priečinku)."""
    m = Manazer(hass, entry)
    await m.store.async_remove()
    await m.store_emaily.async_remove()


def _sluzby(hass: HomeAssistant, m: Manazer) -> None:
    txt = cv.string
    nic_txt = vol.Any(None, txt)

    def majitel(v) -> str:
        return m.osoba_id(v) or SPOLOCNY

    def kam(v):
        """ID miesta doručenia z ID alebo názvu."""
        if v is None or v == "" or v in m.miesta_dor or str(v).lower() in (INE, "iné"):
            return INE if str(v).lower() == "iné" else v
        for k, x in m.miesta_dor.items():
            if x["nazov"].lower() == str(v).lower():
                return k
        raise ServiceValidationError(f"Neznáme miesto doručenia: {v}")

    async def pridat(call: ServiceCall):
        d = call.data
        c = await m.pridat(d["cislo"], d["nazov"], d["dopravca"], d["od"], d.get("ocakavane"), d["miesto"], smer=d["smer"],
                           majitel=majitel(d["majitel"]), pin=d["pin"], vratka=d["vratka"], peniaze=d["peniaze"],
                           reklamacia=d["reklamacia"], rma=d["rma"])
        return {"cislo": c}

    async def upravit(call: ServiceCall):
        kw = {k: v for k, v in call.data.items() if k != "cislo"}
        if "kam" in kw:
            kw["kam"] = kam(kw["kam"])
        await m.upravit(call.data["cislo"], **kw)

    async def zaukolovat(call: ServiceCall):
        m.zaukolovat(call.data["cislo"], call.data["kto"], call.data["od_koho"])

    async def prevzate(call: ServiceCall):
        m.prevzate(call.data["cislo"], True)

    async def odstranit(call: ServiceCall):
        m.odstranit(call.data["cislo"])

    async def historia(call: ServiceCall):
        {"archivovat": m.archivovat, "obnovit": m.obnovit, "zmazat": m.zmazat_z_historie}[call.data["akcia"]](call.data["cislo"])

    async def aktualizovat(call: ServiceCall):
        if call.data.get("cislo"):
            await m.aktualizuj_jeden(dop.norm_cislo(call.data["cislo"]))
            m.uloz()
        else:
            await m.aktualizuj()

    async def spracuj_text(call: ServiceCall):
        v = await m.spracuj_text(call.data["text"], "ručne", None, potvrdit=call.data["potvrdit"])
        return {"vysledok": v or []}

    async def stornovat(call: ServiceCall):
        m.stornovat(call.data["cislo"], call.data["zaplatena"], call.data["lehota"], call.data["suma"])

    async def peniaze(call: ServiceCall):
        m.potvrdit_peniaze(call.data["cislo"], m.osoba_id(call.data["kto"]), call.data["vratene"])

    async def reklamacia(call: ServiceCall):
        m.reklamacia_vybavit(call.data["cislo"], call.data["vysledok"], m.osoba_id(call.data["kto"]), call.data["vybavena"])

    async def emaily(call: ServiceCall):
        return {"emaily": m.emaily, "entry_id": m.imap_entry(), "pravidla": m.pravidla, "texty": m.texty}

    async def nauc(call: ServiceCall):
        d = dict(call.data)
        return await m.nauc_email(d.pop("entry_id") or m.imap_entry(), d.pop("uid"), **d)

    async def nauc_text(call: ServiceCall):
        return await m.nauc_text(**call.data)

    async def pravidlo_zmazat(call: ServiceCall):
        m.zmaz_pravidlo(call.data["id"])

    async def email_znova(call: ServiceCall):
        return await m.email_znova(call.data["entry_id"] or m.imap_entry(), call.data["uid"])

    def reg(nazov, fn, schema, odpoved=SupportsResponse.NONE):
        hass.services.async_register(DOMAIN, nazov, fn, vol.Schema(schema), supports_response=odpoved)

    reg("pridat", pridat, {
        vol.Optional("cislo", default=""): txt, vol.Optional("nazov", default=""): txt,
        vol.Optional("dopravca", default="auto"): txt, vol.Optional("od", default=""): txt,
        vol.Optional("ocakavane"): nic_txt, vol.Optional("miesto", default=""): txt,
        vol.Optional("smer", default="prijimam"): vol.In(["prijimam", "odosielam"]),
        vol.Optional("majitel", default=SPOLOCNY): txt, vol.Optional("pin", default=""): txt,
        vol.Optional("vratka", default=False): cv.boolean, vol.Optional("peniaze", default=False): cv.boolean,
        vol.Optional("reklamacia", default=False): cv.boolean, vol.Optional("rma", default=""): txt,
    }, SupportsResponse.OPTIONAL)
    reg("upravit", upravit, {
        vol.Required("cislo"): txt,
        **{vol.Optional(k): nic_txt for k in ("nove_cislo", "nazov", "dopravca", "od", "ocakavane", "miesto", "majitel",
                                              "vyzdvihne", "pin", "ulozene_do", "rma", "kam", "adresa")},
        vol.Optional("stav"): vol.Any("", None, vol.In(list(STAVY))),
        vol.Optional("smer"): vol.Any("", None, vol.In(["prijimam", "odosielam"])),
        vol.Optional("pripomienky"): vol.Any(None, vol.In(["predvolene", "denne", "pracovne", "pred_lehotou", "vypnute"])),
        **{vol.Optional(k): vol.Any(None, cv.boolean) for k in ("vratka", "peniaze", "reklamacia")},
        vol.Optional("peniaze_lehota"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=1, max=365))), vol.Optional("suma"): vol.Any(None, txt),
    })
    reg("zaukolovat", zaukolovat, {vol.Required("cislo"): txt, vol.Optional("kto", default=""): txt, vol.Optional("od_koho", default=""): txt})
    reg("stornovat", stornovat, {
        vol.Required("cislo"): txt, vol.Optional("zaplatena", default=False): cv.boolean,
        vol.Optional("lehota", default=14): vol.All(vol.Coerce(int), vol.Range(min=1, max=365)), vol.Optional("suma", default=""): txt})
    reg("prevzate", prevzate, {vol.Required("cislo"): txt})
    reg("odstranit", odstranit, {vol.Required("cislo"): txt})
    reg("historia", historia, {vol.Required("cislo"): txt, vol.Required("akcia"): vol.In(["archivovat", "obnovit", "zmazat"])})
    reg("aktualizovat", aktualizovat, {vol.Optional("cislo"): txt})
    reg("spracuj_text", spracuj_text, {vol.Required("text"): txt, vol.Optional("potvrdit", default=False): cv.boolean}, SupportsResponse.OPTIONAL)
    reg("peniaze_vratene", peniaze, {vol.Required("cislo"): txt, vol.Optional("kto", default=""): txt, vol.Optional("vratene", default=True): cv.boolean})
    reg("reklamacia_vybavena", reklamacia, {
        vol.Required("cislo"): txt, vol.Optional("vysledok", default=""): vol.Any("", vol.In(list(REKLAMACIA_VYSLEDKY))),
        vol.Optional("kto", default=""): txt, vol.Optional("vybavena", default=True): cv.boolean})
    reg("emaily", emaily, {}, SupportsResponse.ONLY)
    reg("nauc", nauc, {
        vol.Required("uid"): txt, vol.Optional("entry_id", default=""): txt, vol.Optional("ignorovat", default=False): cv.boolean,
        vol.Optional("stav", default=""): vol.Any("", vol.In(list(STAVY))), vol.Optional("dopravca", default=""): vol.Any("", vol.In(list(DOPRAVCOVIA))),
        **{vol.Optional(k, default=""): txt for k in ("cislo", "pin", "miesto", "nazov")}}, SupportsResponse.ONLY)
    reg("nauc_text", nauc_text, {
        vol.Required("text"): txt, **{vol.Optional(k, default=""): txt for k in ("znak", "veta")}, vol.Optional("ignorovat", default=False): cv.boolean,
        vol.Optional("stav", default=""): vol.Any("", vol.In(list(STAVY))), vol.Optional("dopravca", default=""): vol.Any("", vol.In(list(DOPRAVCOVIA))),
        **{vol.Optional(k, default=""): txt for k in ("cislo", "pin", "miesto", "nazov")}}, SupportsResponse.ONLY)
    reg("pravidlo_zmazat", pravidlo_zmazat, {vol.Required("id"): txt})
    reg("email_znova", email_znova, {vol.Required("uid"): txt, vol.Optional("entry_id", default=""): txt}, SupportsResponse.ONLY)
