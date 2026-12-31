# 📦 Balíky SK

![Balíky SK – ilustrácia karty s vymyslenými údajmi](https://raw.githubusercontent.com/misqb/baliky-sk/main/obrazky/nahlad.png)

*[English below](#english)*

**Balíky celej domácnosti v Home Assistante, ktorý už máš. Bez ďalšej appky v telefóne.**

Jeden balík je v Packete, druhý v AlzaBoxe a tretí vezie kuriér. PIN prišiel do SMS tomu, kto je práve v práci. Balíky SK to dajú na jedno miesto: čo ide, kde to čaká, dokedy, pod akým PIN kódom a kto to vyzdvihne.

## Na čo je to dobré

- **Idem okolo, zoberiem.** PIN aj výdajné miesto vidia všetci doma, nikto nemusí volať ani preposielať SMS.
- **Kód na jedno ťuknutie.** Kde sa dá skenovať, ukáže karta čiarový kód alebo QR. Inde, napríklad v AlzaBoxe, ukáže PIN veľkým písmom.
- **PIN rovno na ploche telefónu.** [Widget](#widget-v-telefóne) ukáže, čo kde čaká, bez otvárania appky.
- **Žiadne prepisovanie.** Číslo zásielky, PIN, miesto a lehotu si prečíta z e-mailu alebo SMS.
- **Vratka nekončí odoslaním.** Po 14 dňoch (alebo po lehote, ktorú si určíš) sa pripomenie, či e-shop vrátil peniaze, a pripomína sa, kým to nepotvrdíš.
- **Zrušená objednávka.** Vymažeš ju alebo stornuješ. Ak bola zaplatená, sleduje sa vrátenie peňazí s lehotou, ktorú si určíš.
- **Reklamácia nezapadne.** Stráži 30-dňovú lehotu odo dňa, keď tovar dorazil k predajcovi.

**Pre koho asi nie je:** ak ti príde balík raz za čas a stačí ti SMS, toto nepotrebuješ. Zmysel má tam, kde nakupujú viacerí, balíky chodia často alebo Home Assistant používate ako spoločnú appku pre domácnosť.

## Čo vie

- **Dopravcovia:** Packeta, Slovenská pošta, SPS, DPD, GLS, DHL, objednávky z Alzy a čokoľvek iné zadané ručne. Nie u všetkých sa stav sťahuje sám, pozri [prehľad](#dopravcovia).
- **Ľudia a miesta podľa teba:** mená, farby, telefóny, domov, práca… Kto žije sám, nastaví len seba.
- **Notifikácie s tlačidlami:** Prevzaté, Zadať PIN, poprosiť druhého o vyzdvihnutie, Navigovať. Čo nechceš, vypneš.
- **Učenie:** keď e-mail alebo SMS rozpozná zle, ukážeš mu správne údaje a nabudúce ich nájde sám
- **Karta** na dashboard, **mapa** výdajných miest a **história**
- **Senzor pre widget** v telefóne, ďalšie senzory a udalosti pre vlastné automatizácie

Všetko ostáva uložené v tvojom Home Assistante, podrobnosti sú v časti [Súkromie](#súkromie).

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
| **História** | Po koľkých hodinách zmiznú doručené balíky z karty. |

### Dopravcovia

| Dopravca | Automatický stav | Poznámka |
|---|---|---|
| DHL | áno | oficiálne API, [kľúč zadarmo](https://developer.dhl.com) (Shipment Tracking – Unified) |
| Packeta, Slovenská pošta, Lidl | voliteľne | čítajú sa z webového sledovania, predvolene **vypnuté** |
| GLS, SPS | voliteľne | ich weby si automatické čítanie **neželajú** (`robots.txt`); predvolene **vypnuté**, čítajú sa najviac raz za hodinu. Bez zapnutia stav z e-mailov a SMS |
| DPD | cez doplnkovú integráciu | pozri nižšie; bez nej stav z e-mailov, SMS a upozornení appky |
| Alza | nie | stav z e-mailov, SMS a upozornení appky |

> **Webové sledovanie** nie je určené pre automaty. Môže sa kedykoľvek zmeniť alebo prestať fungovať a zapínaš ho na vlastné uváženie. Integrácia sa hlási vlastným menom, neobchádza žiadne ochrany a každý balík kontroluje raz za 20 minút, pri GLS a SPS raz za hodinu.

### DPD cez doplnkovú integráciu

Balíky SK vedia brať stav zásielok DPD z integrácie [ha-dpd](https://github.com/ha-parcel-integrations/ha-dpd). Je to **samostatný projekt iných autorov**, nie je súčasťou Balíkov SK.

1. V HACS pridaj vlastný repozitár `https://github.com/ha-parcel-integrations/ha-dpd` (typ Integrácia), stiahni ho a reštartuj Home Assistant.
2. Pridaj integráciu **DPD**, zvoľ Slovensko a prihlás sa účtom myDPD.
3. V Balíkoch SK otvor **Nastaviť → Dopravcovia** a zapni **DPD** pri „Brať stav z nainštalovaných integrácií“.

Nové zásielky z účtu sa pridajú samy a k ručne pridaným sa doplní stav. PIN sa ďalej berie z e-mailov a SMS.

> ha-dpd používa neoficiálne rozhranie appky myDPD a tvoje heslo ukladá v Home Assistante. Môže prestať fungovať a používaš ho na vlastné uváženie. Heslo do myDPD maj iné než inde. Balíky SK ho nevidia.

### E-maily

Najlepšie funguje **samostatná schránka len na balíky**, do ktorej sa e-maily preposielajú samy. Nemusíš na nič myslieť a integrácia nevidí tvoju súkromnú poštu.

1. Založ si novú adresu, napríklad druhý Gmail.
2. V hlavnom Gmaile otvor **Nastavenia → Zobraziť všetky nastavenia → Preposielanie a POP/IMAP**, pridaj novú adresu a potvrď ju kódom, ktorý na ňu príde.
3. Do vyhľadávania v Gmaile vlož filter, uprav ho podľa obchodov, kde nakupuješ, a cez ikonu možností vyhľadávania zvoľ **Vytvoriť filter → Preposlať na**:

   ```text
   from:(packeta.sk OR posta.sk OR dpd.sk OR dpd.com OR gls-slovakia.sk OR sps-sro.sk OR dhl.com OR alza.sk OR allegro.sk OR allegro.com OR lidl-shop.sk)
   ```

4. Novú schránku pridaj do Home Assistanta cez integráciu [IMAP](https://www.home-assistant.io/integrations/imap/) (Gmail potrebuje heslo aplikácie) a v jej nastaveniach zapni v obsahu udalosti **text aj hlavičky** správy.
5. V Balíkoch SK otvor **E-mail, SMS a mapa** a schránku vyber. Iné schránky integrácia nečíta.

Ak samostatnú schránku nechceš, dá sa vybrať aj bežná. Prečítajú sa však všetky nové správy v priečinku, ktorý sleduje IMAP.

### Keď e-mail rozpozná zle

Na dashboard pridaj kartu `custom:baliky-sk-emaily-card`, ťukni na e-mail a zvoľ **Naučiť**. Skopíruj z textu správne číslo, PIN, miesto alebo názov, prípadne povedz, čo e-mail s takým predmetom znamená. Integrácia si zapamätá, kde ich u toho odosielateľa hľadať, a e-mail hneď spracuje znova. Reklamu a iné zbytočné e-maily môžeš dať **ignorovať**.

**SMS a upozornenia appiek:** v tej istej karte rozbaľ *SMS a iné správy*. Ukáže posledných 30 správ o balíkoch, pri zlej ťukni na **Naučiť**, alebo vlož vlastný text. Iné SMS sa neukladajú.

Učí sa z príkladov priamo v tvojom Home Assistante, bez AI a bez internetu. Ak obchod e-mail zmení, ukáž mu ho znova.

**Pomôž ostatným:** pri naučenom pravidle ťukni na zdieľanie. Otvorí sa predvyplnené hlásenie na GitHube, v ktorom je len odosielateľ a text pred hodnotou, nie e-mail. Skontroluj ho a odošli. Po kontrole sa pravidlo dostane do ďalšej verzie pre všetkých. Samo sa neodosiela nič.

### SMS a zdieľanie z telefónu

- **Zdieľanie (Android):** v správe alebo e-maile zvoľ *Zdieľať → Home Assistant*.
- **SMS a appky DPD / Alza (Android):** v appke Home Assistant zapni senzor **Last notification**, v jeho nastaveniach vyplň **Zoznam povolení** (Správy, myDPD, Alza; bez neho novšia appka neposiela nič) a v integrácii zapni **Spracovať upozornenia telefónu**.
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

## Widget v telefóne

Senzor `sensor.baliky_widget` drží krátky zoznam toho, čo ťa čaká:

```text
DPD PIN 1234 (Práca)
Packeta PIN 567890 (Z-BOX Hlavná 12)
```

Ukazuje balíky pripravené na vyzdvihnutie, dnes doručované a kuriéra na ceste. Balík do boxu alebo na výdajné miesto sa objaví, až keď tam naozaj je. Keď nič nečaká, je tam „Žiadne balíky“.

**Android:** podrž prst na ploche → *Widgety → Home Assistant* → widget so **šablónou** (Template) a vlož:

```jinja
{{ state_attr('sensor.baliky_widget', 'text') }}
```

Alebo použi widget **stavu entity** a vyber *Balíky widget*, všetko bude v jednom riadku.

**iPhone:** appka Home Assistant má tiež widget, do ktorého sa dá vložiť šablóna. Použi rovnakú.

Widget sa neobnovuje okamžite, ťuknutím ho obnovíš. PIN na ploche vidí každý, kto má v ruke odomknutý telefón.

## Automatizácie

**Senzory:** `sensor.baliky` (na ceste), `sensor.baliky_na_vyzdvihnutie`, `sensor.baliky_odoslane`, `sensor.baliky_historia`, `sensor.baliky_widget`. Podrobnosti sú v atribúte `baliky`.

**Udalosti**

| Udalosť | Kedy |
|---|---|
| `baliky_sk_novy` | pribudol balík z e-mailu, SMS alebo zdieľania |
| `baliky_sk_zmena` | zmenil sa stav (`stav`, `nazov`, `miesto`, `pin`, `majitel_meno`…) |
| `baliky_sk_uloha` | niekto má balík vyzdvihnúť |
| `baliky_sk_peniaze`, `baliky_sk_reklamacia` | pripomienky vratiek a reklamácií |
| `baliky_sk_text` | výsledok spracovaného textu |
| `baliky_sk_zdielany_text` | zdieľaný text, v ktorom balík nebol |

**Akcie:** `baliky_sk.pridat`, `upravit`, `prevzate`, `zaukolovat`, `spracuj_text`, `aktualizovat`, `historia`, `odstranit`, `stornovat`, `peniaze_vratene`, `reklamacia_vybavena`, `emaily`, `email_znova`. Osobu zadávaš menom z nastavení.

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

- Balíky, PIN kódy, obrázky, denník e-mailov aj posledné správy o balíkoch ostávajú **vo tvojom Home Assistante** (`.storage/baliky_sk.*` a `baliky_sk_obrazky/`). PIN kódy sú aj v atribútoch senzora, vidí ich teda každý s prístupom do tvojho HA. Stav senzora `sensor.baliky_widget` sa s PIN kódmi ukladá aj do histórie; ak to nechceš, vylúč ho v nastavení [recorder](https://www.home-assistant.io/integrations/recorder/) alebo senzor vypni.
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

## Ako to vzniklo

Integrácia vznikla pre vlastnú domácnosť a kód je písaný s pomocou AI (Claude). Je to skorá verzia, kód je otvorený a každá zmena prechádza kontrolami Home Assistanta (hassfest) a HACS. Chyby a nápady patria do [Issues](https://github.com/misqb/baliky-sk/issues).

## Licencia

[MIT](LICENSE). Použité súčasti sú v [NOTICE.md](NOTICE.md). Projekt nie je spojený so žiadnym z dopravcov.

---

## English

All your household's parcels in the Home Assistant you already run, with no extra app. Focused on **Slovak carriers**. It tracks shipments, reads parcel e-mails and SMS (number, PIN, pickup point, deadline), sends actionable notifications to the right person and ships with its own dashboard card. The settings wizard is available in English; the card, notifications and text recognition are **Slovak only** for now.

**Install:** HACS → ⋮ → Custom repositories → add this repository as *Integration* → download → restart → *Settings → Devices & services → Add integration → Balíky SK*.

**Configure** people, delivery places, carriers, the IMAP mailbox and notifications via the *Configure* button.

**Card:** *Edit dashboard → Add card → Balíky SK*, or `type: custom:baliky-sk-card`.

The code is written with the help of AI (Claude). This is an early version; bug reports are welcome in [Issues](https://github.com/misqb/baliky-sk/issues).

DHL uses its official API (free key). Packeta, Slovenská pošta and Lidl are read from their web tracking, which is not intended for automated use: they are **off by default** and may stop working at any time. GLS and SPS can be enabled too, but their sites ask not to be read automatically (`robots.txt`), so they are off by default and read at most once an hour. Alza is updated from e-mails, SMS and app notifications only; DPD too, unless you add the separate [ha-dpd](https://github.com/ha-parcel-integrations/ha-dpd) integration.
