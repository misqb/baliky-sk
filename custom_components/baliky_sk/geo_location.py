from __future__ import annotations

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util.location import distance

from .const import DOMAIN, DOPRAVCOVIA, SIGNAL, STATIKA, STAVY, VERZIA
from .sensor import IKONY


async def async_setup_entry(hass, entry, async_add_entities):
    m = hass.data[DOMAIN]
    aktivne: dict[str, BalikGeo] = {}

    @callback
    def sync():
        chcem = {
            c: b for c, b in m.baliky.items()
            if not b.get("prevzate") and b["stav"] != "dorucene" and m.suradnice(b)
        }
        for c in list(aktivne):
            if c not in chcem:
                ent = aktivne.pop(c)
                hass.async_create_task(ent.async_remove(force_remove=True))
        nove = [BalikGeo(m, c) for c in chcem if c not in aktivne]
        for e in nove:
            aktivne[e.cislo] = e
        if nove:
            async_add_entities(nove)
        for c, e in aktivne.items():
            if e.hass and e not in nove:
                e.async_write_ha_state()

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL, sync))
    sync()


class BalikGeo(GeolocationEvent):
    _attr_should_poll = False
    _attr_source = DOMAIN
    _attr_unit_of_measurement = "km"

    def __init__(self, m, cislo):
        self.m = m
        self.cislo = cislo
        self._attr_unique_id = f"{DOMAIN}_geo_{cislo}"
        self.entity_id = f"geo_location.{DOMAIN}_{cislo.lower()}"

    @property
    def _b(self):
        return self.m.baliky.get(self.cislo, {})

    @property
    def name(self):
        return self._b.get("nazov") or self.cislo

    @property
    def icon(self):
        return IKONY.get(self._b.get("stav"), "mdi:package-variant")

    @property
    def entity_picture(self):
        b = self._b
        if b.get("smer") == "odosielam":
            n = "odoslane"
        else:
            n = {"na_vydajnom_mieste": "vydaj", "dorucuje_sa": "kurier", "chyba": "chyba", "vratene": "chyba"}.get(b.get("stav"), "cesta")
        return f"{STATIKA}/pin_{n}.svg?v={VERZIA}"

    @property
    def latitude(self):
        s = self.m.suradnice(self._b)
        return s[0] if s else None

    @property
    def longitude(self):
        s = self.m.suradnice(self._b)
        return s[1] if s else None

    @property
    def distance(self):
        if self.latitude is None:
            return None
        d = distance(self.hass.config.latitude, self.hass.config.longitude, self.latitude, self.longitude)
        return round(d / 1000, 1) if d is not None else None

    @property
    def extra_state_attributes(self):
        b = self._b
        return {
            "cislo": self.cislo,
            "miesto": self.m.miesto(b),
            "stav": STAVY.get(b.get("stav"), b.get("stav")),
            "dopravca": DOPRAVCOVIA.get(b.get("dopravca"), b.get("dopravca")),
            "ulozene_do": b.get("ulozene_do", ""),
        }
