"""Stav zásielok z integrácií ha-parcel-integrations (voliteľné, zatiaľ DPD).

Nič nesťahuje ani sa nikam neprihlasuje – číta senzory, ktoré už v Home Assistante sú.
Spoločný formát: https://ha-parcel-integrations.github.io/contract/
"""
from __future__ import annotations

import logging

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
DOMENY = {"dpd": "dpd"}  # doména integrácie → kód dopravcu
SENZORY = {"incoming_parcels", "delivered_parcels"}  # odosielané zásielky si používateľ eviduje sám
STAVY = {
    "registered": ("pripravuje_sa", "Odosielateľ zásielku pripravuje"),
    "in_transit": ("na_ceste", "Na ceste"),
    "out_for_delivery": ("dorucuje_sa", "Kuriér zásielku vezie"),
    "at_pickup_point": ("na_vydajnom_mieste", "Pripravené na vyzdvihnutie"),
    "delivered": ("dorucene", "Doručené"),
    "returning": ("vratene", "Vracia sa odosielateľovi"),
    "problem": ("na_ceste", "Dopravca hlási problém so zásielkou"),
}
# presnejší text, než dáva spoločný stav (raw_status integrácie)
PODROBNE = {"AT_DELIVERY_CENTER": "V doručovacom depe DPD, čaká na rozvoz"}
PORADIE = ["neznamy", "chyba", "pripravuje_sa", "na_ceste", "dorucuje_sa", "na_vydajnom_mieste", "dorucene"]


def _text(v) -> str:
    """Meno odosielateľa / miesta – podľa dopravcu text alebo slovník."""
    if isinstance(v, dict):
        v = v.get("name") or v.get("address") or ""
    return str(v or "").strip()


def nainstalovane(hass: HomeAssistant) -> list[str]:
    return [d for d in DOMENY if hass.config_entries.async_loaded_entries(d)]


class ParcelZdroj:
    def __init__(self, hass: HomeAssistant, m, povolene) -> None:
        self.hass, self.m, self.povolene = hass, m, set(povolene)

    def spusti(self, entry) -> None:
        @callback
        def _moj(d) -> bool:
            s = d.get("new_state")
            return bool(s and str(d.get("entity_id", "")).startswith("sensor.") and isinstance(s.attributes.get("parcels"), list))

        entry.async_on_unload(self.hass.bus.async_listen("state_changed", self._zmena, event_filter=_moj))
        entry.async_create_background_task(self.hass, self.nacitaj(), "baliky_parcel")

    def _dopravca(self, entity_id: str) -> str:
        r = er.async_get(self.hass).async_get(entity_id)
        return DOMENY.get(r.platform, "") if r and r.platform in self.povolene and r.translation_key in SENZORY else ""

    async def _zmena(self, event: Event) -> None:
        if d := self._dopravca(event.data["entity_id"]):
            await self._spracuj(d, event.data["new_state"].attributes["parcels"])

    async def nacitaj(self) -> None:
        """Po štarte prejdi všetko, čo integrácie práve vedia."""
        for s in self.hass.states.async_all("sensor"):
            if isinstance(s.attributes.get("parcels"), list) and (d := self._dopravca(s.entity_id)):
                await self._spracuj(d, s.attributes["parcels"])

    async def _spracuj(self, dopravca: str, zasielky: list[dict]) -> None:
        zmena = False
        for z in zasielky:
            try:
                zmena |= await self._jedna(dopravca, z)
            except Exception:  # noqa: BLE001 – jedna zlá zásielka nesmie zastaviť ostatné
                _LOGGER.exception("Zásielka z integrácie %s sa nedala spracovať", dopravca)
        if zmena:
            self.m.uloz()

    async def _jedna(self, dopravca: str, z: dict) -> bool:
        m, cislo, status = self.m, str(z.get("barcode") or "").replace(" ", "").upper(), z.get("status")
        if not cislo or status not in STAVY:
            return False
        # to isté DPD číslo môže patriť zásielke, ktorú podal iný dopravca (Chronopost)
        c = next((k for k, b in m.baliky.items() if k == cislo or b.get("partner") == cislo), None)
        if c is None:
            if cislo in m.archiv or z.get("delivered") or any(b.get("partner") == cislo for b in m.archiv.values()):
                return False
            c = await m.pridat(cislo, nazov=_text(z.get("contents")) or _text(z.get("sender")), dopravca=dopravca,
                               od=_text(z.get("sender")), zdroj=f"integrácia {dopravca.upper()}")
        b = m.baliky[c]
        if b.get("prevzate") or b.get("vratka") or b.get("smer") == "odosielam":
            return False
        stav, text = STAVY[status]
        podrobne = PODROBNE.get(str(z.get("raw_status") or "").upper(), "") if status == "in_transit" else ""
        text = podrobne or text
        if status == "at_pickup_point":
            b["parcel_vydaj"] = True
        elif status == "delivered" and z.get("pickup") and not b.get("parcel_vydaj"):
            # doručené DO boxu / na výdajné miesto – či si ho niekto vyzdvihol, dopravca nemusí vedieť
            stav, text = "na_vydajnom_mieste", "Doručené na výdajné miesto"
        pred = (b.get("stav"), b.get("stav_text"), b.get("miesto"), b.get("ocakavane"), b.get("od"))
        if not b.get("od"):
            b["od"] = _text(z.get("sender"))
        if (vm := _text(z.get("pickup_point"))) and not b.get("miesto") and not b.get("miesto_rucne"):
            b["miesto"] = vm
            await m._geokoduj(b)  # noqa: SLF001
        zac, kon = (dt_util.parse_datetime(str(z.get(k) or "")) for k in ("planned_from", "planned_to"))
        if zac and stav in ("na_ceste", "dorucuje_sa"):
            zac = dt_util.as_local(zac)
            b["ocakavane"] = zac.date().isoformat()
            if kon and stav == "dorucuje_sa" and (dt_util.as_local(kon) - zac).total_seconds() < 12 * 3600:
                text = f"Doručenie {zac:%H:%M}–{dt_util.as_local(kon):%H:%M}"
        dozadu = stav in PORADIE and b.get("stav") in PORADIE and PORADIE.index(stav) < PORADIE.index(b["stav"])
        if not dozadu and (stav != b.get("stav") or (text != b.get("stav_text") and (stav == "dorucuje_sa" or podrobne))):
            if b["dopravca"] == "chronopost" and dopravca == "dpd":  # na Slovensku doručuje DPD – jeho stav má pred Chronopostom prednosť
                b["dpd"] = {"stav": stav, "text": text, "cas": dt_util.now().strftime("%Y-%m-%dT%H:%M:%S"), "prednost": True}
            if status == "delivered" and stav == "dorucene" and z.get("delivered_at"):
                b["dorucene_kedy"] = str(z["delivered_at"])
            m._nastav_stav(b, stav, text)  # noqa: SLF001
        return pred != (b.get("stav"), b.get("stav_text"), b.get("miesto"), b.get("ocakavane"), b.get("od"))
