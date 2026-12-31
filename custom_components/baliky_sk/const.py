"""Konštanty integrácie Balíky SK."""
from __future__ import annotations

DOMAIN = "baliky_sk"
VERZIA = "0.6.0"
PLATFORMS = ["sensor", "todo", "geo_location"]
SIGNAL = f"{DOMAIN}_update"
STATIKA = f"/{DOMAIN}_static"

EVENT_ZMENA = f"{DOMAIN}_zmena"
EVENT_NOVY = f"{DOMAIN}_novy"
EVENT_ULOHA = f"{DOMAIN}_uloha"
EVENT_PENIAZE = f"{DOMAIN}_peniaze"
EVENT_REKLAMACIA = f"{DOMAIN}_reklamacia"
EVENT_TEXT = f"{DOMAIN}_text"
EVENT_ZDIELANY_TEXT = f"{DOMAIN}_zdielany_text"

STAVY = {
    "neznamy": "Neznámy",
    "pripravuje_sa": "Pripravuje sa",
    "na_ceste": "Na ceste",
    "dorucuje_sa": "Doručuje sa",
    "na_vydajnom_mieste": "Na výdajnom mieste",
    "odniest": "Treba odniesť",
    "dorucene": "Doručené",
    "vratene": "Vracia sa",
    "zrusene": "Zrušené",
    "chyba": "Nenájdené",
}
DOPRAVCOVIA = {
    "packeta": "Packeta",
    "posta": "Slovenská pošta",
    "sps": "SPS",
    "dpd": "DPD",
    "gls": "GLS",
    "dhl": "DHL",
    "chronopost": "Chronopost",
    "alza": "Alza (objednávka)",
    "ine": "Iný",
}
# dopravcovia, ktorých stav sa dá sťahovať z internetu (používateľ si ich zapína v nastaveniach)
SLEDOVATELNI = {
    "dhl": "DHL (oficiálne API, treba vlastný kľúč)",
    "chronopost": "Chronopost (verejná služba)",
    "packeta": "Packeta (webové sledovanie)",
    "posta": "Slovenská pošta (webové sledovanie)",
    "lidl": "Lidl e-shop (webové sledovanie)",
    "gls": "GLS (webové sledovanie – web si automaty neželá)",
    "sps": "SPS (webové sledovanie – web si automaty neželá)",
}
# weby, ktoré v robots.txt automatické čítanie odmietajú – len na výslovné zapnutie a najviac raz za hodinu
SETRNE = ("gls", "sps")
SETRNE_MINUT = 55
PREDVOLENI_DOPRAVCOVIA = ["dhl", "chronopost"]

SPOLOCNY = "spolocny"
SPOLOCNY_MENO = "Spoločný"
INE = "ine"

# možnosti (entry.options)
O_OSOBY = "osoby"              # [{id, meno, farba, telefony: [device_id], vyzdvihuje}]
O_MIESTA = "miesta"            # [{id, nazov, ikona, farba, adresa}]
O_DOPRAVCOVIA = "dopravcovia"
O_DHL = "dhl_api_kluc"
O_IMAP = "imap_entry"
O_PARCEL = "parcel_integracie"  # domény integrácií ha-parcel-integrations, z ktorých sa berie stav
O_DENNIK = "dennik_emailov"
O_ZDIELANIE = "zdielanie"
O_UPOZORNENIA_TEL = "upozornenia_telefonu"
O_MAPA = "mapa"
O_NOTIF = "notifikacie"        # zoznam zapnutých druhov
O_NOTIF_CESTA = "notifikacie_cesta"
O_PRIPOMIENKY = "pripomienky"
O_PRIPOMIENKA_CAS = "pripomienka_cas"
O_ARCHIV = "archiv_hodiny"      # po koľkých hodinách presunúť doručené / prevzaté do histórie

NOTIF_DRUHY = ("novy", "na_vydajnom_mieste", "dorucuje_sa", "dorucene", "vratene", "uloha", "pripomienka",
               "peniaze", "reklamacia", "text")
PREDVOLENE = {
    O_OSOBY: [],
    O_MIESTA: [],
    O_DOPRAVCOVIA: PREDVOLENI_DOPRAVCOVIA,
    O_DHL: "",
    O_IMAP: "",
    O_PARCEL: [],
    O_DENNIK: True,
    O_ZDIELANIE: True,
    O_UPOZORNENIA_TEL: False,
    O_MAPA: True,
    O_NOTIF: list(NOTIF_DRUHY),
    O_NOTIF_CESTA: "/lovelace/0",
    O_PRIPOMIENKY: "pracovne",
    O_PRIPOMIENKA_CAS: "09:00:00",
    O_ARCHIV: 120,
}
REZIMY = ("pracovne", "denne", "pred_lehotou", "vypnute")
