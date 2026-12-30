"""Sprievodca nastavením: ľudia, miesta doručenia, dopravcovia, zdroje a notifikácie."""
from __future__ import annotations

import secrets

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import (
    DOMAIN, NOTIF_DRUHY, O_ARCHIV, O_DENNIK, O_DHL, O_DOPRAVCOVIA, O_IMAP, O_MAPA, O_MIESTA, O_NOTIF, O_NOTIF_CESTA, O_OSOBY,
    O_PARCEL, O_PRIPOMIENKA_CAS, O_PRIPOMIENKY, O_UPOZORNENIA_TEL, O_ZDIELANIE, PREDVOLENE, REZIMY, SLEDOVATELNI,
)
from .parcel import DOMENY, nainstalovane

TEXT = sel.TextSelector()
FARBY = [[14, 165, 233], [236, 72, 153], [245, 158, 11], [34, 197, 94], [168, 85, 247], [239, 68, 68]]


def schema_osoba(x: dict | None = None, poradie: int = 0) -> vol.Schema:
    x = x or {}
    return vol.Schema({
        vol.Required("meno", description={"suggested_value": x.get("meno", "")}): TEXT,
        vol.Required("farba", default=x.get("farba") or FARBY[poradie % len(FARBY)]): sel.ColorRGBSelector(),
        vol.Optional("telefony", default=x.get("telefony") or []): sel.DeviceSelector(
            sel.DeviceSelectorConfig(integration="mobile_app", multiple=True)),
        vol.Required("vyzdvihuje", default=x.get("vyzdvihuje", True)): sel.BooleanSelector(),
    })


def schema_miesto(x: dict | None = None) -> vol.Schema:
    x = x or {}
    return vol.Schema({
        vol.Required("nazov", description={"suggested_value": x.get("nazov", "")}): TEXT,
        vol.Optional("ikona", default=x.get("ikona") or "🏠"): TEXT,
        vol.Required("farba", default=x.get("farba") or FARBY[3]): sel.ColorRGBSelector(),
        vol.Optional("adresa", description={"suggested_value": x.get("adresa", "")}): TEXT,
    })


def schema_dopravcovia(hass, o: dict) -> vol.Schema:
    mam = nainstalovane(hass)
    return vol.Schema({
        vol.Optional(O_DOPRAVCOVIA, default=list(o[O_DOPRAVCOVIA])): sel.SelectSelector(sel.SelectSelectorConfig(
            options=[sel.SelectOptionDict(value=k, label=v) for k, v in SLEDOVATELNI.items()], multiple=True,
            mode=sel.SelectSelectorMode.LIST)),
        vol.Optional(O_DHL, description={"suggested_value": o[O_DHL]}): sel.TextSelector(
            sel.TextSelectorConfig(type=sel.TextSelectorType.PASSWORD)),
        vol.Optional(O_PARCEL, default=list(o[O_PARCEL])): sel.SelectSelector(sel.SelectSelectorConfig(
            options=[sel.SelectOptionDict(value=k, label=f"{k.upper()} (ha-{k}{'' if k in mam else ' – nenainštalované'})") for k in DOMENY],
            multiple=True, mode=sel.SelectSelectorMode.LIST)),
    })


def osoba(v: dict, ident: str | None = None) -> dict:
    return {"id": ident or "o" + secrets.token_hex(4), "meno": v["meno"].strip(), "farba": [int(c) for c in v["farba"]],
            "telefony": list(v.get("telefony") or []), "vyzdvihuje": v["vyzdvihuje"]}


def miesto(v: dict, ident: str | None = None) -> dict:
    return {"id": ident or "m" + secrets.token_hex(4), "nazov": v["nazov"].strip(), "ikona": (v.get("ikona") or "📍").strip(),
            "farba": [int(c) for c in v["farba"]], "adresa": (v.get("adresa") or "").strip()}


class BalikyFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._o: dict = {}

    async def async_step_user(self, user_input=None):
        """Prvý človek; ďalší sa pridajú v nastaveniach."""
        chyby = {}
        if user_input is not None:
            if user_input["meno"].strip():
                self._o[O_OSOBY] = [osoba(user_input)]
                return await self.async_step_dopravcovia()
            chyby["meno"] = "prazdne"
        return self.async_show_form(step_id="user", data_schema=schema_osoba(user_input), errors=chyby)

    async def async_step_dopravcovia(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Balíky SK", data={}, options={**self._o, **user_input})
        return self.async_show_form(step_id="dopravcovia", data_schema=schema_dopravcovia(self.hass, PREDVOLENE))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return BalikyMoznosti()


class BalikyMoznosti(config_entries.OptionsFlow):
    def __init__(self) -> None:
        self._id = ""

    @property
    def _o(self) -> dict:
        return {**PREDVOLENE, **self.config_entry.options}

    def _uloz(self, **zmeny):
        return self.async_create_entry(data={**self.config_entry.options, **zmeny})

    async def async_step_init(self, user_input=None):
        menu = ["osoba_nova"] + (["osoba_vyber"] if self._o[O_OSOBY] else []) + ["miesto_nove"] \
            + (["miesto_vyber"] if self._o[O_MIESTA] else []) + ["dopravcovia", "zdroje", "notifikacie", "historia"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    # ---------- spoločné pre ľudí a miesta ----------
    async def _nova(self, step, kluc, user_input, schema, tvorba, pole):
        chyby = {}
        if user_input is not None:
            meno = user_input[pole].strip()
            if not meno:
                chyby[pole] = "prazdne"
            elif any(x[pole].lower() == meno.lower() for x in self._o[kluc]):
                chyby[pole] = "existuje"
            else:
                return self._uloz(**{kluc: [*self._o[kluc], tvorba(user_input)]})
        return self.async_show_form(step_id=step, data_schema=schema, errors=chyby)

    async def _vyber(self, step, kluc, user_input, pole, dalej):
        if user_input is not None:
            self._id = user_input["vyber"]
            return await dalej()
        return self.async_show_form(step_id=step, data_schema=vol.Schema({
            vol.Required("vyber"): sel.SelectSelector(sel.SelectSelectorConfig(
                options=[sel.SelectOptionDict(value=x["id"], label=x[pole]) for x in self._o[kluc]]))}))

    async def _uprava(self, step, kluc, user_input, schema, tvorba, pole):
        stary = next(x for x in self._o[kluc] if x["id"] == self._id)
        chyby = {}
        if user_input is not None:
            if user_input.pop("odstranit", False):
                return self._uloz(**{kluc: [x for x in self._o[kluc] if x["id"] != self._id]})
            if user_input[pole].strip():
                return self._uloz(**{kluc: [tvorba(user_input, self._id) if x["id"] == self._id else x for x in self._o[kluc]]})
            chyby[pole] = "prazdne"
        return self.async_show_form(step_id=step, errors=chyby, data_schema=schema(stary).extend(
            {vol.Optional("odstranit", default=False): sel.BooleanSelector()}))

    async def async_step_osoba_nova(self, user_input=None):
        return await self._nova("osoba_nova", O_OSOBY, user_input, schema_osoba(user_input, len(self._o[O_OSOBY])), osoba, "meno")

    async def async_step_osoba_vyber(self, user_input=None):
        return await self._vyber("osoba_vyber", O_OSOBY, user_input, "meno", self.async_step_osoba_uprava)

    async def async_step_osoba_uprava(self, user_input=None):
        return await self._uprava("osoba_uprava", O_OSOBY, user_input, schema_osoba, osoba, "meno")

    async def async_step_miesto_nove(self, user_input=None):
        return await self._nova("miesto_nove", O_MIESTA, user_input, schema_miesto(user_input), miesto, "nazov")

    async def async_step_miesto_vyber(self, user_input=None):
        return await self._vyber("miesto_vyber", O_MIESTA, user_input, "nazov", self.async_step_miesto_uprava)

    async def async_step_miesto_uprava(self, user_input=None):
        return await self._uprava("miesto_uprava", O_MIESTA, user_input, schema_miesto, miesto, "nazov")

    # ---------- ostatné ----------
    async def async_step_dopravcovia(self, user_input=None):
        if user_input is not None:
            return self._uloz(**{O_DHL: "", O_PARCEL: [], **user_input})
        return self.async_show_form(step_id="dopravcovia", data_schema=schema_dopravcovia(self.hass, self._o))

    async def async_step_zdroje(self, user_input=None):
        o = self._o
        if user_input is not None:
            return self._uloz(**{O_IMAP: "", **user_input})
        return self.async_show_form(step_id="zdroje", data_schema=vol.Schema({
            vol.Optional(O_IMAP, description={"suggested_value": o[O_IMAP] or None}): sel.ConfigEntrySelector(
                sel.ConfigEntrySelectorConfig(integration="imap")),
            vol.Required(O_DENNIK, default=o[O_DENNIK]): sel.BooleanSelector(),
            vol.Required(O_ZDIELANIE, default=o[O_ZDIELANIE]): sel.BooleanSelector(),
            vol.Required(O_UPOZORNENIA_TEL, default=o[O_UPOZORNENIA_TEL]): sel.BooleanSelector(),
            vol.Required(O_MAPA, default=o[O_MAPA]): sel.BooleanSelector(),
        }))

    async def async_step_historia(self, user_input=None):
        if user_input is not None:
            return self._uloz(**user_input)
        return self.async_show_form(step_id="historia", data_schema=vol.Schema({
            vol.Required(O_ARCHIV, default=self._o[O_ARCHIV]): sel.NumberSelector(sel.NumberSelectorConfig(
                min=0, max=720, step=1, unit_of_measurement="h", mode=sel.NumberSelectorMode.BOX)),
        }))

    async def async_step_notifikacie(self, user_input=None):
        o = self._o
        if user_input is not None:
            return self._uloz(**{O_NOTIF: [], O_NOTIF_CESTA: "", **user_input})
        return self.async_show_form(step_id="notifikacie", data_schema=vol.Schema({
            vol.Optional(O_NOTIF, default=list(o[O_NOTIF])): sel.SelectSelector(sel.SelectSelectorConfig(
                options=list(NOTIF_DRUHY), multiple=True, mode=sel.SelectSelectorMode.LIST, translation_key="notif_druh")),
            vol.Optional(O_NOTIF_CESTA, description={"suggested_value": o[O_NOTIF_CESTA]}): TEXT,
            vol.Required(O_PRIPOMIENKY, default=o[O_PRIPOMIENKY]): sel.SelectSelector(sel.SelectSelectorConfig(
                options=list(REZIMY), translation_key="rezim")),
            vol.Required(O_PRIPOMIENKA_CAS, default=o[O_PRIPOMIENKA_CAS]): sel.TimeSelector(),
        }))
