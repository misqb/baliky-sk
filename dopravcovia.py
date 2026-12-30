"""Detekcia dopravcu, sťahovanie a parsovanie stavu zásielky."""
from __future__ import annotations

import html
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta

import aiohttp

from .const import DOMAIN, VERZIA

_LOGGER = logging.getLogger(__name__)
UA = f"HomeAssistant-{DOMAIN}/{VERZIA}"  # poctivá identifikácia – nevydávame sa za prehliadač
TIMEOUT = aiohttp.ClientTimeout(total=25)

RE_PACKETA = re.compile(r"\bZ\s?\d{3}\s?\d{3}\s?\d{4}\b")
RE_UPU = re.compile(r"\b[A-Z]{2}\d{9}[A-Z]{2}\b")
R_CHRONO = re.compile(r"[A-Z]{2}\d{9}J[BFSTUV]")  # Chronopost (Francúzsko); JB/JF… nie sú kódy krajín UPU


def norm_cislo(c: str) -> str:
    return re.sub(r"[\s\-]", "", str(c)).upper()


def detekuj(cislo: str) -> str:
    c = norm_cislo(cislo)
    if re.fullmatch(r"Z\d{10}", c):
        return "packeta"
    if R_CHRONO.fullmatch(c):
        return "chronopost"
    if re.fullmatch(r"[A-Z]{2}\d{9}[A-Z]{2}", c):
        return "posta"
    if re.fullmatch(r"\d{14}", c):
        return "dpd"
    if re.fullmatch(r"\d{11}", c):
        return "gls"
    if re.fullmatch(r"JJD\d{14,20}|JVGL\d{8,20}|GM\d{14,22}|00340\d{15}", c):
        return "dhl"
    if re.fullmatch(r"SK\d[A-Z0-9]{14,17}", c) and re.search(r"[A-Z]", c[2:]):  # SPS Webship štítok „SK 0ABCD 12 3456 78XYZ“
        return "sps"
    return "ine"


def link(dopravca: str, cislo: str) -> str | None:
    return {
        "packeta": f"https://tracking.packeta.com/sk/{cislo}",
        "posta": f"https://www.posta.sk/sledovanie-zasielok#parcel={cislo}",
        "sps": f"https://t-t.sps-sro.sk/index.php?lang=sk&sdg_lfdnr={cislo}",
        "dpd": f"https://tracking.dpd.de/status/sk_SK/parcel/{cislo}",
        "alza": f"https://www.alza.sk/my-account/objednavka-{cislo}.htm",
        "gls": f"https://online.gls-slovakia.sk/tt_page.php?tt_value={cislo}&lng=sk",
        "dhl": f"https://www.dhl.com/sk-sk/home/sledovanie.html?tracking-id={cislo}&submit=1",
        "chronopost": f"https://www.chronopost.fr/tracking-no-cms/suivi-page?listeNumerosLT={cislo}&langue=en",
    }.get(dopravca)


def _bez_diakritiky(t: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(ch) != "Mn"
    )


R_VYDAJ = re.compile(
    r"priprav\w* (na|k) (vyzdvihnut|vydaj|odber|prevzat)|ready for (pick|collect)"
    r"|caka na (vyzdvihnut|prevzat|vas)|ulozen\w* (na|v|do)|na vydajnom mieste"
    r"|dorucen\w* (na|do) (vydajn|odbern|z-?box|box|post|alzabox|balikobox)"
    r"|k vyzdvihnutiu|available for pick|awaiting collection|pripraven\w* v (z-?box|boxe)"
)
R_DORUC = re.compile(
    r"dorucen|bola vydan|vydan\w* (adresat|prijemc|zakaznik)|vyzdvihnut[aa]?\b|prevzat\w* (adresat|prijemc)"
    r"|delivered|picked up|collected"
)
R_KURIER = re.compile(r"doruc(uje|ovan|ovac)|kurier|out for delivery|na dorucenie|vozidl")
R_VRAT = re.compile(r"vrat|return|spat odosielatel")
R_PRIPRAV = re.compile(
    r"elektronick|informaci|udaje o zasielk|registrovan|caka na podanie|nebola podana"
    r"|label created|information received|prijat\w* objednavk"
)
R_CESTA = re.compile(r"prijat|podan|na ceste|tranzit|transit|sort|prepravn|depo|odoslan|preprav|cesta|centr|export|import|colni|customs|departed|arrived")


def klasifikuj(text: str) -> str:
    t = _bez_diakritiky(text or "")
    if not t:
        return "neznamy"
    if R_VRAT.search(t):
        return "vratene"
    if R_VYDAJ.search(t):
        return "na_vydajnom_mieste"
    if R_DORUC.search(t):
        return "dorucene"
    if R_KURIER.search(t):
        return "dorucuje_sa"
    if R_PRIPRAV.search(t):
        return "pripravuje_sa"
    if R_CESTA.search(t):
        return "na_ceste"
    return "na_ceste"


# ---------- generické hľadanie udalostí v JSON ----------
K_TEXT = ("statusText", "text", "description", "desc", "name", "title", "state", "status", "message", "event")
K_DATUM = ("date", "dateTime", "datetime", "time", "timestamp", "created", "eventDate", "occurred", "at")
K_MIESTO = ("place", "location", "post", "postOffice", "office", "branch", "city", "depot", "where")


def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        for k in ("name", "text", "title", "label", "city"):
            if isinstance(v.get(k), str):
                extra = v.get("zip") or v.get("psc") or ""
                return f"{v[k]} {extra}".strip()
        return ""
    return html.unescape(re.sub(r"<[^>]+>", " ", str(v))).strip()


def _udalost(d: dict) -> dict | None:
    text = datum = miesto = ""
    for k in K_TEXT:
        if k in d and isinstance(d[k], (str, dict)) and _txt(d[k]):
            text = _txt(d[k])
            break
    for k in K_DATUM:
        if k in d and d[k]:
            datum = str(d[k])
            break
    for k in K_MIESTO:
        if k in d and d[k]:
            miesto = _txt(d[k])
            break
    if text and datum:
        return {"datum": datum, "text": text, "miesto": miesto}
    return None


def najdi_udalosti(obj) -> list[dict]:
    """Nájde najdlhší zoznam slovníkov, ktoré vyzerajú ako udalosti (text + dátum)."""
    best: list[dict] = []

    def walk(o):
        nonlocal best
        if isinstance(o, list):
            ev = [u for u in (_udalost(x) for x in o if isinstance(x, dict)) if u]
            if len(ev) > len(best):
                best = ev
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)

    walk(obj)
    best.sort(key=lambda u: _zorad(u["datum"]))
    return best


def _zorad(d: str):
    for f in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y"):
        try:
            return datetime.strptime(d[:19].replace("Z", ""), f).isoformat()
        except ValueError:
            continue
    if re.fullmatch(r"\d{10,13}", d):
        ts = int(d) / (1000 if len(d) == 13 else 1)
        return datetime.fromtimestamp(ts).isoformat()
    return d


def _vysledok(udalosti, miesto="", ulozene_do=None, extra=None):
    posledna = udalosti[-1] if udalosti else None
    text = posledna["text"] if posledna else ""
    stav = klasifikuj(text)
    if not miesto and posledna:
        miesto = posledna.get("miesto", "")
    return {
        "stav": stav,
        "stav_text": text,
        "miesto": miesto,
        "ulozene_do": ulozene_do,
        "udalosti": [
            {"datum": _zorad(u["datum"]), "text": u["text"], "miesto": u.get("miesto", "")}
            for u in udalosti[-12:]
        ],
        **(extra or {}),
    }


# ---------- dopravcovia ----------
async def packeta(session: aiohttp.ClientSession, cislo: str) -> dict:
    async with session.post(
        f"https://tracking.packeta.com/api/getPacketById/{cislo}/sk",
        json={},
        headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=TIMEOUT,
    ) as r:
        if r.status == 404:
            return {"stav": "chyba", "stav_text": "Zásielka sa nenašla"}
        r.raise_for_status()
        data = await r.json(content_type=None)
    item = data.get("item", data) if isinstance(data, dict) else data
    udal = najdi_udalosti(item)
    miesto = ""
    if isinstance(item, dict):
        miesto = item.get("branchAddressFull") or item.get("branchName") or item.get("branchAddress") or ""
        miesto = _txt(", ".join(x.strip() for x in str(miesto).splitlines() if x.strip()))
        ulozene = item.get("storedUntil")
    else:
        ulozene = None
    res = _vysledok(udal, miesto, ulozene)
    if isinstance(item, dict):
        res["_kluce"] = sorted(item.keys())
        # text stavu má prednosť (packetStatusId sa na tracking.packeta.com nezhoduje s API – 2 = „pripravená na vyzdvihnutie“)
        stav = klasifikuj(item.get("packetStatus") or "")
        if stav not in ("na_vydajnom_mieste", "dorucuje_sa", "dorucene", "vratene"):
            stav = PACKETA_STAVY.get(str(item.get("packetStatusId", ""))) or stav
        if stav and stav != "neznamy":  # kód stavu Packety je spoľahlivejší než text poslednej udalosti („…odovzdáme kuriérovi“)
            res["stav"] = stav
            if item.get("packetStatus"):
                res["stav_text"] = _txt(item["packetStatus"])
    return res


