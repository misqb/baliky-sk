# 📦 Balíky SK

![Balíky SK – ilustrácia karty s vymyslenými údajmi](https://raw.githubusercontent.com/misqb/baliky-sk/main/obrazky/nahlad.png)

*[English below](#english)*

Integrácia pre [Home Assistant](https://www.home-assistant.io), ktorá drží na jednom mieste všetky zásielky domácnosti: čo ide, kde to čaká, dokedy, pod akým PIN kódom a kto to vyzdvihne. Je robená pre Slovensko.

## Čo vie

- **Zásielky** od Packety, Slovenskej pošty, SPS, DPD, GLS, DHL, Chronopostu, objednávky z Alzy a čokoľvek iné zadané ručne
- **Číta e-maily a SMS**: nájde číslo zásielky, PIN, výdajné miesto aj lehotu na vyzdvihnutie
- **Ľudia a miesta podľa teba**: mená, farby, telefóny, domov, práca…
- **Notifikácie s tlačidlami**: Prevzaté, Zadať PIN, poprosiť druhého o vyzdvihnutie, Navigovať
- **Denná pripomienka** balíkov, ktoré čakajú na vyzdvihnutie
- **Vratky** vrátane sledovania, či prišli peniaze, a **reklamácie** s 30-dňovou lehotou
- **Karta** na dashboard s úpravou, skenovaním kódov, QR a čiarovými kódmi na okienko
- **Mapa** výdajných miest a **história**

## Inštalácia

### Cez HACS

1. V HACS otvor ponuku **⋮ → Vlastné repozitáre** (Custom repositories).
2. Vlož `https://github.com/misqb/baliky-sk`, typ **Integrácia**, a potvrď.
3. Vyhľadaj **Balíky SK**, stiahni a **reštartuj Home Assistant**.
4. **Nastavenia → Zariadenia a služby → Pridať integráciu → Balíky SK**.

### Ručne

Priečinok `custom_components/baliky_sk` skopíruj do `config/custom_components/`, reštartuj a pokračuj krokom 4.

## Nastavenie

Sprievodca sa opýta na prvého človeka a na dopravcov. Všetko ostatné je pod **Balíky SK → Nastaviť** (ozubené koliesko):

| Položka | Na čo je |
|---|---|
| **Pridať človeka** | Meno, farba a telefóny s appkou Home Assistant. Pri deťoch vypni „Vyzdvihuje balíky“. |
| **Pridať miesto doručenia** | Domov, práca, chata… Ak vyplníš adresu, balík sa podľa e-mailu od dopravcu zaradí sám. |
| **Dopravcovia** | Od koho sťahovať stav, a DHL API kľúč. |
| **E-mail, SMS a mapa** | Odkiaľ brať informácie. |
| **Notifikácie a pripomienky** | O čom, kedy a čo sa otvorí po ťuknutí. |

### Dopravcovia

| Dopravca | Automatický stav | Poznámka |
|---|---|---|
| DHL | áno | oficiálne API, [kľúč zadarmo](https://developer.dhl.com) (Shipment Tracking – Unified) |
| Chronopost | áno | verejná služba |
| Packeta, Slovenská pošta, Lidl | voliteľne | čítajú sa z webového sledovania, predvolene **vypnuté** |
| SPS, GLS | nie | ich weby automatické čítanie zakazujú; stav z e-mailov a SMS |
| DPD | cez doplnkovú integráciu | pozri nižšie; bez nej stav z e-mailov, SMS a upozornení appky |
| Alza | nie | stav z e-mailov, SMS a upozornení appky |

> **Webové sledovanie** nie je určené pre automaty. Môže sa kedykoľvek zmeniť alebo prestať fungovať a zapínaš ho na vlastné uváženie. Integrácia sa hlási vlastným menom, neobchádza žiadne ochrany a každý balík kontroluje raz za 20 minút.

### DPD cez doplnkovú integráciu

Balíky SK vedia brať stav zásielok DPD z integrácie [ha-dpd](https://github.com/ha-parcel-integrations/ha-dpd). Je to **samostatný projekt iných autorov**, nie je súčasťou Balíkov SK.

1. V HACS pridaj vlastný repozitár `https://github.com/ha-parcel-integrations/ha-dpd` (typ Integrácia), stiahni ho a reštartuj Home Assistant.
2. Pridaj integráciu **DPD**, zvoľ Slovensko a prihlás sa účtom myDPD.
3. V Balíkoch SK otvor **Nastaviť → Dopravcovia** a zapni **DPD** pri „Brať stav z nainštalovaných integrácií“.

Nové zásielky z účtu sa pridajú samy a k ručne pridaným sa doplní stav. PIN sa ďalej berie z e-mailov a SMS.

> ha-dpd používa neoficiálne rozhranie appky myDPD a tvoje heslo ukladá v Home Assistante. Môže prestať fungovať a používaš ho na vlastné uváženie. Heslo do myDPD maj iné než inde. Balíky SK ho nevidia.

### E-maily

1. Odporúčame samostatnú adresu, na ktorú si vo svojej schránke nastavíš preposielanie e-mailov od obchodov a dopravcov.
2. Pridaj ju cez integráciu [IMAP](https://www.home-assistant.io/integrations/imap/) a v jej nastaveniach zapni v obsahu udalosti **text aj hlavičky** správy.
3. V Balíkoch SK otvor **E-mail, SMS a mapa** a schránku vyber. Iné schránky integrácia nečíta.

### SMS a zdieľanie z telefónu

- **Zdieľanie (Android):** v správe alebo e-maile zvoľ *Zdieľať → Home Assistant*.
- **SMS a appky DPD / Alza (Android):** v appke Home Assistant zapni senzor **Last notification** a v integrácii **Spracovať upozornenia telefónu**.
- **Vloženie textu:** pridaj položku do zoznamu úloh **Balíky SMS**. Výsledok sa ukáže namiesto nej.

## Karta na dashboard

Karta sa nainštaluje sama. **Upraviť dashboard → Pridať kartu → Balíky SK**. Ak ju nevidíš, obnov stránku (Ctrl+F5), v mobile zatvor a otvor appku.

```yaml
type: custom:baliky-sk-card
smer: prijimam      # prijimam = prichádzajúce a vratky, odosielam = odoslané a reklamácie
pridat: true        # tlačidlá Pridať balík a Skenovať
```

Celý pohľad s odoslanými, históriou a mapou:

```yaml
type: sections
title: Balíky
path: baliky
icon: mdi:package-variant-closed
sections:
  - type: grid
    cards:
      - type: heading
        heading: Prichádzajúce
      - type: custom:baliky-sk-card
        smer: prijimam
        pridat: true
  - type: grid
    cards:
      - type: heading
        heading: Odoslané a reklamácie
      - type: custom:baliky-sk-card
        smer: odosielam
      - type: map
        entities: []
        geo_location_sources: [baliky_sk]
  - type: grid
    cards:
      - type: heading
        heading: História
      - type: custom:baliky-sk-card
        historia: true
```

Karta `custom:baliky-sk-emaily-card` ukáže posledné e-maily a čo sa v nich našlo. Hodí sa pri ladení.

Živé skenovanie kamerou potrebuje HTTPS alebo appku Home Assistant.

## Automatizácie

**Senzory:** `sensor.baliky` (na ceste), `sensor.baliky_na_vyzdvihnutie`, `sensor.baliky_odoslane`, `sensor.baliky_historia`. Podrobnosti sú v atribúte `baliky`.

**Udalosti**

| Udalosť | Kedy |
|---|---|
| `baliky_sk_novy` | pribudol balík z e-mailu, SMS alebo zdieľania |
| `baliky_sk_zmena` | zmenil sa stav (`stav`, `nazov`, `miesto`, `pin`, `majitel_meno`…) |
| `baliky_sk_uloha` | niekto má balík vyzdvihnúť |
| `baliky_sk_peniaze`, `baliky_sk_reklamacia` | pripomienky vratiek a reklamácií |
| `baliky_sk_text` | výsledok spracovaného textu |
| `baliky_sk_zdielany_text` | zdieľaný text, v ktorom balík nebol |

**Akcie:** `baliky_sk.pridat`, `upravit`, `prevzate`, `zaukolovat`, `spracuj_text`, `aktualizovat`, `historia`, `odstranit`, `peniaze_vratene`, `reklamacia_vybavena`, `emaily`, `email_znova`. Osobu zadávaš menom z nastavení.

Príklad – oznam na reproduktore:

```yaml
triggers:
  - trigger: event
    event_type: baliky_sk_zmena
    event_data:
      stav: dorucuje_sa
actions:
  - action: tts.speak
    target: {entity_id: tts.home_assistant_cloud}
    data:
      media_player_entity_id: media_player.kuchyna
      message: "Kuriér dnes prinesie {{ trigger.event.data.nazov }}."
```

To isté bez písania YAML: [blueprint vlastná akcia](blueprints/automation/baliky_sk/vlastna_akcia.yaml).

## Súkromie

- Balíky, PIN kódy, obrázky aj denník e-mailov ostávajú **vo tvojom Home Assistante** (`.storage/baliky_sk.*` a `baliky_sk_obrazky/`). PIN kódy sú aj v atribútoch senzora, vidí ich teda každý s prístupom do tvojho HA.
- Dopravcovi sa posiela iba číslo zásielky.
- Názov výdajného miesta sa posiela službe OpenStreetMap kvôli mape. Dá sa vypnúť.
- Obrázok čiarového kódu do notifikácie (`/api/baliky_sk/kod/…`) funguje bez prihlásenia, lebo ho sťahuje telefón. Nakreslí len text z adresy, nič o balíkoch neprezradí.

## Keď niečo nejde

| Problém | Riešenie |
|---|---|
| Kartu nevidím | obnov stránku s vymazaním pamäte, v appke *Nastavenia → Companion app → Ladenie → Resetovať vyrovnávaciu pamäť* |
| E-maily sa nečítajú | je schránka vybraná v nastaveniach? Posiela IMAP v udalosti aj text správy? |
| Stav sa nemení | je dopravca zapnutý v nastaveniach? Skús akciu `baliky_sk.aktualizovat` |
| Notifikácia neprišla | má človek v nastaveniach vybraný telefón? |
| Zle rozpoznaný e-mail alebo SMS | založ issue s textom, z ktorého **vymažeš osobné údaje** |

Podrobný záznam:

```yaml
logger:
  logs:
    custom_components.baliky_sk: debug
```

## Licencia

[MIT](LICENSE). Použité súčasti sú v [NOTICE.md](NOTICE.md). Projekt nie je spojený so žiadnym z dopravcov.

---

## English

Parcel management for Home Assistant, focused on **Slovak carriers**. It tracks shipments, reads parcel e-mails and SMS (number, PIN, pickup point, deadline), sends actionable notifications to the right person and ships with its own dashboard card. The settings wizard is available in English; the card, notifications and text recognition are **Slovak only** for now.

**Install:** HACS → ⋮ → Custom repositories → add this repository as *Integration* → download → restart → *Settings → Devices & services → Add integration → Balíky SK*.

**Configure** people, delivery places, carriers, the IMAP mailbox and notifications via the *Configure* button.

**Card:** *Edit dashboard → Add card → Balíky SK*, or `type: custom:baliky-sk-card`.

DHL uses its official API (free key), Chronopost a public service. Packeta, Slovenská pošta and Lidl are read from their web tracking, which is not intended for automated use: they are **off by default** and may stop working at any time. SPS, GLS, DPD and Alza are updated from e-mails, SMS and app notifications only.
