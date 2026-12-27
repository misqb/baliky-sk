"""HTTP cesty: obrázky balíkov, nahrávanie a PNG čiarového kódu do notifikácie."""
from __future__ import annotations

import re

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from .const import DOMAIN
from .manazer import OBR_MAX, OBR_NAZOV


class ObrazokView(HomeAssistantView):
    """Obrázok balíka (QR/screenshot) – len prihlásení (karta používa podpísanú cestu)."""
    url = "/api/baliky_sk/obrazok/{nazov}"
    name = "api:baliky_sk:obrazok"
    requires_auth = True

    async def get(self, request, nazov):
        hass = request.app["hass"]
        m = hass.data.get(DOMAIN)
        if not m or not OBR_NAZOV.match(nazov):
            raise web.HTTPNotFound()
        p = m.obr_dir / nazov
        if not await hass.async_add_executor_job(p.is_file):
            raise web.HTTPNotFound()
        return web.FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})


class KodView(HomeAssistantView):
    """PNG čiarového kódu pre obrázok v notifikácii (appka ho sťahuje bez prihlásenia; kóduje len text z URL)."""
    url = "/api/baliky_sk/kod/{text}"
    name = "api:baliky_sk:kod"
    requires_auth = False

    async def get(self, request, text):
        from . import ciarovy_kod
        text = text.removesuffix(".png")
        if not re.fullmatch(r"[A-Za-z0-9\-]{3,40}", text):
            raise web.HTTPNotFound()
        return web.Response(body=ciarovy_kod.png(text), content_type="image/png",
                            headers={"Cache-Control": "public, max-age=86400"})


class NahratView(HomeAssistantView):
    """POST telo = obrázok (image/jpeg|png|webp), DELETE = odstrániť."""
    url = "/api/baliky_sk/nahrat/{cislo}"
    name = "api:baliky_sk:nahrat"
    requires_auth = True

    async def post(self, request, cislo):
        m = request.app["hass"].data.get(DOMAIN)
        if not m:
            raise web.HTTPNotFound()
        if (request.content_length or 0) > OBR_MAX:
            raise web.HTTPRequestEntityTooLarge(max_size=OBR_MAX, actual_size=request.content_length)
        data = await request.read()  # celé telo (content.read(n) vráti len práve dostupnú časť!)
        if len(data) > OBR_MAX or not data:
            raise web.HTTPBadRequest(text="Obrázok je príliš veľký alebo prázdny")
        await m.nastav_obrazok(cislo, data)
        return self.json({"ok": True})

    async def delete(self, request, cislo):
        m = request.app["hass"].data.get(DOMAIN)
        if not m:
            raise web.HTTPNotFound()
        await m.nastav_obrazok(cislo, None)
        return self.json({"ok": True})