# packetStatusId z tracking.packeta.com (1 = čakáme na odovzdanie od odosielateľa …)
PACKETA_STAVY = {
    "1": "pripravuje_sa", "2": "na_vydajnom_mieste", "3": "na_ceste", "4": "na_ceste", "5": "na_vydajnom_mieste",
    "6": "na_ceste", "7": "dorucene", "9": "vratene", "10": "vratene", "12": "na_ceste", "14": "na_ceste",
    "16": "dorucuje_sa", "17": "vratene", "31": "na_ceste",  # 31 = „Zásielka je na ceste“ (prijatá do prepravy)
}


POSTA_STAVY = {
    "retained": "na_vydajnom_mieste", "deposited": "na_vydajnom_mieste", "stored": "na_vydajnom_mieste",
    "delivered": "dorucene", "returned": "vratene", "returning": "vratene",
    "delivering": "dorucuje_sa", "out_for_delivery": "dorucuje_sa", "in_delivery": "dorucuje_sa",
    "transit": "na_ceste", "in_transit": "na_ceste", "posted": "na_ceste", "accepted": "na_ceste",
}


def _posta_miesto(on):
    if not isinstance(on, dict):
        return "", None
    nazov = on.get("dname") or on.get("rname") or on.get("name") or ""
    ulica = on.get("street") or ""
    mesto = " ".join(x for x in (on.get("zip"), on.get("city")) if x)
    if mesto and on.get("city", "") not in nazov:
        nazov = f"{on.get('city')} – {nazov}"
    full = ", ".join(x for x in (nazov, ulica) if x)
    gps = on.get("gps")
    return full, (gps if isinstance(gps, list) and len(gps) == 2 else None)


async def posta(session: aiohttp.ClientSession, cislo: str) -> dict:
    async with session.get(
        "https://api.posta.sk/private/web/track",
        params={"q": cislo},
        headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=TIMEOUT,
    ) as r:
        r.raise_for_status()
        data = await r.json(content_type=None)
    parcels = data.get("parcels") if isinstance(data, dict) else None
    if not parcels:
        return {"stav": "chyba", "stav_text": "Zásielka sa nenašla"}
    p = parcels[0]
    udal = []
    for e in sorted(p.get("events") or [], key=lambda e: e.get("at") or 0):
        desc = e.get("desc") or {}
        miesto, _ = _posta_miesto(e.get("on"))
        udal.append({
            "datum": datetime.fromtimestamp((e.get("at") or 0) / 1000).isoformat(timespec="seconds"),
            "text": desc.get("sk") or desc.get("en") or e.get("type", ""),
            "miesto": miesto,
        })
    st = p.get("state") or {}
    miesto, gps = _posta_miesto(st.get("on"))
    posledny = udal[-1]["text"] if udal else ""
    stav = POSTA_STAVY.get(str(st.get("state", "")).lower()) or klasifikuj(posledny)
    ulozene = None
    if isinstance(st.get("till"), int):
        ulozene = datetime.fromtimestamp(st["till"] * 86400).date().isoformat()
    ocak = ""  # estd = odhad doručenia v dňoch od 1970-01-01
    if isinstance(st.get("estd"), int) and stav not in ("dorucene", "vratene", "na_vydajnom_mieste"):
        ocak = (date(1970, 1, 1) + timedelta(days=st["estd"])).isoformat()
    if not miesto:
        for e in sorted(p.get("events") or [], key=lambda e: e.get("at") or 0, reverse=True):
            m2, g2 = _posta_miesto(e.get("on"))
            if m2:
                miesto, gps = m2, g2
                break
    return {
        "stav": stav, "stav_text": posledny, "miesto": miesto if stav in ("na_vydajnom_mieste", "dorucuje_sa") else (miesto if stav != "dorucene" else ""),
        "gps": gps, "ulozene_do": ulozene, "ocakavane": ocak, "udalosti": udal[-12:], "_kluce": [f"state={st.get('state')}"],
    }


