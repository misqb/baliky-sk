"""Vstavané notifikácie do telefónov ľudí z nastavení (appka Home Assistant), vrátane tlačidiel."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN, EVENT_NOVY, EVENT_PENIAZE, EVENT_REKLAMACIA, EVENT_TEXT, EVENT_ULOHA, EVENT_ZMENA, O_NOTIF, O_NOTIF_CESTA,
    O_PRIPOMIENKA_CAS, SPOLOCNY,
)

_LOGGER = logging.getLogger(__name__)
AKCIA = "BALIKYSK"


def _datum(d) -> str:
    return ".".join(reversed(str(d)[:10].split("-"))) if d else ""


class Notifikacie:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, m) -> None:
        self.hass, self.entry, self.m = hass, entry, m
        self.druhy = set(m.moznosti[O_NOTIF])

    def spusti(self) -> None:
        bus, unload = self.hass.bus, self.entry.async_on_unload
        unload(bus.async_listen(EVENT_NOVY, self._balik))
        unload(bus.async_listen(EVENT_ZMENA, self._balik))
        unload(bus.async_listen(EVENT_ULOHA, self._balik))
        unload(bus.async_listen(EVENT_PENIAZE, self._peniaze))
        unload(bus.async_listen(EVENT_REKLAMACIA, self._reklamacia))
        unload(bus.async_listen(EVENT_TEXT, self._text))
        unload(bus.async_listen("mobile_app_notification_action", self._akcia))
        t = dt_util.parse_time(str(self.m.moznosti[O_PRIPOMIENKA_CAS]))
        if t and "pripomienka" in self.druhy:
            unload(async_track_time_change(self.hass, self._pripomienka, hour=t.hour, minute=t.minute, second=t.second))

    # ---------- komu ----------
    def _sluzba(self, device_id: str) -> str:
        """notify služba telefónu podľa zariadenia vybraného v nastaveniach."""
        try:
            from homeassistant.components.mobile_app.util import get_notify_service, webhook_id_from_device_id  # noqa: PLC0415
            return get_notify_service(self.hass, webhook_id_from_device_id(self.hass, device_id)) or ""
        except Exception:  # noqa: BLE001 – appka nie je nainštalovaná / zariadenie už neexistuje
            return ""

    def prijemcovia(self, majitel: str) -> list[str]:
        """Osoby pre balík: majiteľ; pri spoločnom (alebo majiteľovi bez telefónu) všetci, čo vyzdvihujú."""
        o = self.m.osoby.get(majitel)
        if majitel != SPOLOCNY and o and o.get("telefony"):
            return [majitel]
        return [k for k, x in self.m.osoby.items() if x.get("vyzdvihuje", True) and x.get("telefony")]

    async def posli(self, osoby, title: str, message: str, tag: str, **data) -> None:
        cesta = self.m.moznosti[O_NOTIF_CESTA]
        for k in dict.fromkeys(osoby):
            akcie = data.get("actions")
            d = {"tag": tag, "group": DOMAIN, "channel": "Balíky", **data}
            if cesta:
                d.update(clickAction=cesta, url=cesta)
            if callable(akcie):
                d["actions"] = akcie(k)
            for dev in self.m.osoby.get(k, {}).get("telefony") or []:
                sluzba = self._sluzba(dev)
                if not sluzba:
                    _LOGGER.warning("Notifikácia pre %s: telefón nemá notify službu", self.m.meno(k))
                    continue
                try:
                    await self.hass.services.async_call("notify", sluzba, {"title": title, "message": message, "data": d})
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("Notifikáciu pre %s sa nepodarilo poslať: %s", self.m.meno(k), err)

    async def _zmaz(self, tag: str) -> None:
        for k in self.m.osoby:
            for dev in self.m.osoby[k].get("telefony") or []:
                if s := self._sluzba(dev):
                    await self.hass.services.async_call("notify", s, {"message": "clear_notification", "data": {"tag": tag}})

    # ---------- balík: nový / zmena stavu / úloha ----------
    async def _balik(self, event: Event) -> None:
        d, uloha = event.data, event.event_type == EVENT_ULOHA
        druh = "uloha" if uloha else "novy" if event.event_type == EVENT_NOVY else d["stav"]
        if druh not in self.druhy:
            return
        majitel, vyzdvihne = d["majitel"], d["vyzdvihne"]
        komu = [vyzdvihne] if uloha else self.prijemcovia(majitel) + ([vyzdvihne] if vyzdvihne else [])
        pre = f" ({d['majitel_meno']})" if majitel != SPOLOCNY and d["majitel_meno"] else ""
        odosl = d["smer"] == "odosielam"
        if uloha:
            nadpis = ("↩️ Odnes vratku" if d["vratka"] else "🙋 Vyzdvihni balík") + pre
        elif druh == "novy":
            nadpis = f"📦 Nový balík ({d['dopravca']})"
        elif odosl:
            nadpis = {"na_vydajnom_mieste": "📤 Tvoj balík čaká na adresáta", "dorucuje_sa": "📤 Kuriér doručuje tvoj balík",
                      "dorucene": "📤 Odoslaný balík doručený"}.get(druh, "📤 Odoslaný balík sa vracia")
        else:
            nadpis = {"na_vydajnom_mieste": "📬 Balík na vyzdvihnutie", "dorucuje_sa": "🚚 Kuriér vezie balík",
                      "dorucene": "✅ Balík doručený"}.get(druh, "↩️ Balík sa vracia") + pre
        caka = d["stav"] == "na_vydajnom_mieste" and not odosl
        t = d["nazov"] + (f" — {d['miesto']}" if d["miesto"] else "")
        if uloha:
            t = f"{d.get('od_koho') or 'Niekto'} ťa prosí {'odniesť vratku' if d['vratka'] else 'vyzdvihnúť'}: {t}"
        if d["ulozene_do"]:
            t += f" (uložené do {_datum(d['ulozene_do'])})"
        if druh == "novy":
            t += f" · {d['cislo']}"
        if d["vyzdvihne_meno"] and not uloha:
            t += f" · vyzdvihne {d['vyzdvihne_meno']}"
        if caka:
            t += f" 🔑 PIN: {d['pin']}" if d["pin"] else "\n🔑 Ak máš PIN na vyzdvihnutie, môžeš ho zadať tu."

        def akcie(ja: str) -> list[dict]:
            a = []
            if caka:
                a.append({"action": f"{AKCIA}|PREVZATY|{d['cislo']}", "title": "✅ Prevzaté"})
                if not d["pin"]:
                    a.append({"action": f"{AKCIA}|PIN|{d['cislo']}", "title": "🔑 Zadať PIN", "behavior": "textInput",
                              "textInputButtonTitle": "Uložiť", "textInputPlaceholder": "PIN"})
                if not uloha and not vyzdvihne:
                    druhy = [k for k, x in self.m.osoby.items() if k != ja and x.get("vyzdvihuje", True)]
                    a += [{"action": f"{AKCIA}|ULOHA|{d['cislo']}|{k}|{ja}", "title": f"🙋 {self.m.meno(k)}"} for k in druhy[:1]]
                if d["mapa"]:
                    a.append({"action": "URI", "uri": d["mapa"], "title": "🧭 Navigovať"})
            elif d["link"]:
                a.append({"action": "URI", "uri": d["link"], "title": "Sledovať"})
            return a[:3]

        extra = {"image": d["kod_obr"]} if d["kod_obr"] and (caka or d["vratka"] or odosl) else {}
        await self.posli(komu, nadpis, t, f"balik_{d['cislo']}{'_uloha' if uloha else ''}", actions=akcie, **extra)

    # ---------- denná pripomienka ----------
    async def _pripomienka(self, _now) -> None:
        for os, x in self.m.osoby.items():
            if not x.get("telefony"):
                continue
            riadky = []
            for b in self.m.baliky.values():
                if not self.m.pripomenut_dnes(b):
                    continue
                if (b["vyzdvihne"] != os) if b.get("vyzdvihne") else os not in self.prijemcovia(b.get("majitel", SPOLOCNY)):
                    continue
                zost, do = self.m.dni_do_konca(b), b.get("ulozene_do")
                lehota = "" if not do else " (⚠️ DNES posledný deň)" if zost == 0 else " (zajtra posledný deň)" if zost == 1 else f" (do {_datum(do)})"
                pin = f" · {'kód' if b.get('vratka') else 'PIN'} {b['pin']}" if b.get("pin") else ""
                riadky.append(f"• {'↩️ Vratka: ' if b.get('vratka') else ''}{b.get('nazov') or b['cislo']}"
                              f"{' — ' + self.m.miesto(b) if self.m.miesto(b) else ''}{lehota}{pin}")
            if riadky:
                await self.posli([os], f"📬 Balíky na vybavenie: {len(riadky)} ks", "\n".join(riadky), "baliky_pripomienka")

    # ---------- vratky, reklamácie, spracovaný text ----------
    async def _peniaze(self, event: Event) -> None:
        d, tag = event.data, f"balik_peniaze_{event.data['cislo']}"
        if d["akcia"] == "potvrdene":
            await self._zmaz(tag)
        elif d["akcia"] == "pripomienka" and "peniaze" in self.druhy:
            await self.posli(self.prijemcovia(d["majitel"]), "💶 Prišli peniaze za zrušenú objednávku?" if d.get("zrusene") else "💶 Prišli peniaze za vratku?",
                             f"{d['nazov']}{' → ' + d['od'] if d['od'] else ''} – {'zrušené' if d.get('zrusene') else 'odovzdané'} pred {d['dni']} dňami{' (' + d['suma'] + ' €)' if d.get('suma') else ''}. Ak peniaze ešte neprišli, ozvi sa e-shopu.",
                             tag, actions=lambda ja: [{"action": f"{AKCIA}|PENIAZE|{d['cislo']}|{ja}", "title": "✅ Peniaze prišli"}])

    async def _reklamacia(self, event: Event) -> None:
        d, tag = event.data, f"balik_reklamacia_{event.data['cislo']}"
        if d["akcia"] == "vybavena":
            await self._zmaz(tag)
        elif d["akcia"] == "pripomienka" and "reklamacia" in self.druhy:
            z = d["zostava"]
            leh = ("30-dňová lehota už prešla." if z < 0 else "Dnes končí 30-dňová lehota." if z == 0 else f"Lehota na vybavenie končí o {z} dní.")
            await self.posli(self.prijemcovia(d["majitel"]), "🛠️ Reklamácia po lehote" if z < 0 else "🛠️ Reklamácia – lehota končí",
                             f"{d['nazov']}{' → ' + d['od'] if d['od'] else ''}{' (RMA ' + d['rma'] + ')' if d['rma'] else ''} – u predajcu {d['dni']} dní. {leh}", tag)

    async def _text(self, event: Event) -> None:
        d = event.data
        if "text" in self.druhy and d.get("osoba"):
            await self.posli([d["osoba"]], f"📦 Balíky – {'zo SMS' if d['zdroj'] == 'SMS' else 'zdieľané'}", d["sprava"], "baliky_text")

    # ---------- tlačidlá v notifikácii ----------
    async def _akcia(self, event: Event) -> None:
        a = str(event.data.get("action") or "").split("|")
        if a[0] != AKCIA or len(a) < 3:
            return
        druh, cislo = a[1], a[2]
        if druh == "PREVZATY":
            self.m.prevzate(cislo)
        elif druh == "PIN" and (pin := str(event.data.get("reply_text") or "").replace(" ", "")):
            await self.m.upravit(cislo, pin=pin)
        elif druh == "ULOHA" and len(a) == 5:
            self.m.zaukolovat(cislo, a[3], self.m.meno(a[4]))
        elif druh == "PENIAZE" and len(a) == 4:
            self.m.potvrdit_peniaze(cislo, a[3])