async def sps(session: aiohttp.ClientSession, cislo: str) -> dict:
    alnum = norm_cislo(cislo)
    c = alnum if re.fullmatch(r"SK\d[A-Z0-9]{14,17}", alnum) else re.sub(r"\D", "", cislo)  # Webship číslo ide celé
    params = {"cmd": "SDG_SEARCH", "sprache": "sk", "sdg_landnr": "", "sdg_mandnr": "", "sdg_lfdnr": c}
    if len(c) >= 12 and c.isdigit():
        params.update(sdg_landnr=c[:3], sdg_mandnr=c[3:6], sdg_lfdnr=c[6:])
    async with session.get(
        "https://t-t.sps-sro.sk/result.php", params=params, headers={"User-Agent": UA}, timeout=TIMEOUT
    ) as r:
        r.raise_for_status()
        t = await r.text(errors="replace")
    if "nenajdene" in _bez_diakritiky(t):
        return {"stav": "chyba", "stav_text": "Zásielka sa nenašla"}
    udal = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S | re.I):
        cells = [_txt(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        cells = [x for x in cells if x]
        if len(cells) >= 2 and re.match(r"\d{1,2}\.\d{1,2}\.\d{4}", cells[0]):
            datum = cells[0] + (" " + cells[1] if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", cells[1]) else "")
            rest = cells[2:] if " " in datum else cells[1:]
            udal.append({"datum": datum, "text": rest[0] if rest else "", "miesto": rest[1] if len(rest) > 1 else ""})  # stĺpce: Stav, Stredisko
    udal.sort(key=lambda u: _zorad(u["datum"]))
    return _vysledok(udal)


GLS_KODY = {
    "51": "pripravuje_sa",
    "86": "na_ceste",  # vyzdvihnutie od odosielateľa
    "01": "na_ceste", "02": "na_ceste", "03": "na_ceste", "06": "na_ceste",
    "04": "dorucuje_sa", "32": "dorucuje_sa",
    "54": "na_vydajnom_mieste", "55": "na_vydajnom_mieste", "58": "na_vydajnom_mieste",  # 55 = doručené DO ParcelShopu
    "05": "dorucene", "56": "dorucene",
    "23": "vratene", "40": "vratene",
}


async def gls(session: aiohttp.ClientSession, cislo: str) -> dict:
    async with session.get(
        "https://online.gls-slovakia.sk/tt_page.php",
        params={"tt_value": cislo, "lng": "sk"},
        headers={"User-Agent": UA},
        timeout=TIMEOUT,
    ) as r:
        r.raise_for_status()
        t = await r.text(errors="replace")
    riadky = []
    for kus in t.split('<tr class="colored_')[1:]:
        m = re.match(r'\d"><td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td>(.*)', kus, re.S)
        if m:
            riadky.append(m.groups())
    if not riadky:
        return {"stav": "chyba", "stav_text": "Zásielka sa nenašla"}
    udal = []
    for datum, udalost, depo, info in riadky:
        kod, _, popis = udalost.strip().partition("-")
        depo = re.sub(r"^\d+\s*", "", depo.strip())
        udal.append({"datum": datum.strip(), "text": html.unescape(popis.strip() or udalost.strip()),
                     "miesto": "" if depo == "Slovakia" else depo, "_kod": kod.strip(), "_info": info})
    udal.sort(key=lambda u: _zorad(u["datum"]))
    posl = udal[-1]
    stav = GLS_KODY.get(posl["_kod"]) or klasifikuj(posl["text"]) or "na_ceste"
    text = {"54": "Uložená v GLS boxe", "55": "Uložená v GLS ParcelShope", "58": "Uložená v GLS ParcelShope", "04": "Kuriér ju vezie"}.get(posl["_kod"], posl["text"])
    miesto, gps = posl["miesto"], None
    info = posl["_info"]
    g = re.search(r"maps\.google\.com/\?q=([\d.\-]+),([\d.\-]+)", info)
    if g:
        bunky = [_txt(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", info, re.S)]
        hodn = {bunky[i].rstrip(":"): bunky[i + 1] for i in range(len(bunky) - 1)}
        ulica, psc, mesto = hodn.get("Ulica, číslo domu", ""), hodn.get("PSČ", ""), hodn.get("Mesto", "")
        druh = "GLS box" if "LOCKER" in info.upper() else "GLS ParcelShop"
        miesto = ", ".join(x for x in (f"{druh} {mesto}".strip(), ulica) if x)
        gps = [float(g.group(1)), float(g.group(2))]
    for u in udal:
        u.pop("_kod", None); u.pop("_info", None)
    return {
        "stav": stav, "stav_text": text, "miesto": "" if stav == "dorucene" else miesto,
        "gps": gps, "ulozene_do": None,
        "udalosti": [{"datum": _zorad(u["datum"]), "text": u["text"], "miesto": u["miesto"]} for u in udal[-12:]],
    }


# ---------- DHL – oficiálne Shipment Tracking (Unified) API, kľúč z developer.dhl.com ----------
DHL_KLUC = ""          # nastavuje __init__ z možností integrácie
DHL_CACHE: dict = {}   # cislo -> (čas, výsledok); free tarif = 250 dopytov/deň
DHL_STAVY = {"pre-transit": "pripravuje_sa", "transit": "na_ceste", "delivered": "dorucene"}


async def dhl(session: aiohttp.ClientSession, cislo: str) -> dict:
    import time
    if not DHL_KLUC:
        return {"stav": "chyba", "stav_text": "Chýba DHL API kľúč (Balíky → Konfigurovať)"}
    cache = DHL_CACHE.get(cislo)
    if cache and time.time() - cache[0] < 55 * 60:
        return dict(cache[1])
    async with session.get(
        "https://api-eu.dhl.com/track/shipments",
        params={"trackingNumber": cislo, "language": "sk"},
        headers={"DHL-API-Key": DHL_KLUC, "Accept": "application/json", "User-Agent": UA},
        timeout=TIMEOUT,
    ) as r:
        if r.status == 404:
            res = {"stav": "chyba", "stav_text": "Zásielka sa nenašla"}
            DHL_CACHE[cislo] = (time.time(), res)
            return dict(res)
        if r.status in (401, 403):
            raise RuntimeError(f"DHL API kľúč odmietnutý ({r.status})")
        r.raise_for_status()
        data = await r.json(content_type=None)
    sh = (data.get("shipments") or [{}])[0]

    def miesto(x):
        a = ((x or {}).get("location") or {}).get("address") or {}
        return ", ".join(v for v in (a.get("addressLocality"), a.get("countryCode")) if v and v != "SK")

    udal = [{"datum": e.get("timestamp", ""), "text": e.get("description") or e.get("status") or "", "miesto": miesto(e)}
            for e in sh.get("events") or []]
    udal.sort(key=lambda u: _zorad(u["datum"]))
    st = sh.get("status") or {}
    text = st.get("description") or st.get("status") or (udal[-1]["text"] if udal else "")
    stav = klasifikuj(text) if st.get("statusCode") in ("transit", "failure", None) else None
    stav = stav or DHL_STAVY.get(st.get("statusCode")) or klasifikuj(text) or "na_ceste"
    res = {
        "stav": stav, "stav_text": text, "miesto": "" if stav == "dorucene" else miesto(st),
        "ulozene_do": None, "ocakavane": (sh.get("estimatedTimeOfDelivery") or "")[:10],
        "od": ((sh.get("details") or {}).get("sender") or {}).get("name", ""),
        "udalosti": [{"datum": _zorad(u["datum"]), "text": u["text"], "miesto": u["miesto"]} for u in udal[-12:]],
        "_kluce": [f"statusCode={st.get('statusCode')}", f"service={sh.get('service')}"],
    }
    DHL_CACHE[cislo] = (time.time(), res)
    return dict(res)


# ---------- Lidl e-shop – stav zásielky z ich stránky sledovania (číslo objednávky + číslo zásielky) ----------
R_LIDL_TRACK = re.compile(r"lidl\.sk/css/manage-order/tracking/(\d{6,})/([A-Za-z0-9]+)")
LIDL_UDALOSTI = {
    "SHIPMENT_CREATED": ("pripravuje_sa", "Zásielka vytvorená"),
    "DATA_TRANSFERED_TO_CARRIER": ("pripravuje_sa", "Údaje odovzdané dopravcovi"),
    "FIRST_HUB_SCAN": ("na_ceste", "V triediacom centre dopravcu"),
    "SECOND_HUB_SCAN": ("na_ceste", "V doručovacom depe"),
    "ON_ROAD": ("dorucuje_sa", "Kuriér zásielku vezie"),
    "SUCCESSFUL_DELIVERY": ("dorucene", "Doručené"),
    "SUCCESSFUL_DELIVERY_STEP": ("dorucene", "Doručené"),
    "SUCCESSFUL_DELIVERY_POSTPONED": ("na_ceste", "Doručenie odložené"),
    "UNSUCCESSFUL_DELIVERY": ("na_ceste", "Nepodarilo sa doručiť"),
    "CUSTOMER_INTERVENTION": ("na_ceste", "Zmena doručenia"),
    "PARCEL_STOPPED": ("na_ceste", "Zásielka zastavená"),
    "CARRIER_DELAY_CASES": ("na_ceste", "Meškanie u dopravcu"),
    "GENERAL_DELAY_CASES": ("na_ceste", "Meškanie"),
    "DAMAGED": ("na_ceste", "Zásielka poškodená"),
    "LOST_BY_CARRIER": ("chyba", "Dopravca zásielku stratil"),
    "SYSTEM_RETURN": ("vratene", "Vracia sa"),
    "RETURN_WAREHOUSE_SCAN": ("vratene", "Vrátená do skladu"),
}


def lidl_link(obj: str, cislo: str) -> str:
    return f"https://www.lidl.sk/css/manage-order/tracking/{obj}/{cislo}"


async def lidl(session: aiohttp.ClientSession, obj: str, cislo: str) -> dict:
    async with session.get(
        f"https://www.lidl.sk/css-orders-api/parcel-tracking/tracking/{obj}/{cislo}",
        headers={"User-Agent": UA, "Accept": "application/json", "Accept-Language": "sk-SK", "Referer": lidl_link(obj, cislo)},
        timeout=TIMEOUT,
    ) as r:
        if r.status == 404:
            return {"stav": "chyba", "stav_text": "Lidl zásielku nenašiel"}
        r.raise_for_status()
        data = await r.json(content_type=None)
    udal = [e for e in data.get("events") or [] if e.get("event") in LIDL_UDALOSTI]
    udal.sort(key=lambda e: e.get("time", ""))
    # rovnaké udalosti po sebe (Lidl ich opakuje) zlúč
    cist = [e for i, e in enumerate(udal) if not i or (e["event"], e.get("time")) != (udal[i - 1]["event"], udal[i - 1].get("time"))]
    if not cist:
        return {"stav": "pripravuje_sa", "stav_text": "Lidl zatiaľ nemá údaje o zásielke", "ocakavane": data.get("deliveryDate") or ""}
    stav, text = LIDL_UDALOSTI[cist[-1]["event"]]
    return {
        "stav": stav, "stav_text": text, "miesto": "", "ulozene_do": None,
        # kuriér už vezie => doručenie dnes (deliveryDate od Lidla býva koniec okna, napr. o 3 dni neskôr)
        "ocakavane": cist[-1].get("time", "")[:10] if stav == "dorucuje_sa" else (data.get("deliveryDate") or ""),
        "udalosti": [{"datum": _zorad(e.get("time", "")), "text": LIDL_UDALOSTI[e["event"]][1], "miesto": ""} for e in cist[-12:]],
        "_kluce": [f"lidl={cist[-1]['event']}"],
    }


# Chronopost – verejná služba TrackingServiceWS (bez kľúča); texty anglicky → stav + slovenský text
CHRONO_STAVY = [
    (r"return", "vratene", "Zásielka sa vracia odosielateľovi"),
    (r"(not|unable|could ?n.t|failed|unsuccessful|absen)[^.]*(deliver|recipient)|(deliver\w*|recipient)[^.]*(not possible|failed|unsuccessful|absen|refus)", "na_ceste", "Doručenie sa nepodarilo"),
    (r"available|awaiting (collection|pick)|ready (for|to be)|(at|to|in) (the |a )?(pick-?up|relay|parcel ?shop|collection)", "na_vydajnom_mieste", "Pripravená na vyzdvihnutie"),
    (r"(in|out|under|process of|loaded)\b[^.]{0,25}\bdelivery\b|being delivered|delivery in progress|on delivery", "dorucuje_sa", "Kuriér zásielku doručuje"),
    (r"\bdelivered\b|collected by (the )?(recipient|customer)", "dorucene", "Doručená"),
    (r"in preparation|to be shipped|label|announced|notified", "pripravuje_sa", "Odosielateľ zásielku pripravuje"),
    (r"sorting[^.]*departure", "na_ceste", "Triedenie v odosielacom depe"),
    (r"sorting[^.]*(arrival|delivery|destination)", "na_ceste", "Triedenie v cieľovom depe"),
    (r"customs", "na_ceste", "Colné konanie"),
    (r"linehaul", "na_ceste", "Na ceste medzi depami"),
    (r"in transit", "na_ceste", "Zásielka je na ceste"),
]


def chronopost_stav(text: str) -> tuple[str, str]:
    t = (text or "").lower()
    if re.search(r"depot|hub|agency", t) and "sorting" in t:  # „Sorting done at delivery depot“ nie je doručovanie
        return "na_ceste", "Triedenie v odosielacom depe" if "departure" in t else "Triedenie v cieľovom depe"
    for rx, stav, sk in CHRONO_STAVY:
        if re.search(rx, t):
            return stav, sk
    return "na_ceste", text or "Zásielka je na ceste"


def chronopost_xml(xml: str) -> dict:
    import xml.etree.ElementTree as ET
    koren = ET.fromstring(xml)

    def h(e, k):
        return (e.findtext(k) or "").strip()

    if (koren.findtext(".//errorCode") or "0").strip() != "0":
        return {"stav": "chyba", "stav_text": "Zásielka sa nenašla"}
    udal, partner = [], ""
    for e in koren.iter("events"):
        stav, sk = chronopost_stav(h(e, "eventLabel"))
        m = re.sub(r"\s*CHRONOPOST\s*", " ", h(e, "officeLabel"), flags=re.I).strip()
        if m.lower() in ("web services", "networks"):  # systém, nie miesto
            m = ""
        for i in e.iter("infoCompList"):
            if h(i, "name").lower() == "partner number":
                c = re.search(r"\d{14}", h(i, "value"))  # číslo DPD, ktorá zásielku na Slovensku doručuje
                partner = c.group(0) if c else partner
        udal.append({"datum": _zorad(h(e, "eventDate")), "text": sk, "miesto": m.title() if m.isupper() else m, "_s": stav})
    udal.sort(key=lambda u: u["datum"])
    if not udal:
        return {"stav": "neznamy", "stav_text": "Chronopost zatiaľ nemá údaje"}
    p = udal[-1]
    res = {"stav": p["_s"], "stav_text": p["text"], "miesto": "" if p["_s"] == "dorucene" else p["miesto"], "ulozene_do": None,
           "udalosti": [{k: v for k, v in u.items() if k != "_s"} for u in udal[-12:]]}
    if partner:
        res["partner"] = partner
    return res


async def chronopost(session: aiohttp.ClientSession, cislo: str) -> dict:
    async with session.get(
        "https://ws.chronopost.fr/tracking-cxf/TrackingServiceWS/trackSkybillV2",
        params={"language": "en_GB", "skybillNumber": cislo}, headers={"User-Agent": UA}, timeout=TIMEOUT,
    ) as r:
        r.raise_for_status()
        return chronopost_xml(await r.text())


FETCH = {"packeta": packeta, "posta": posta, "sps": sps, "gls": gls, "dhl": dhl, "chronopost": chronopost}


# ---------- e-mail / SMS ----------
KONTEXT = {
    "dpd": (re.compile(r"\b\d{14}\b"), "dpd"),
    "gls": (re.compile(r"\b\d{10,11}\b"), "gls"),
    "sps": (re.compile(r"\b(?:\d{3}-?\d{3}-?\d{6,8}|SK ?\d[A-Z]{3,5}(?: ?\d){6,10} ?[A-Z0-9]{2,5})\b"), "sps"),
    "dhl": (re.compile(r"\b(?:JJD\d{14,20}|JVGL\d{8,20}|GM\d{14,22}|[1-9]\d{9}|\d{12}|\d{20})\b"), "dhl"),
}
# číslo hneď za slovom zásielka/balík/... (SMS bez názvu dopravcu pri čísle)
R_PO_SLOVE = re.compile(
    r"(?:zasielk\w*|zasilk\w*|balik\w*|balic\w*|parcel|shipment|package|cislo\s+zasielky|podacie\s+cislo)"
    r"\s*(?:c\.|cislo|no\.?|nr\.?|#)?\s*[:.]?\s*[*_\"'„“]*\s*([A-Z0-9](?:[A-Z0-9]|[ \-](?=[A-Z0-9])){7,24})",
    re.I,
)


# odkazy na sledovanie v e-mailoch e-shopov (číslo je často len v odkaze, Packeta aj bez „Z“)
R_LINKY = [
    (re.compile(r"tracking\.packeta\.com/[^\s<>\"']*?(?:[?&]id=|/)(Z?\d{10})\b", re.I), "packeta"),
    (re.compile(r"(?:zasilkovna\.cz|zasielkovna\.sk|packeta\.\w+)/[^\s<>\"']*?(?:[?&](?:id|number|barcode)=|/)(Z?\d{10})\b", re.I), "packeta"),
    (re.compile(r"gls[\w.-]*\.\w+/[^\s<>\"']*?(?:tt_value|match|parcelNo|parcelnumber)=(\d{10,12})\b", re.I), "gls"),
    (re.compile(r"dpd[\w.-]*\.\w+/[^\s<>\"']*?(?:parcelNumber=|parcels?/|query=|pknr=)(\d{14})\b", re.I), "dpd"),
    (re.compile(r"posta\.sk/[^\s<>\"']*?([A-Z]{2}\d{9}[A-Z]{2})\b", re.I), "posta"),
    (re.compile(r"chronopost\.\w+/[^\s<>\"']*?(?:listeNumeros\w*|skybillNumber|LT)=([A-Z]{2}\d{9}[A-Z]{2})\b", re.I), "chronopost"),
    (re.compile(r"dhl\.\w+/[^\s<>\"']*?(?:tracking-id|AWB|piececode|idc|id)=([A-Z0-9]{10,22})\b", re.I), "dhl"),
]


def cisla_z_linkov(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for rx, dop in R_LINKY:
        for m in rx.finditer(text or ""):
            c = norm_cislo(m.group(1))
            if dop == "packeta" and re.fullmatch(r"\d{10}", c):
                c = "Z" + c
            out.setdefault(c, dop)
    return out


def cisla_z_textu(text: str) -> list[tuple[str, str]]:
    """Vráti [(cislo, dopravca)] nájdené v texte e-mailu / SMS."""
    text = text or ""
    out: dict[str, str] = cisla_z_linkov(text)
    for m in RE_PACKETA.findall(text):
        out[norm_cislo(m)] = "packeta"
    for m in RE_UPU.findall(text):
        c = norm_cislo(m)
        out[c] = "chronopost" if R_CHRONO.fullmatch(c) or out.get(c) == "chronopost" else "posta"
    low = _bez_diakritiky(text)
    for kluc, (rx, dop) in KONTEXT.items():
        if re.search(rf"\b{kluc}\b", low):
            for m in rx.findall(text):
                okolie = low[max(0, low.find(m) - 200): low.find(m) + 50]
                if kluc in ("dhl", "gls") and not re.search(rf"\b{kluc}\b", okolie):
                    continue  # „DHL“ len v zozname možností dopravy, nie pri tomto čísle
                if re.search(r"zasielk|zasilk|balik|sledovan|tracking|parcel|cislo", okolie):
                    out.setdefault(norm_cislo(m), dop)
    napoveda = napoveda_dopravcu(text)
    for m in R_PO_SLOVE.finditer(low):
        kand = norm_cislo(m.group(1))
        kand = re.sub(r"[A-Z]+$", "", kand) if not RE_UPU.fullmatch(kand) else kand
        if not re.search(r"\d{6}", kand) or any(kand in c or c in kand for c in out):
            continue
        dop = detekuj(kand)
        if dop == "ine" and re.search(r"[A-Z]{5,}", kand):
            continue  # zlepené slová („DHLEXPRESSCISLO123…“), nie číslo zásielky
        if dop == "ine" and napoveda and not (napoveda in ("dhl", "gls") and (not re.search(rf"\b{napoveda}\b", low[max(0, m.start() - 200): m.end() + 50])
                                                                             or re.fullmatch(r"0\d{9}", kand))):
            dop = napoveda
        if dop == "packeta" and re.fullmatch(r"\d{10}", kand):
            kand = "Z" + kand  # Packeta: čiarový kód bez „Z“ (niektoré e-shopy)
            if kand in out:
                continue
        if dop != "ine" or len(kand) >= 10:
            out[kand] = dop
    return list(out.items())


# slovo, za ktorým nasleduje PIN / kód na vyzdvihnutie (text bez diakritiky, malými)
R_PIN_KLUC = re.compile(
    r"\bpin\b(?:\s*kod)?"
    r"|(?:autorizacn\w*|vydajn\w*|vydejn\w*|pristupov\w*|odbern\w*|overovac\w*|bezpecnostn\w*|jednorazov\w*|otvarac\w*|oteviraci\w*)\s+kod"
    r"|kod\s+(?:\w+\s+){0,2}?(?:vyzdvihnut|vyzvednut|otvoren|otevren|prevzat|vyber|vydaj|odomknut|schrank|boxu?|z-?boxu?)\w*"
    r"|\bkod\b(?=\s*(?:je|:|=|-))"
    r"|\bheslo\b(?:\s+(?:na|pre|pro|k)\s+\w+)?"
    r"|pick-?up\s+code|collection\s+code|unlock\s+code|\bcode\b(?=\s*(?:is|:))"
)
R_PIN_HODN = re.compile(r"\b(\d{3,4}[ \-]\d{3,4}|\d{4,8}|(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{4,10})\b")


# odkaz je /<číslo>/<heslo>/<kód Z-BOXu> alebo len /<číslo>/<heslo> (zdieľanie na výdajné miesto)
R_PACKETA_DELEG = re.compile(r"https?://(?:www\.)?packeta\.\w+/app/delegate/\w+/(\d{10})/([A-Za-z0-9]+)(?:/(\d{4,8}))?[^\s.,)]*")


def packeta_delegovanie(text: str) -> dict | None:
    """Zdieľaná zásielka Packeta: „…zdieľal zásielku Z 123 4567 890 … heslom AB1CD … kód 123456 … /app/delegate/sk/<číslo>/<heslo>/<kód>“."""
    m = R_PACKETA_DELEG.search(text or "")
    if not m:
        return None
    return {"cislo": "Z" + m.group(1), "heslo": m.group(2).upper(), "kod": m.group(3) or "", "odkaz": m.group(0).rstrip(".,)")}


# kódy, ktoré nie sú na vyzdvihnutie: aktivácia appky, registrácia, overenie, prihlásenie, platba
R_NIE_PIN = re.compile(r"\b(?:aktivacn|registracn|registraci|verifikacn|activation|verification|registration)\w*"
                       r"|\b(?:kod|pin|heslo|code)\w*\s+(?:pre|na|k|for)\s+(?:\w+\s+)?(?:prihlas|platb|overen|login|payment)\w*")
R_O_BALIKU = re.compile(r"zasielk|zasilk|balik|balic|vyzdvih|vyzvedn|doruc|kurier|objednavk|\bbox|parcel|package|shipment|pick-?up")


def o_baliku(text: str) -> bool:
    """Týka sa správa balíka? (SMS bez čísla zásielky aj bez mena dopravcu môže byť hocičo – banka, prihlásenie…)"""
    return bool(napoveda_dopravcu(text) or R_O_BALIKU.search(_bez_diakritiky(text or "")))


def pin_z_textu(text: str, vynechat=()) -> str:
    low = _bez_diakritiky(text or "")
    vynechat = {norm_cislo(c) for c in vynechat}
    for k in R_PIN_KLUC.finditer(low):
        if re.search(r"(zlav\w*|promo\w*|kupon\w*|discount|voucher\w*|darcek\w*|overovac\w*\s+kod\s+pre\s+prihlas)\s*$", low[max(0, k.start() - 25):k.start()]):
            continue
        if R_NIE_PIN.search(low[max(0, k.start() - 40): k.end() + 60]):
            continue
        okno = low[k.end(): k.end() + 60]
        for v in R_PIN_HODN.finditer(okno):
            hodn = v.group(1)
            pred, po = okno[:v.start()], okno[v.end(): v.end() + 3]
            if re.search(r"[.!?]\s", pred):  # PIN musí byť v tej istej vete
                break
            if re.match(r"\s?[.:/]\s?\d", po) or re.match(r"\s?(?:€|eur|kc|ks|kg|x)\b", po):
                continue  # dátum / čas / suma
            cist = re.sub(r"[ \-]", "", hodn)
            if not cist.isdigit() and not re.search(r"(?:[:=]|\bje|\bis)\s*[*_\"'„“]*\s*$", pred):
                continue  # písmenkové heslo len za dvojbodkou ("heslo: AB12CD")
            if any(cist.upper() in c for c in vynechat):
                continue
            return re.sub(r"[ \-]", "", hodn).upper()
    return ""


R_DATUM = r"(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}))?"
R_EXP = re.compile(
    r"\b(?:exspir\w*|expir\w*|ulozen\w*\s+(?:je\s+)?do|ulozen\w*\s+(?:je\s+)?(?:\w+\s+){0,3}?do|vyzdvihn\w*|vyzvedn\w*"
    r"|k\s+dispozici\w*\s+do|caka\s+(?:\w+\s+){0,6}?do|ceka\s+(?:\w+\s+){0,6}?do|do\s+dna|lehot\w*|najneskor\w*|nejpozdeji"
    r"|until|by)\D{0,25}?" + R_DATUM
)


def datum_z_textu(text: str) -> str:
    low = _bez_diakritiky(text or "")
    m = R_EXP.search(low)
    if not m:  # všeobecné "do 7.12." – nie výmena darčeka, reklamácia, akcia a pod.
        m = next((x for x in re.finditer(r"\bdo\s+(?:\w+\s+)?" + R_DATUM, low)
                  if not re.search(r"vymen|darcek|reklamac|vraten|odstupen|zlav|akci|kupon|plati[t ]|garanc", low[max(0, x.start() - 80):x.start()])), None)
    if not m:
        return ""
    d, mes, rok = int(m.group(1)), int(m.group(2)), m.group(3)
    dnes = datetime.now().date()
    try:
        if rok:
            return datetime(int(rok), mes, d).date().isoformat()
        dat = datetime(dnes.year, mes, d).date()
        if (dnes - dat).days > 60:  # "do 3.1." v decembri = budúci rok
            dat = dat.replace(year=dnes.year + 1)
        return dat.isoformat()
    except ValueError:
        return ""


R_ULOZENIE = re.compile(r"box|vydajn|vydejn|odbern|ulozen|vyzdvihn|vyzvedn|pickup|parcel ?shop|balikomat|pobock|na post|caka na v|k dispozic|lehot|exspir|expir")
R_DORUC_DATUM = re.compile(
    r"\b(?:dorucime|dorucim|doruci\w*|bude\w*\s+(?:\w+\s+){0,2}?doruc\w*|dorucen\w*\s+bude|planovan\w*|predpoklad\w*|ocakavan\w*|termin\w*\s+dorucen\w*"
    r"|delivery\s+(?:date|on)|expected)\D{0,30}?" + R_DATUM)


def _datum(m) -> str:
    d, mes, rok = int(m.group(1)), int(m.group(2)), m.group(3)
    dnes = datetime.now().date()
    try:
        if rok:
            return datetime(int(rok), mes, d).date().isoformat()
        dat = datetime(dnes.year, mes, d).date()
        if (dnes - dat).days > 60:
            dat = dat.replace(year=dnes.year + 1)
        return dat.isoformat()
    except ValueError:
        return ""


MESIACE = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
           "okt": 10, "oct": 10, "nov": 11, "dec": 12}
R_ODHAD_MES = re.compile(
    r"(?:odhadovan\w*|predpokladan\w*|ocakavan\w*|estimated)\s+(?:dorucen\w*|delivery)\s*(?:do|by)?\s*:?\s*"
    r"(?:[a-z]{2,3}\.?,?\s+)?(\d{1,2})\.?\s+(" + "|".join(MESIACE) + r")[a-z]*\b")


R_DORUC_ISO = re.compile(r"\bdoruc\w*\D{0,30}?\b(20\d\d)-(\d{2})-(\d{2})\b")  # myDPD: „doručená RRRR-MM-DD“


def datum_z_textu_typ(text: str) -> tuple[str, str]:
    """(dátum, 'lehota' | 'dorucenie'). Lehota len ak text hovorí o uložení/vyzdvihnutí, inak predpokladané doručenie."""
    low = _bez_diakritiky(text or "")
    m = R_ODHAD_MES.search(low)  # Allegro: „Odhadované doručenie do: st 09 dec“
    if m:
        dnes = datetime.now().date()
        try:
            dat = datetime(dnes.year, MESIACE[m.group(2)], int(m.group(1))).date()
            if (dnes - dat).days > 60:
                dat = dat.replace(year=dnes.year + 1)
            return dat.isoformat(), "dorucenie"
        except ValueError:
            pass
    m = R_DORUC_ISO.search(low)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat(), "dorucenie"
        except ValueError:
            pass
    m = R_DORUC_DATUM.search(low)
    if m and not R_EXP.search(low):
        return _datum(m), "dorucenie"
    d = datum_z_textu(text)
    if not d:
        return "", ""
    if R_EXP.search(low) or R_ULOZENIE.search(low):
        return d, "lehota"
    return d, "dorucenie"


R_OKNO = re.compile(r"(\d{1,2})[:.](\d{2})\s*(?:-|–|—|az|do)\s*(\d{1,2})[:.](\d{2})")


R_MIESTO_VYDAJA = re.compile(
    r"(?:adresa\s+(?:samoobsluzneho\s+boxu|odberneho\s+miesta|vydajneho\s+miesta|parcel ?shopu?|boxu|pobocky)[^\n:]*|"
    r"(?:parcel ?shop\w*|odbern\w+\s+miest\w*|vydajn\w+\s+miest\w*|box\w*)\s+na\s+adrese)\s*:?[ \t]*\n")


def miesto_vydaja(text: str) -> str:
    """Adresa výdajného miesta / boxu z e-mailu (DPD „Adresa samoobslužného boxu…:“, GLS „…Parcelshopu na adrese:“)."""
    import html as _html
    import unicodedata as _ud
    plain = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li|h\d)>", "\n", text or "")
    plain = _html.unescape(re.sub(r"<[^>]+>", " ", plain)).replace("\r", "")
    # bez diakritiky so zachovanou dĺžkou (pozície platia aj pre pôvodný text)
    for k, v in tabulka_z_textu(plain).items():
        if re.search(r"vydajn\w*\s+miest|odbern\w*\s+miest|parcel ?shop|balikomat|\bbox", k):
            return v[:120]
    # appka Alza: „Do Alzaboxu Mesto - Ulica (Obchod).“ + „uložený v nižšej schránke (50 cm nad zemou)“, „rozdelený do 3 balíkov“
    ma = re.search(r"(?i)\b(?:do|v|z)\s+alza\s?boxu?\s+(.+?)(?:\.\s|\.?$|\n)", plain, re.M)
    if ma:
        casti = ["AlzaBox " + ma.group(1).strip(" .,")]
        if ms := re.search(r"(?i)\b(?:v|do)\s+(\w+\s+schránk\w*(?:\s*\([^)]{1,40}\))?)", plain):
            casti.append("uložené v " + ms.group(1))
        if mb := re.search(r"(?i)rozdelen\w*\s+do\s+(\d+)\s+bal", plain):
            casti.append(f"{mb.group(1)} balíky")
        return " · ".join(casti)[:160]
    m = R_MIESTO_VYDAJA.search("".join(_ud.normalize("NFD", c)[0] for c in plain).lower())
    if not m:
        return ""
    riadky = []
    for r in plain[m.end():].splitlines():
        r = r.strip(" *\t,")
        if not r:
            if riadky:
                break
            continue
        if ":" in r or re.search(r"otvar|mape|map\b|\(", _bez_diakritiky(r)) or len(riadky) >= 4:
            break
        riadky.append(re.sub(r"\s*\.\s*$", "", r))
    return ", ".join(riadky)[:120]


def stav_z_textu(text: str) -> tuple[str, str] | None:
    """Stav z oznámenia dopravcu (appka / SMS / e-mail) – len keď je jasný; None = text o stave nič nehovorí."""
    t = _bez_diakritiky(text or "")
    if not t.strip():
        return None
    # ponuky presmerovania („Doručenie do odberného miesta Pickup“, „Presmerujte si zásielku do boxu…“) nie sú stav
    t = "\n".join(r for r in t.splitlines()
                  if not re.search(r"presmer|zmenit\s+(?:datum|adresu)|odmietnut|moznost\w*\s+na|redirect|change\s+(?:date|address)", r))
    t = re.sub(r"dorucenie\s+do\s+odberneho\s+miesta\s+pickup", " ", t)
    okno = R_OKNO.search(t)
    okno_txt = f"{int(okno.group(1))}:{okno.group(2)}–{int(okno.group(3))}:{okno.group(4)}" if okno else ""
    if re.search(r"\bzajtra\b|tomorrow", t):
        den = "zajtra"
    elif re.search(r"\bdnes\b|today", t):
        den = "dnes"
    else:  # len dátum pri slove doručenie (nie dátum preposlania e-mailu a pod.)
        md = R_DORUC_DATUM.search(t)
        dd = _datum(md) if md else ""
        den = f"{int(dd[8:10])}.{int(dd[5:7])}." if dd else ""
    if re.search(r"\bdnes\b\s+(?:\w+\s+){0,3}doruc|doruc\w*\s+(?:\w+\s+){0,3}\bdnes\b", t) and not re.search(r"\b(?:bol|bola|bolo)\s+(?:uspesne\s+)?dorucen", t):
        return "dorucuje_sa", " ".join(x for x in ("Doručenie", "dnes", okno_txt) if x)
    # podmienené vety („v prípade nevyzdvihnutia … bude vrátená odosielateľovi“) nie sú stav
    t_vrat = "\n".join(r for r in re.split(r"\n|(?<=[.!?])\s+", t) if not re.search(r"nevyzdvihn|neprevzat|v\s+pripade|\bak\b|\bpokial\b|\binak\b|if\s+not|in\s+case|otherwise|bude\s+vraten|budu\s+vraten", r))
    if re.search(r"vra(?:t|c)\w*\s+(?:sa\s+)?(?:spat\s+)?(?:spat|odosielatel)|return\w*\s+to\s+sender", t_vrat):
        return "vratene", "Vracia sa odosielateľovi"
    DO_MIESTA = r"(?!\w*\s+(?:do|v|na)\s+(?:\w+\s+)?(?:parcel|box|z-?box|odbern|vydajn|alzabox|balikobox|pickup|pobock|predajn))"
    # appka myDPD: „Váš balík bol doručený do doručovacieho depa.“ – depo nie je doručenie adresátovi
    if re.search(r"(?:dorucen|prijat|prisl|dorazil)\w*\s+(?:do|v|na)\s+(?:\w+\s+){0,2}(?:dep[aeou]\w*|centr\w*)\b", t):
        return "na_ceste", "V doručovacom depe" if "dorucovac" in t else "V depe dopravcu"
    if re.search(r"prepravnej\s+sieti", t):
        return "na_ceste", "V prepravnej sieti dopravcu"
    if re.search(r"\b(?:bol|bola|bolo)\s+(?:uspesne\s+)?(?:dorucen" + DO_MIESTA + r"|vydan|prevzat)|dorucili\s+sme" + DO_MIESTA + r"|uspesne\s+dorucen" + DO_MIESTA + r"|has\s+been\s+delivered(?!\s+to\s+(?:a\s+|the\s+)?(?:parcel|pickup|locker))|was\s+delivered(?!\s+to\s+(?:a\s+|the\s+)?(?:parcel|pickup|locker))", t):
        return "dorucene", "Doručené"
    tv = re.sub(r"(?:odhadovan|predpokladan|ocakavan|planovan)\w*\s+dorucen\w*\s*(?:do\s*:?)?[^\n]{0,80}", " ", t)  # budúce doručenie na výdajné miesto ≠ už tam je
    if R_VYDAJ.search(tv) or (re.search(r"pickup|parcel ?shop|alzabox|z-?box|\bboxe?\b|vydajn", tv) and re.search(r"pripraven|ulozen|caka|vyzdvihn", tv)):
        return "na_vydajnom_mieste", "Pripravené na vyzdvihnutie"
    if (okno and den != "zajtra") or re.search(r"(?:\bdnes\b|today).{0,60}(?:doruc|kurier)|(?:doruc|kurier).{0,60}(?:\bdnes\b|today)"
                                               r"|out for delivery|vezie kurier|kurier\s+(?:ju|ho|vam)\s+(?:vezie|prinesie)|na ceste k vam", t):
        return "dorucuje_sa", " ".join(x for x in ("Doručenie", den or "dnes", okno_txt) if x)
    if okno or R_DORUC_DATUM.search(t) or re.search(r"prevzali\s+do\s+prepravy|na ceste|odoslan|v preprave|in transit|\bdepo\b|doruc\w*\s+v\s+najblizsich", t):
        return "na_ceste", " ".join(x for x in ("Doručenie", den, okno_txt) if x) if (den or okno_txt) else "Na ceste"
    return None


R_ALZA_OBJ = re.compile(r"(?:objednavk\w*|\bobj\.)\s*(?:c\.\s*|cislo\s+)?\**\s*(\d{9,11})\b")
ALZA_NIE = re.compile(r"carrier|logo|produkt|banner|^<3$|odvoz|doprava|zlava|zľava|montaz|montáž|instalac|inštalác|poistenie|zaruk|záruk|obal|darcek|darček", re.I)


R_ALZA_PENIAZE = re.compile(r"odoslali\s+vase\s+peniaze|vratili\s+(?:sme\s+)?(?:vam\s+)?peniaze\s+za\s+objednavk|vratenie\s+vasej\s+platby")
R_ALZA_ZRUSENA = re.compile(r"objednavk\w*(?:\s+c\.)?[^.\n]{0,40}?\b(?:bola|sme|je)\s+(?:\w+\s+)?(?:zrusen[aeou]|stornovan[aeou]|zrusili|stornovali)\b"
                            r"|\b(?:zrusili|stornovali)\s+sme\s+(?:vam\s+)?(?:vasu\s+)?objednavk|\b(?:zrusenie|storno)\s+(?:vasej\s+)?objednavky|\bobjednavka\s+(?:zrusena|stornovana)\b")


def alza_zrusenie(text: str) -> dict | None:
    """Alza: zrušená objednávka alebo vrátená platba. druh = zrusena | peniaze; suma „13,17“; dni = pracovné dni do pripísania."""
    low = _bez_diakritiky(text or "")
    if "alza" not in low:
        return None
    hlava = low[:2500]
    if R_ALZA_PENIAZE.search(hlava):
        druh = "peniaze"
    elif (z := R_ALZA_ZRUSENA.search(hlava)) and not re.search(r"\bbude|\bak\b|polozk|\bcast", hlava[max(0, z.start() - 60): z.end() + 20]):
        druh = "zrusena"
    else:
        return None
    m = R_ALZA_OBJ.search(low)
    sumy = {}
    for k in ("povodna", "vratena"):
        s = re.search(k + r"\s+platba.{0,120}?suma\s*:?\s*\**\s*(\d[\d\s]*(?:[.,]\d{1,2})?)\s*(?:eur|€)", low, re.S)
        sumy[k] = re.sub(r"\s", "", s.group(1)).replace(".", ",") if s else ""
    d = re.search(r"do\s+(\d{1,2})\s+pracovn", low)
    return {"cislo": m.group(1) if m else "", "druh": druh, "suma": sumy["vratena"], "dni": int(d.group(1)) if d else 0,
            "ciastocne": bool(sumy["vratena"] and sumy["povodna"] and sumy["vratena"] != sumy["povodna"]),
            "zaplatena": druh == "peniaze" or bool(re.search(r"vrati(?:me|li)\b.{0,40}(?:peniaz|platb|sum)|platb\w*\s+(?:vam\s+)?vrati", hlava, re.S))}


def alza_objednavka(text: str) -> dict | None:
    """Alza e-mail/SMS bez čísla zásielky: číslo objednávky, produkt, termín, stav podľa predmetu."""
    low = _bez_diakritiky(text or "")
    if "alza" not in low:
        return None
    m = R_ALZA_OBJ.search(low)
    if not m:
        return None
    nazov = ""
    for alt in re.findall(r"\[image:\s*([^\]]+)\]", text or ""):
        alt = " ".join(alt.split())
        if len(alt) > 4 and not ALZA_NIE.search(alt):
            nazov = alt[:60]
            break
    ocak = ""
    t = re.search(r"termin\w*\s+(?:dorucenia|doruceni)\D{0,60}?(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}))?", low)
    if t:
        dnes = datetime.now().date()
        try:
            dat = datetime(int(t.group(3) or dnes.year), int(t.group(2)), int(t.group(1))).date()
            if not t.group(3) and (dnes - dat).days > 60:
                dat = dat.replace(year=dnes.year + 1)
            ocak = dat.isoformat()
        except ValueError:
            pass
    predmet = low.strip().split("\n", 1)[0]
    if re.search(r"pripraven\w*\s+(?:na|k)\s+(?:vyzdvihnut|odber)|caka\s+na\s+vas|v\s+alzaboxe", low[:1500]):
        stav, txt = "na_vydajnom_mieste", "Pripravená na vyzdvihnutie"
    elif re.search(r"dorucen\w*\b(?!.*naplanovan)|prevzat\w*|vybavena", predmet) and not re.search(r"termin|naplanovan", predmet):
        stav, txt = "dorucene", "Doručená"
    elif re.search(r"rozvoz|na ceste k vam|vodic|kurier", predmet + low[:1500]):
        stav, txt = "dorucuje_sa", "Naplánovaná na rozvoz"
    elif re.search(r"odoslan|odovzdal\w* dopravc|expedovan", predmet + low[:1500]):
        stav, txt = "na_ceste", "Odovzdaná dopravcovi"
    elif re.search(r"chystame|zacina\w* spracovav|platbu sme .{0,20}prijali", predmet + low[:1500]):
        stav, txt = "pripravuje_sa", "Pripravuje sa"
    else:
        stav, txt = "pripravuje_sa", "Objednávka prijatá"
    # AlzaBox / pobočka: miesto, GPS, lehota vyzdvihnutia
    miesto, gps, ulozene = "", None, ""
    plain = " ".join(re.sub(r"<[^>]*>", " ", text or "").split())
    mm = re.search(r"(?:dorazil\w*|pripraven\w*)\s+(?:do|v|na)\s+((?:AlzaBox\w*|predajn\w*|pobo\w+)\s+-\s+[^.()<]{3,80}?(?:\([^)]{1,30}\))?)\s*(?:na adrese|\.|$)", plain, re.I)
    if mm:
        miesto = re.sub(r"^AlzaBox\w*", "AlzaBox", mm.group(1).strip(" -"))
        ad = re.search(r"na adrese\s+([^.<(]{4,80}?)\s*(?:\.|\(|$)", plain[mm.end() - 12:], re.I)
        if ad:
            miesto += ", " + ad.group(1).strip()
    g = re.search(r"maps\?q=(-?\d{1,2}\.\d+),\s*\+?(-?\d{1,3}\.\d+)", text or "")
    if g:
        gps = (float(g.group(1)), float(g.group(2)))
    u = re.search(r"vyzdvihnutie do\b.{0,80}?\b[a-z]+\s+" + R_DATUM, _bez_diakritiky(plain))
    if u:
        d_, mes, rok = int(u.group(1)), int(u.group(2)), u.group(3)
        dnes = datetime.now().date()
        try:
            dat = datetime(int(rok or dnes.year), mes, d_).date()
            if not rok and (dnes - dat).days > 60:
                dat = dat.replace(year=dnes.year + 1)
            ulozene = dat.isoformat()
        except ValueError:
            pass
    return {"cislo": m.group(1), "nazov": nazov, "ocakavane": ocak, "stav": stav, "stav_text": txt,
            "miesto": miesto, "gps": gps, "ulozene_do": ulozene}


R_PREDAJNA_PRIPRAVENE = re.compile(
    r"pripraven\w*\s+(?:na|k)\s+(?:vyzdvihnut|odber|prevzat|osobn)|pripraven\w*\s+na\s+(?:predajn|pobock|prevadzk)"
    r"|(?:mozete|mozes)\s+(?:sa\s+)?(?:zastavit|vyzdvihnut|prist)|caka\s+na\s+vas\s+(?:na|v)\s+(?:predajn|pobock)")
R_PREDAJNA_VYZDVIHNUTE = re.compile(r"objednavk\w*[^\n]{0,30}?\s(?:bola|je)\s+(?:uspesne\s+)?(?:vyzdvihnut|prevzat|vydan)")
R_OBJ_CISLO = re.compile(r"objedn\w*\s*(?:c\.|cislo|č\.|no\.?|#)?\s*:?\s*\*?#?\s*([A-Z0-9][A-Z0-9-]{4,19})\b", re.I)
OBCHOD_NIE = re.compile(r"linka|skladom|logo|facebook|instagram|twitter|youtube|tiktok|ikona|icon|banner|hodnoten|^image$", re.I)


def predajna_objednavka(text: str, od: str = "") -> dict | None:
    """Objednávka na osobný odber v predajni – bez čísla zásielky, len číslo objednávky."""
    low = _bez_diakritiky(text or "")
    if "alza" in low[:400]:
        return None
    pripravene, vyzdvihnute = R_PREDAJNA_PRIPRAVENE.search(low[:3000]), R_PREDAJNA_VYZDVIHNUTE.search(low[:3000])
    if not (pripravene or vyzdvihnute) or not re.search(r"predajn|pobock|prevadzk|osobn\w* odber|vyzdvihnut", low):
        return None
    m = R_OBJ_CISLO.search(low)
    if not m or not re.search(r"\d{4}", m.group(1)):
        return None
    plain = " ".join(re.sub(r"<[^>]*>", " ", text or "").split())
    # obchod: odosielateľ („Obchod - reklamný slogan“ -> Obchod)
    obchod = re.split(r"\s+[-–|:]\s+|\s*<|,", (od or "").strip().strip('"'))[0].strip()[:30]
    obchod = re.sub(r"\s+(?:a\.\s?s\.|s\.\s?r\.\s?o\.|spol\..*|eshop|e-shop|\.sk|\.cz)$", "", obchod, flags=re.I).strip()
    if not obchod or "@" in obchod:
        obchod = ""
    # predajňa + adresa: „na predajni Obchod (Hlavná 1, 01001, Mesto)“
    miesto = ""
    mm = re.search(r"(?:predajn\w*|pobo\w+|prevadzk\w*)\s+([^()\n.,]{2,40}?)\s*\(([^)]{5,90})\)", plain, re.I)
    if mm:
        adr = re.sub(r"\s*,\s*(\d{3}\s?\d{2})\s*,\s*", r", \1 ", mm.group(2).strip())
        miesto = f"{adr} (predajňa {mm.group(1).strip()})"
    else:
        mm = re.search(r"(?:predajn\w*|pobo\w+)\s*:\s*([^\n]{5,80})", text or "", re.I) or \
            re.search(r"\b(?:na|v)\s+(?:predajn\w*|pobo\w+)\s+([A-ZÁ-Ž][^.\n,;]{2,40})", plain)
        if mm:
            miesto = mm.group(1).strip(" *")
    # do kedy počká
    ulozene = ""
    u = re.search(r"(?:pocka|vyzdvihn\w*|rezerv\w*|ulozen\w*|k dispozicii)\D{0,60}?\bdo\D{0,12}?" + R_DATUM, _bez_diakritiky(plain))
    if u:
        try:
            dnes = datetime.now().date()
            dat = datetime(int(u.group(3) or dnes.year), int(u.group(2)), int(u.group(1))).date()
            if not u.group(3) and (dnes - dat).days > 60:
                dat = dat.replace(year=dnes.year + 1)
            ulozene = dat.isoformat()
        except ValueError:
            pass
    # produkt: prvý obrázok produktu (alt text), ktorý nie je logo obchodu
    nazov = ""
    for alt in re.findall(r"\[image:\s*([^\]]+)\]", text or ""):
        alt = " ".join(alt.split())
        if len(alt) > 4 and not OBCHOD_NIE.search(alt) and not (obchod and alt.lower().startswith(obchod.lower())):
            nazov = alt[:60]
            break
    platba = ""
    jl = " ".join(low.split())
    if re.search(r"(?:platb\w*|zaplat\w*).{0,60}?(?:pri\s+(?:osobnom\s+)?(?:odbere|prevzat|vyzdvihnut)|na\s+predajn)", jl):
        c = re.search(r"celkov\w*\s+cena\s+s\s+dph\s*:?\s*\*?\s*(\d[\d ]*,\d{2})\s*€", jl) or \
            re.search(r"celkov\w*\s+cena\s*:?\s*\*?\s*(\d[\d ]*,\d{2})\s*€", jl)
        platba = f"platba pri odbere {c.group(1)} €" if c else "platba pri odbere"
    return {"cislo": m.group(1).upper(), "obchod": obchod, "nazov": nazov, "miesto": miesto, "ulozene_do": ulozene, "platba": platba,
            "stav": "dorucene" if vyzdvihnute and not pripravene else "na_vydajnom_mieste",
            "stav_text": "Vyzdvihnutá" if vyzdvihnute and not pripravene else "Pripravená na predajni"}


R_ADRESA = re.compile(
    r"(?m)(?:^[*_ \t]*kde[*_ \t]*:|dodacia\s+adresa|adresa\s+(?:dorucenia|doruceni|dodania|dodani|prijemcu)|dorucovacia\s+adresa|dorucovaci\s+adresa|delivery\s+address|lieferadresse)"
    r"\s*:?\s*\n?", re.I)


def adresa_z_textu(text: str) -> str:
    """Adresa doručenia z oznámenia dopravcu (DPD: 'Adresa doručenia:' + meno, ulica, PSČ mesto)."""
    t = str(text or "")
    m = R_ADRESA.search(_bez_diakritiky(t))
    if not m:
        return ""
    riadky = []
    for r in t[m.end():].splitlines()[:8]:
        r = re.sub(r"[*_]+", "", r).strip(" ,")
        if not r:
            if riadky:
                break
            continue
        if re.match(r"(?i)(d[oô]le[zž]it|[čc][ií]slo|pozn|pri prevzat|tel|e-?mail|odosiel|faktura[čc]n|nebudete)", r) or r.endswith(":") \
                or re.search(r"(?i)\badres", r):
            break
        riadky.append(r)
    # len ulica a PSČ/mesto (riadky s číslom), meno príjemcu vynechaj
    cast = [r for r in riadky if re.search(r"\d", r)]
    if re.search(r"z-?box|\bbox|pickup|parcel ?shop|vydajn|vydejn|odbern|balikomat|alzabox|posta\b|pobock",
                 _bez_diakritiky(" ".join(riadky))):
        return ""  # výdajné miesto / box – nedoručuje kuriér na adresu
    return ", ".join(dict.fromkeys(cast))[:120]


def _adr_kluc(a: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _bez_diakritiky(a or ""))


def zhoda_adresy(adresa: str, vzor: str) -> bool:
    """Vzor (ulica a číslo, prípadne PSČ) je obsiahnutý v adrese – bez diakritiky, medzier a interpunkcie."""
    v = _adr_kluc(vzor.split(",")[0])
    return bool(v) and len(v) >= 5 and v in _adr_kluc(adresa)


def produkt_z_textu(predmet: str, text: str) -> str:
    """Názov produktu z oznámenia e-shopu (Allegro: „… Obsahuje nasledujúci produkt: X“, v tele „Váš nákup“)."""
    for t in (predmet or "", text or ""):
        m = re.search(r"obsahuj\w*\s+(?:nasleduj\w*\s+)?produkt\w*\s*:\s*([^\n]{3,})", t, re.I)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip(" .*")[:80]
    # Lidl: „*Vaše produkty*“ a pod ním produkty, každý s riadkom „Číslo výrobku:“
    m = re.search(r"(?im)^\W*va[sš]e\s+produkty\W*$", text or "")
    if m:
        riadky = [re.sub(r"\s+", " ", r).strip(" .*") for r in text[m.end():].splitlines()[:40]]
        mena = [riadky[i - 1] for i, r in enumerate(riadky)
                if i and re.match(r"(?i)[čc][ií]slo\s+v[yý]robku", r) and len(riadky[i - 1]) >= 3]
        if mena:
            return ", ".join(mena)[:80]
    m = re.search(r"(?im)^\s*v[aá][sš]\s+n[aá]kup\s*\n+\s*([^\n]{3,})", text or "")
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip(" .*")[:80]
    # Shoptet a pod.: hlavička „Kód Položka Mn. …“, potom riadky „<kód> <názov>“
    m = re.search(r"(?im)^.*\bk[oó]d\b.{0,10}\bpolo[zž]k\w*.*$", text or "")
    if m:
        mena = []
        for r in (text or "")[m.end():].splitlines()[:40]:
            r = re.sub(r"<[^>]*>?", " ", r).strip(" *\t")
            if re.search(r"(?i)cena\s+celk|celkom|spolu|doprava|z[aá]sielkov|z[aá]silkov|v[yý]d[ae]jn|platb|pay\b|dph", _bez_diakritiky(r)):
                break
            mm = re.match(r"([A-Z]{0,4}\d{3,}[A-Z0-9-]*)\s+(.{3,})", r)
            if mm:
                meno = re.sub(r"\s+\d+\s*(?:ks|kus\w*|pc|x)\b.*$", "", mm.group(2)).strip(" .,")
                if meno:
                    if len(meno) > 38:  # viac položiek → skrátiť každú na slová do ~38 znakov
                        meno = meno[:38].rsplit(" ", 1)[0].rstrip(" ,.-") + "…"
                    mena.append(meno)
        if mena:
            return ", ".join(mena)[:80]
    return ""


def napoveda_dopravcu(text: str) -> str:
    low = _bez_diakritiky(text or "")
    if re.search(r"packeta|zasielkovna|zasilkovna|z-?box", low):
        return "packeta"
    if re.search(r"balikobox|slovensk\w* post|\bposta\b|\bsp\b", low):
        return "posta"
    if re.search(r"\bgls\b", low):
        return "gls"
    if re.search(r"\bsps\b|parcelshop|balikomat", low):
        return "sps"
    if re.search(r"\bdpd\b", low):
        return "dpd"
    if re.search(r"\bdhl\b", low):
        return "dhl"
    return ""


R_ODOSIELATEL = re.compile(r"(?:odosielate\w*|odesilatel\w*|sender|absender)\s*:\s*\**\s*([^\n*,]{3,60})", re.I)
R_VSEOBECNY_PREDMET = re.compile(
    r"^(?:informaci\w*|info\w*|notifik\w*|ozn[aá]men\w*|upozornen\w*|va[sš]\w* (?:z[aá]sielk|bal[ií]k)\w*|z[aá]sielk\w*|bal[ií]k\w*"
    r"|your (?:parcel|package|shipment)|parcel|shipment|delivery|sledovan\w*|stav z[aá]sielk\w*|pin)\b", re.I)


def odosielatel_z_textu(text: str) -> str:
    """Pôvodný e-shop z oznámenia dopravcu (Pošta: 'Odosielateľ: *X*', DPD: 'Odosielateľ:\\nX', GLS tabuľka)."""
    tab = tabulka_z_textu(text)
    for k, v in tab.items():
        if re.match(r"odosielatel|odesilatel|sender|absender", k):
            return " ".join(v.split(",")[0].split()).strip(" .")
    m = R_ODOSIELATEL.search(text or "")
    return " ".join(m.group(1).split()).strip(" .") if m else ""


def vseobecny_predmet(predmet: str) -> bool:
    """'Informácia o doručení zásielky' a pod. – nehodí sa ako názov balíka."""
    return bool(R_VSEOBECNY_PREDMET.search((predmet or "").strip()))


def tabulka_z_textu(text: str) -> dict[str, str]:
    """Tabuľka skopírovaná z e-mailu (GLS: „Odosielateľ:\\tČíslo balíka:\\tGLS Výdajné miesto:“ a pod ním hodnoty
    oddelené tabulátorom, ďalšie riadky s prázdnymi bunkami pokračujú v stĺpci) → {nadpis bez diakritiky: hodnota}."""
    riadky = (text or "").replace("\r", "").split("\n")
    for i, r in enumerate(riadky):
        hlavy = [h.strip() for h in r.split("\t")]
        if len(hlavy) < 2 or not all(h.endswith(":") and 2 < len(h) < 40 for h in hlavy):
            continue
        stlpce: list[list[str]] = [[] for _ in hlavy]
        for r2 in riadky[i + 1:i + 8]:
            if "\t" not in r2:
                break
            for j, bunka in enumerate(r2.split("\t")[:len(hlavy)]):
                if bunka.strip():
                    stlpce[j].append(bunka.strip())
        return {_bez_diakritiky(h.rstrip(":")).strip(): ", ".join(s) for h, s in zip(hlavy, stlpce) if s}
    return {}
