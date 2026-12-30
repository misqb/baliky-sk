/* Balíky SK – karta so zoznamom balíkov. type: custom:baliky-sk-card
 * smer: prijimam | odosielam · pridat: true/false (tlačidlo Pridať balík) · historia: true/false
 * Ľudia, miesta a farby sa berú z nastavení integrácie (atribúty senzora).
 */
const BAZA = "/baliky_sk_static";
// emoji → mdi ikona: kiosky a niektoré Linuxy nemajú emoji font. Mení len text medzi značkami, nie atribúty.
const EMOJI = { "📍": "map-marker", "💶": "cash", "🛠": "tools", "📦": "package-variant-closed", "🙋": "account-arrow-right", "📅": "calendar", "🔑": "key-variant",
  "✏": "pencil", "🤝": "handshake", "📷": "camera", "🚚": "truck-delivery", "🔔": "bell", "➕": "plus", "📥": "tray-arrow-down", "📤": "tray-arrow-up",
  "📬": "mailbox-up", "🎉": "party-popper", "✅": "check-circle", "⏳": "timer-sand", "❌": "close-circle", "🔄": "refresh", "⌨": "keyboard", "🗣": "account-voice",
  "🏠": "home", "🏡": "home-variant", "🏢": "office-building", "🏭": "factory", "💼": "briefcase", "🏫": "school", "🛒": "cart", "🏬": "store",
  "❓": "help-circle", "⚠": "alert", "↩": "keyboard-return", "🔍": "magnify" };
const R_IKONY = new RegExp(`<[^>]*>|mdi:[a-z0-9-]+|(${Object.keys(EMOJI).join("|")})\\uFE0F?`, "gu");
const ikony = (html) => html.replace(R_IKONY, (m, e) => (m[0] == "<" ? m : `<ha-icon class="ik" icon="${e ? "mdi:" + EMOJI[e] : m}"></ha-icon>`));
let OSOBY = { spolocny: ["Spoločný", "100,116,139"] }, VYZDV = [], KAM = { ine: ["📍", "Iné", "100,116,139"] };
const NEZNAMA = ["", "100,116,139"];
const os = (k) => OSOBY[k] || NEZNAMA;
const senzor = (h, druh) => {  // podľa atribútu, nie názvu – entitu si môže každý premenovať
  const c = (senzor.c = senzor.c || {}), je = (s) => s && s.attributes.integracia == "baliky_sk" && s.attributes.druh == druh;
  if (!je(h.states[c[druh]])) c[druh] = Object.keys(h.states).find((e) => e.startsWith("sensor.") && je(h.states[e]));
  return h.states[c[druh]];
};
const nacitajLudi = (st) => {
  const a = st && st.attributes; if (!a || !a.osoby) return;
  OSOBY = Object.fromEntries(a.osoby.map((o) => [o.id, [o.meno, o.farba.join(",")]]));
  VYZDV = a.osoby.filter((o) => o.vyzdvihuje).map((o) => o.id);
  KAM = Object.fromEntries(a.miesta.map((m) => [m.id, [m.ikona, m.nazov, m.farba.join(",")]]));
};
// objednávka priamo v appke dopravcu (len HA appka na Androide); ak appka chýba, otvorí sa web
const APPKY = { alza: "cz.alza.eshop" };
const appka = (b) => {
  const a = APPKY[b.dopravca_kod];
  if (!a || !b.link || !b.link.startsWith("https://") || !/Android/i.test(navigator.userAgent)) return "";
  return `<a class="ab" href="${esc(`intent://${b.link.slice(8)}#Intent;scheme=https;package=${a};S.browser_fallback_url=${encodeURIComponent(b.link)};end`)}" title="Otvoriť objednávku v appke"><ha-icon icon="mdi:package-variant"></ha-icon><span>Objednávka v appke</span></a>`;
};
const DOPRAVCA = { auto: "Automaticky", packeta: "Packeta", posta: "Slovenská pošta", sps: "SPS", dpd: "DPD", gls: "GLS", dhl: "DHL", chronopost: "Chronopost", alza: "Alza (objednávka)", ine: "Iný" };
const PRIPOM = { predvolene: "Predvolené (podľa nastavenia)", pracovne: "Každý pracovný deň", denne: "Každý deň", pred_lehotou: "3–0 dní pred koncom lehoty", vypnute: "Vypnuté" };
const FARBA = { odniest: "249,115,22", na_vydajnom_mieste: "34,197,94", dorucuje_sa: "245,158,11", na_ceste: "14,165,233", pripravuje_sa: "148,163,184", neznamy: "148,163,184", chyba: "239,68,68", vratene: "239,68,68", dorucene: "100,116,139", zrusene: "100,116,139" };
// natívny skener appky Home Assistant (Android/iOS) – neopúšťa appku, takže ju systém nezavrie
const DET_FMT = { qr_code: "QR_CODE", code_128: "CODE_128", ean_13: "EAN_13", ean_8: "EAN_8", upc_a: "UPC_A", upc_e: "UPC_E", code_39: "CODE_39",
  code_93: "CODE_93", itf: "ITF", codabar: "CODABAR", data_matrix: "DATA_MATRIX", aztec: "AZTEC", pdf417: "PDF_417" };
const appSkener = (hass) => { const x = hass && hass.auth && hass.auth.external; return x && x.config && x.config.hasBarCodeScanner && x._commandHandler ? x : null; };
const kamera = { get: () => { try { return localStorage.getItem("baliky_sk_kamera") || "zadna"; } catch (e) { return "zadna"; } }, set: (v) => { try { localStorage.setItem("baliky_sk_kamera", v); } catch (e) {} } };
const zivaOk = () => !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
const appSkenuj = (hass, title, popis) => new Promise((res) => {
  const ext = appSkener(hass);
  if (!ext) return res(undefined);
  if (!ext._commandHandler.__balikySkKody) {
    const prev = ext._commandHandler;
    const h = (m) => {
      if (window.__balikySkCb && (m.command == "bar_code/scan_result" || m.command == "bar_code/aborted")) { try { window.__balikySkCb(m); } catch (e) {} }
      return prev(m);
    };
    h.__balikySkKody = true;
    ext._commandHandler = h;
  }
  window.__balikySkCb = (m) => {
    window.__balikySkCb = null;
    if (m.command == "bar_code/scan_result") {
      try { ext.fireMessage({ type: "bar_code/close" }); } catch (e) {}
      const f = String((m.payload && m.payload.format) || "").toLowerCase();
      res({ text: m.payload.rawValue, format: DET_FMT[f] || "CODE_128" });
    } else res(m.payload && m.payload.reason == "canceled" ? null : "foto");
  };
  ext.fireMessage({ type: "bar_code/scan", payload: { title, description: popis, alternative_option_label: zivaOk() ? "Predná kamera / foto" : "Odfotiť / vybrať obrázok" } });
});
const doPamate = async (f) => {  // súbor z výberu (Android) je čitateľný len kým existuje <input> – hneď ho načítaj
  const buf = await f.arrayBuffer();
  return new Blob([buf], { type: f.type || "application/octet-stream" });
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const datum = (d) => (d ? String(d).slice(0, 10).split("-").reverse().join(".") : "");

class BalikyCard extends HTMLElement {
  setConfig(config) {
    this._cfg = { smer: "prijimam", pridat: false, ...config };
    this._edit = null; // cislo | "__novy__"
    this._form = {};
    this._open = new Set();
    this._busy = false;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (e) => this._klik(e));
      this.shadowRoot.addEventListener("input", (e) => this._vstup(e));
      this.shadowRoot.addEventListener("change", (e) => this._vstup(e));
    }
  }

  set hass(h) {
    this._hass = h;
    const st = senzor(h, "aktivne");
    const hs = senzor(h, "historia");
    const kluc = (st ? st.last_updated + JSON.stringify(st.attributes.baliky || []).length : "x") + (this._cfg.historia && hs ? hs.last_updated : "");
    if (kluc === this._kluc) return;
    this._kluc = kluc;
    nacitajLudi(st);
    if (!this._edit) this._render();
  }

  static getStubConfig() { return { smer: "prijimam", pridat: true }; }
  static getConfigForm() {
    const L = { smer: "Ktoré balíky ukázať", pridat: "Tlačidlo Pridať balík", historia: "Ukázať históriu namiesto zoznamu" };
    return {
      schema: [
        { name: "smer", selector: { select: { mode: "dropdown", options: [{ value: "prijimam", label: "Prichádzajúce a vratky" }, { value: "odosielam", label: "Odoslané a reklamácie" }] } } },
        { name: "pridat", selector: { boolean: {} } },
        { name: "historia", selector: { boolean: {} } },
      ],
      computeLabel: (x) => L[x.name] || x.name,
    };
  }
  getCardSize() { return 6; }
  getGridOptions() { return { columns: "full", rows: "auto" }; }

  _baliky(vsetky) {
    const st = this._hass && senzor(this._hass, "aktivne");
    const z = (st && st.attributes.baliky) || [];
    if (vsetky) return z;
    const odosl = this._cfg.smer == "odosielam";
    return z.filter((b) => (!b.prevzate && (b.vratka ? !odosl : (b.smer == "odosielam") == odosl)) || (odosl && (b.caka_peniaze || b.caka_reklamacia)));
  }

  _skupina(b) {
    const m = (b.miesto || "").toLowerCase();
    if (b.caka_peniaze) return ["Čaká na vrátenie peňazí", "mdi:cash-refund", "22,163,74"];
    if (b.caka_reklamacia) return ["Reklamácie – čaká sa na vybavenie", "mdi:tools", "234,88,12"];
    if (b.reklamacia) return ["Reklamácie – na ceste k predajcovi", "mdi:tools", "14,165,233"];
    if (b.vratka && b.stav != "odniest") return ["Vratky – na ceste do e-shopu", "mdi:keyboard-return", "14,165,233"];
    if (b.vratka) return ["Vratky – treba odniesť", "mdi:keyboard-return", "249,115,22"];
    if (b.stav == "dorucene") return ["Doručené", "mdi:package-check", "100,116,139"];
    if (!b.miesto) return b.stav == "dorucuje_sa"
      ? [KAM[b.kam] && b.kam != "ine" ? `Kuriér – ${KAM[b.kam][1]}` : "Kuriér vezie", "mdi:truck-fast", "245,158,11"]
      : ["Na ceste", "mdi:truck-delivery", "14,165,233"];
    if (/box|balikomat/.test(m)) return [b.miesto, "mdi:package-variant-closed-check", "34,197,94"];
    if (/pošt|posta/.test(m)) return [b.miesto, "mdi:email-outline", "234,179,8"];
    return [b.miesto, "mdi:storefront-outline", "168,85,247"];
  }

  _pill(txt, rgb) { return `<span class="pill" style="background:rgba(${rgb},.18);color:rgb(${rgb})">${esc(txt)}</span>`; }

  _riadokPeniaze(b) {
    const dni = b.peniaze_dni ?? 0, neskoro = dni >= (b.peniaze_lehota || 14);
    const kto = VYZDV.includes(b.majitel) ? [b.majitel] : VYZDV;
    const tagy = b.majitel && b.majitel != "spolocny" ? this._pill(b.majitel_meno, os(b.majitel)[1]) : "";
    const det = [b.od ? "→ " + b.od : "", (b.zrusene ? "zrušené " : "odovzdané ") + datum(b.prevzate_kedy), b.suma ? b.suma + " €" : ""].filter((x) => x).map(esc).join(" · ");
    const sled = !b.zrusene && b.stav != "odniest" && (b.posledne || []).length;
    const kde = sled ? [`📦 ${b.stav == "dorucene" ? "Doručené do e-shopu" : b.stav_nazov}`, b.stav_text && b.stav_text != b.stav_nazov ? b.stav_text : "", b.miesto].filter((x) => x).map(esc).join(" · ") : b.zrusene && b.stav_text != "Objednávka zrušená" ? esc(b.stav_text) : "";
    const otv = this._open.has(b.cislo);
    let h = `<div class="bal ${this._edit == b.cislo ? "aktivny" : ""}">
      <div class="hlava" data-act="detail" data-c="${esc(b.cislo)}">
        <ha-icon icon="mdi:cash-refund" style="color:rgb(${neskoro ? "239,68,68" : "22,163,74"})"></ha-icon>
        <div class="txt"><div class="nazov">${tagy}${esc(b.nazov)}</div><div class="det">${det}</div>${kde ? `<div class="det" style="opacity:.9">${kde}</div>` : ""}</div>
        <div class="stav"><div style="color:rgb(${neskoro ? "239,68,68" : "22,163,74"})">Čaká na peniaze</div>
          <div class="leh ${neskoro ? "hot" : ""}">${dni == 0 ? (b.zrusene ? "zrušené dnes" : "odovzdané dnes") : dni + (dni == 1 ? " deň" : dni < 5 ? " dni" : " dní")}${neskoro ? " – ozvi sa e-shopu" : ` · pripomeniem po ${b.peniaze_lehota || 14} d`}</div></div>
      </div>
      <div class="akcie">
        <button class="ab" data-act="upravit" data-c="${esc(b.cislo)}" title="Upraviť"><ha-icon icon="mdi:pencil"></ha-icon><span>Upraviť</span></button>
        ${b.link ? `<a class="ab" href="${esc(b.link)}" target="_blank" rel="noopener" title="Sledovať"><ha-icon icon="mdi:open-in-new"></ha-icon><span>Sledovať</span></a>` : ""}
        ${kto.map((k) => `<button class="ab ok" data-act="peniaze" data-k="${k}" data-c="${esc(b.cislo)}" title="${esc(os(k)[0])} potvrdzuje, že peniaze prišli"><ha-icon icon="mdi:cash-check"></ha-icon><span>${kto.length > 1 ? esc(os(k)[0]) + ": " : ""}Peniaze prišli</span></button>`).join("")}
      </div>`;
    if (otv && (b.posledne || []).length)
      h += `<div class="hist">${b.posledne.slice().reverse().map((u) => `<div><b>${esc(String(u.datum).slice(0, 16).replace("T", " "))}</b> ${esc(u.text)}${u.miesto ? ` · ${esc(u.miesto)}` : ""}</div>`).join("")}</div>`;
    if (this._edit == b.cislo) h += this._formular(false);
    return h + `</div>`;
  }

  _riadokReklamacia(b) {
    const dni = b.reklamacia_dni ?? 0, zost = 30 - dni, neskoro = zost <= 5;
    const farba = zost < 0 ? "239,68,68" : neskoro ? "245,158,11" : "234,88,12";
    const tagy = (b.majitel && b.majitel != "spolocny" ? this._pill(b.majitel_meno, os(b.majitel)[1]) : "") + (b.rma ? this._pill("RMA " + b.rma, "100,116,139") : "");
    const det = [b.od ? "→ " + b.od : "", b.dopravca, b.cislo.startsWith("M") ? "" : b.cislo].filter((x) => x).map(esc).join(" · ");
    const leh = zost < 0 ? `lehota prešla pred ${-zost} d – žiadaj odstúpenie / peniaze` : zost == 0 ? "dnes končí 30-dňová lehota" : `doručené pred ${dni} d · lehota ešte ${zost} d`;
    const otv = this._open.has(b.cislo);
    const V = [["opravene", "mdi:wrench-check", "Opravené"], ["vymenene", "mdi:swap-horizontal", "Vymenené"], ["peniaze", "mdi:cash-check", "Peniaze"], ["zamietnute", "mdi:close-circle-outline", "Zamietnutá"]];
    let h = `<div class="bal ${this._edit == b.cislo ? "aktivny" : ""}">
      <div class="hlava" data-act="detail" data-c="${esc(b.cislo)}">
        <ha-icon icon="mdi:tools" style="color:rgb(${farba})"></ha-icon>
        <div class="txt"><div class="nazov">${tagy}${esc(b.nazov)}</div><div class="det">${det}</div></div>
        <div class="stav"><div style="color:rgb(${farba})">Čaká na vybavenie</div>
          <div class="leh ${neskoro ? "hot" : ""}">${esc(leh)}</div></div>
      </div>
      <div class="akcie">
        <button class="ab" data-act="upravit" data-c="${esc(b.cislo)}" title="Upraviť"><ha-icon icon="mdi:pencil"></ha-icon><span>Upraviť</span></button>
        ${b.link ? `<a class="ab" href="${esc(b.link)}" target="_blank" rel="noopener" title="Sledovať"><ha-icon icon="mdi:open-in-new"></ha-icon><span>Sledovať</span></a>` : ""}
        ${V.map(([k, ic, t]) => `<button class="ab ${k == "zamietnute" ? "" : "ok"}" data-act="reklamacia" data-v="${k}" data-c="${esc(b.cislo)}" title="Reklamácia vybavená: ${t}"><ha-icon icon="${ic}"></ha-icon><span>${t}</span></button>`).join("")}
      </div>`;
    if (otv && (b.posledne || []).length)
      h += `<div class="hist">${b.posledne.slice().reverse().map((u) => `<div><b>${esc(String(u.datum).slice(0, 16).replace("T", " "))}</b> ${esc(u.text)}${u.miesto ? ` · ${esc(u.miesto)}` : ""}</div>`).join("")}</div>`;
    if (this._edit == b.cislo) h += this._formular(false);
    return h + `</div>`;
  }

  _riadok(b) {
    if (b.caka_peniaze) return this._riadokPeniaze(b);
    if (b.caka_reklamacia) return this._riadokReklamacia(b);
    const c = FARBA[b.stav] || "148,163,184";
    const odosl = b.smer == "odosielam";
    const det = (b.vratka ? [b.dopravca, b.od ? "→ " + b.od : "", b.cislo.startsWith("M") ? "" : b.cislo, b.miesto]
      : [b.dopravca, b.cislo.startsWith("M") ? "" : b.cislo, b.stav_text && b.stav_text != b.stav_nazov ? b.stav_text : ""]).filter((x) => x).map(esc).join(" · ");
    const tagy = (b.majitel && b.majitel != "spolocny" ? this._pill(b.majitel_meno, os(b.majitel)[1]) : "") +
      (b.vyzdvihne ? this._pill("🙋 " + b.vyzdvihne_meno, os(b.vyzdvihne)[1]) : "") +
      (b.reklamacia ? this._pill("🛠️ Reklamácia" + (b.rma ? " " + b.rma : ""), "234,88,12") : "");
    let lehota = "";
    if (b.ulozene_do) {
      const d = b.dni_do_konca;
      lehota = d === 0 ? `<div class="leh hot">dnes posledný deň</div>` : d === 1 ? `<div class="leh hot">zajtra posledný deň</div>` : `<div class="leh">do ${datum(b.ulozene_do)}</div>`;
    } else if (b.ocakavane && !["dorucene", "na_vydajnom_mieste"].includes(b.stav) && !b.prevzate) {
      lehota = `<div class="leh">📅 ${datum(b.ocakavane)}</div>`;
    }
    const otv = this._open.has(b.cislo);
    let h = `<div class="bal ${this._edit == b.cislo ? "aktivny" : ""}">
      <div class="hlava" data-act="detail" data-c="${esc(b.cislo)}">
        <ha-icon icon="${esc(b.ikona)}" style="color:rgb(${c})"></ha-icon>
        <div class="txt"><div class="nazov">${tagy}${esc(b.nazov)}</div><div class="det">${det}</div></div>
        <div class="stav"><div style="color:rgb(${c})">${esc(b.stav_nazov)}</div>${lehota}</div>
      </div>`;
    if (b.pin) h += `<div class="pin"><span class="pl">${b.vratka ? "🔑 Kód" : "🔑 PIN"}</span><span class="pv">${esc(b.pin)}</span>${b.pin_kod ? `<img src="${b.pin_kod}" alt="" data-act="kod" data-t="${esc(b.pin)}" title="Ťukni – zväčšiť">` : b.pin_typ == "qr" ? `<span class="qr" data-qr="${esc(b.pin)}" data-act="kod" data-t="${esc(b.pin)}" title="Ťukni – zväčšiť"></span>` : ""}</div>`
      + (b.pin_rada ? `<div class="hint">${esc(b.pin_rada)}</div>` : "");
    else if (b.heslo) h += `<div class="pin"><span class="pl">🔑 Heslo</span><span class="pv">${esc(b.heslo)}</span></div>`;
    else if (b.stav == "na_vydajnom_mieste" && !odosl) h += `<div class="hint">🔑 PIN nie je zadaný – ak ho máš, doplň ho cez ✏️ (nie je povinný)</div>`;
    if (b.heslo || b.odkaz) h += `<div class="hint">🤝 Zdieľaná zásielka Packeta${b.heslo && b.pin ? ` · heslo <b>${esc(b.heslo)}</b>` : b.heslo ? " · na výdajnom mieste povedz heslo" : ""}${b.pin ? ` · kód do Z-BOXu <b>${esc(b.pin)}</b>` : ""}${b.odkaz ? ` · <a href="${esc(b.odkaz)}" target="_blank" rel="noopener">otvoriť v Packete</a>` : ""}</div>`;
    if (b.cislo_kod) h += `<div class="pin ck"><span class="pl">📦 Zásielka</span><img src="${b.cislo_kod}" alt="${esc(b.cislo)}" data-act="kod" data-t="${esc(b.cislo)}" title="Ťukni – zväčšiť"></div><div class="hint">📷 Pri podaní na pošte ukáž tento čiarový kód (číslo ${esc(b.cislo)})${b.pin ? " · v BalíkoBOXe použi kód vyššie" : ""}</div>`;
    if (b.obrazok) h += `<div class="obr"><img data-obr="${esc(b.obrazok)}" data-act="zvacsit" alt="QR / obrázok" title="Ťukni – na celú obrazovku"><span>📷 ťukni = na celú obrazovku</span></div>`;
    else if (b.vratka && !b.pin) h += `<div class="hint">↩️ Doplň kód alebo nahraj QR cez ✏️</div>`;
    if (b.kurier && !b.prevzate && b.adresa) {
      // adresa je známa z e-mailu dopravcu – bez výberu, len informácia
      const k = KAM[b.kam];
      h += `<div class="hint">🚚 Kuriér príde: ${k && b.kam != "ine" ? `<b>${esc(k[0])} ${esc(k[1])}</b> · ` : ""}${esc(b.adresa)}</div>`;
    } else if (b.kurier && !b.prevzate) {
      h += `<div class="kam"><span class="kl">🚚 Kuriér príde:</span>${Object.entries(KAM).map(([k, [ik, t, rgb]]) => {
        const on = b.kam == k;
        return `<button class="kb ${on ? "on" : ""}" style="${on ? `background:rgb(${rgb});color:#fff;border-color:rgb(${rgb})` : ""}" data-act="kam" data-k="${k}" data-c="${esc(b.cislo)}">${esc(ik)} ${esc(t)}</button>`;
      }).join("")}${b.kam ? "" : `<span class="kn">nevedno</span>`}</div>`
        ;
    }
    // akcie
    h += `<div class="akcie">
      <button class="ab" data-act="upravit" data-c="${esc(b.cislo)}" title="Upraviť"><ha-icon icon="mdi:pencil"></ha-icon><span>Upraviť</span></button>`;
    if (!odosl || b.vratka) {
      for (const k of VYZDV) {
        const ak = b.vyzdvihne == k;
        const rgb = os(k)[1];
        h += `<button class="ab ${ak ? "on" : ""}" style="${ak ? `background:rgb(${rgb});color:#fff` : ""}" data-act="vyzdvihne" data-k="${k}" data-c="${esc(b.cislo)}" title="${b.vratka ? "Odnesie" : "Vyzdvihne"} ${esc(os(k)[0])}"><ha-icon icon="mdi:hand-back-right"></ha-icon><span>${esc(os(k)[0])}</span></button>`;
      }
    }
    h += `<button class="ab ok" data-act="prevzate" data-c="${esc(b.cislo)}" title="${b.reklamacia ? "Predajca reklamáciu prevzal – začne bežať 30-dňová lehota" : odosl ? "Vybavené" : "Prevzaté"}"><ha-icon icon="mdi:check-bold"></ha-icon><span>${b.reklamacia ? "Odovzdané predajcovi" : b.vratka ? "Odovzdané" : odosl ? "Hotovo" : "Prevzaté"}</span></button>`;
    if (b.link) h += `<a class="ab" href="${esc(b.link)}" target="_blank" rel="noopener" title="Sledovať"><ha-icon icon="mdi:open-in-new"></ha-icon><span>Sledovať</span></a>`;
    h += appka(b);
    if (!odosl && !b.vratka) h += `<button class="ab" data-act="storno" data-c="${esc(b.cislo)}" title="Zrušiť objednávku"><ha-icon icon="mdi:cancel"></ha-icon><span>Zrušiť objednávku</span></button>`;
    h += `</div>`;
    if (this._edit == "storno:" + b.cislo) h += this._stornoPanel();
    if (otv && (b.posledne || []).length) {
      h += `<div class="hist">${b.posledne.slice().reverse().map((u) => `<div><b>${esc(String(u.datum).slice(0, 16).replace("T", " "))}</b> ${esc(u.text)}${u.miesto ? ` · ${esc(u.miesto)}` : ""}</div>`).join("")}
        <div class="pr">🔔 ${esc(PRIPOM[b.pripomienky] || "")}${b.pripomienky == "predvolene" ? "" : ""}${b.pripomenut_dnes ? " · dnes pripomeniem" : ""}</div></div>`;
    }
    if (this._edit == b.cislo) h += this._formular(false);
    h += `</div>`;
    return h;
  }

  _chips(pole, moznosti, hodn) {
    return `<div class="chips">${moznosti.map(([k, t, rgb]) => `<button class="chip ${hodn == k ? "on" : ""}" style="${hodn == k ? `background:rgb(${rgb});color:#fff` : ""}" data-act="chip" data-f="${pole}" data-v="${k}">${esc(t)}</button>`).join("")}</div>`;
  }

  _penPolia() {
    const f = this._form, p = (k, t, typ, ph) => `<label><span>${t}</span><input type="${typ}" ${typ == "number" ? 'min="1" max="365" inputmode="numeric"' : 'inputmode="decimal"'} data-f="${k}" value="${esc(f[k] ?? "")}" placeholder="${ph}"></label>`;
    return `<div class="dva">${p("peniaze_lehota", "Pripomenúť po (dní)", "number", "14")}${p("suma", "Suma v € (nepovinné)", "text", "")}</div>`;
  }

  _stornoPanel() {
    const f = this._form, maz = f.sposob == "vymazat";
    return `<div class="form">
      <div class="ft">Zrušiť objednávku</div>
      ${this._chips("sposob", [["storno", "Stornovať", "234,88,12"], ["vymazat", "Úplne vymazať", "239,68,68"]], f.sposob)}
      ${maz ? `<div class="info">Balík zmizne aj s PINom a obrázkom, v histórii neostane.</div>` : `<div class="fl">Bola už zaplatená?</div>
      ${this._chips("platba", [["", "Nie", "100,116,139"], ["1", "Áno, sledovať vrátenie peňazí", "22,163,74"]], f.platba)}
      ${f.platba == "1" ? this._penPolia() + `<div class="info">Ostane v Odoslaných ako „Čaká na vrátenie peňazí“, kým nepotvrdíš, že prišli. Potom sa pripomína každé 3 dni.</div>` : `<div class="info">Presunie sa do histórie ako zrušená.</div>`}`}
      <div class="fb">
        <button class="btn ${maz ? "zmazat" : "ulozit"}" data-act="stornuj" ${this._busy ? "disabled" : ""}><ha-icon icon="${maz ? "mdi:delete" : "mdi:cancel"}"></ha-icon>${maz ? "Vymazať" : "Stornovať"}</button>
        <button class="btn" data-act="zrusit"><ha-icon icon="mdi:close"></ha-icon>Späť</button>
      </div>
      ${this._chyba ? `<div class="err">${esc(this._chyba)}</div>` : ""}
    </div>`;
  }

  _formular(novy) {
    const f = this._form;
    const inp = (pole, label, typ = "text", ph = "", sken = false) => `<label><span>${label}</span>${sken ? `<div class="sk-r">` : ""}<input type="${typ}" data-f="${pole}" value="${esc(f[pole] || "")}" placeholder="${esc(ph)}">${sken ? `<button class="skb" data-act="skenovat" data-f="${pole}" title="Naskenovať kód"><ha-icon icon="mdi:barcode-scan"></ha-icon></button></div>` : ""}</label>`;
    const vr = f.smer == "odosielam" && f.vratka == "1";
    const sel = (pole, label, opts) => `<label><span>${label}</span><select data-f="${pole}">${Object.entries(opts).map(([k, t]) => `<option value="${k}" ${f[pole] == k ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
    return `<div class="form">
      <div class="ft">${novy ? "➕ Nový balík" : "✏️ Úprava balíka"}</div>
      ${this._chips("smer", [["prijimam", "📥 Prijímam", "14,165,233"], ["odosielam", "📤 Odosielam", "168,85,247"]], f.smer)}
      ${f.smer == "odosielam" ? this._chips("vratka", [["", "📦 Bežná zásielka", "168,85,247"], ["1", "↩️ Vratka do e-shopu", "249,115,22"], ["r", "🛠️ Reklamácia", "234,88,12"]], f.vratka) : ""}
      ${f.smer == "odosielam" && f.vratka == "r" ? `<div class="info">Reklamácia sa sleduje u dopravcu. Keď ju predajca prevezme, ostane v Odoslaných ako „Čaká na vybavenie“ s 30-dňovou zákonnou lehotou – od 25. dňa príde pripomienka. Vybavenie potvrdíš tlačidlom (opravené / vymenené / peniaze / zamietnutá).</div>${inp("rma", "Číslo reklamácie / RMA (nepovinné)", "text", "napr. 12345")}` : ""}
      ${vr ? `<div class="fl">Vrátenie peňazí</div>${this._chips("peniaze", [["", "Nesledovať", "100,116,139"], ["1", "💶 Sledovať vrátenie peňazí", "22,163,74"]], f.peniaze)}` : ""}
      ${(vr && f.peniaze == "1") || f.zrusene ? this._penPolia() : ""}
      ${vr && f.peniaze == "1" ? `<div class="info">Po „Odovzdané“ ostane vratka v Odoslaných, kým niekto nepotvrdí, že peniaze prišli. Ak nie v nastavenej lehote, príde notifikácia (potom každé 3 dni).</div>` : ""}
      ${vr ? `<div class="info">Vratka sa nesleduje – ukáže sa hore medzi balíkmi, kým ju neodnesieš. Stačí kód/PIN alebo screenshot QR.</div>` : ""}
      ${inp("cislo", vr ? "Číslo vratky (nepovinné)" : "Číslo zásielky", "text", vr ? "" : "napr. Z1234567890, EB…SK", true)}
      ${this._skenInfo ? `<div class="info sken">${esc(this._skenInfo)}</div>` : ""}
      ${inp("nazov", vr ? "Čo vraciam" : "Čo to je", "text", vr ? "napr. Bunda – zlá veľkosť" : "napr. Topánky z Alzy")}
      ${inp("od", vr ? "E-shop (komu sa vracia)" : "Obchod / odosielateľ (nepovinné)", "text", vr ? "napr. Zalando" : "")}
      <div class="dva">${sel("dopravca", vr ? "Kam odniesť (dopravca)" : "Dopravca", novy && !vr ? DOPRAVCA : Object.fromEntries(Object.entries(DOPRAVCA).filter(([k]) => k != "auto" && (!vr || k != "alza"))))}${inp("pin", vr ? "Kód vratky / PIN" : "PIN (nepovinné)", "text", "", true)}</div>
      ${inp("miesto", vr ? "Podacie miesto (nepovinné)" : "Výdajné miesto (nepovinné – inak podľa dopravcu)")}
      <div class="dva">${inp("ulozene_do", vr ? "Vrátiť do" : "Uložené do", "date")}${sel("pripomienky", "Pripomienky", PRIPOM)}</div>
      <div class="fl">Obrázok – QR kód / screenshot (nepovinné)</div>
      <div class="obrf">
        ${this._obrNahlad ? `<img src="${this._obrNahlad}" alt="">` : (!this._obrZmazat && this._obrPovodny) ? `<img data-obr="${esc(this._obrPovodny)}" alt="">` : ""}
        <label class="btn subor"><ha-icon icon="mdi:image-plus"></ha-icon>${this._obrNahlad || (!this._obrZmazat && this._obrPovodny) ? "Zmeniť" : "Vybrať obrázok"}<input type="file" accept="image/*" class="obrvstup" hidden></label>
        ${this._obrNahlad || (!this._obrZmazat && this._obrPovodny) ? `<button class="btn" data-act="obrpreč"><ha-icon icon="mdi:image-remove"></ha-icon>Odstrániť</button>` : ""}
      </div>
      ${f.smer == "odosielam" || f.adresa ? "" : `<div class="fl">Kam príde kuriér (len pri doručení kuriérom, nie do boxu)</div>${this._chips("kam", [["", "Nevedno / box", "100,116,139"], ...Object.entries(KAM).map(([k, [ik, t, rgb]]) => [k, ik + " " + t, rgb])], f.kam || "")}`}
      <div class="fl">Čí je balík</div>
      ${this._chips("majitel", Object.entries(OSOBY).map(([k, [t, rgb]]) => [k, t, rgb]), f.majitel)}
      ${f.smer == "odosielam" && !vr ? "" : `<div class="fl">${vr ? "Kto ju odnesie (dostane úlohu)" : "Kto ho vyzdvihne (dostane úlohu)"}</div>${this._chips("vyzdvihne", [["", "Nikto", "100,116,139"], ...VYZDV.map((k) => [k, os(k)[0], os(k)[1]])], f.vyzdvihne)}`}
      <input type="file" accept="image/*" capture="environment" class="skenvstup" hidden>
      <div class="fb">
        <button class="btn ulozit" data-act="ulozit" ${this._busy ? "disabled" : ""}><ha-icon icon="mdi:content-save"></ha-icon>${novy ? "Pridať" : "Uložiť"}</button>
        <button class="btn" data-act="zrusit"><ha-icon icon="mdi:close"></ha-icon>Zrušiť</button>
        ${novy ? "" : `<button class="btn zmazat" data-act="zmazat"><ha-icon icon="mdi:delete"></ha-icon>Zmazať</button>`}
      </div>
      ${this._chyba ? `<div class="err">${esc(this._chyba)}</div>` : ""}
    </div>`;
  }

  _historia() {
    const st = senzor(this._hass, "aktivne"), hs = senzor(this._hass, "historia");
    const prevz = ((st && st.attributes.baliky) || []).filter((b) => b.prevzate).map((b) => ({ ...b, prevzate_kedy: b.dorucene_kedy || b.prevzate_kedy || b.zmena || "", kedy_od_dopravcu: !!b.dorucene_kedy, _aktivny: true }));
    let z = prevz.concat((hs && hs.attributes.baliky) || []);
    const q = (this._hladat || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    if (q) z = z.filter((b) => [b.nazov, b.cislo, b.od, b.dopravca, b.miesto, b.majitel_meno].join(" ").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").includes(q));
    if (this._osoba) z = z.filter((b) => b.majitel == this._osoba);
    z.sort((a, b) => ((b.prevzate_kedy || b.archivovane || "") > (a.prevzate_kedy || a.archivovane || "") ? 1 : -1));
    const NA_STRANU = 5, vsetko = z.length, stran = Math.max(1, Math.ceil(vsetko / NA_STRANU));
    const strana = Math.min(Math.max(0, this._strana || 0), stran - 1);
    this._strana = strana;
    z = z.slice(strana * NA_STRANU, (strana + 1) * NA_STRANU);
    const MES = ["január", "február", "marec", "apríl", "máj", "jún", "júl", "august", "september", "október", "november", "december"];
    let out = `<div class="hl"><input class="hladat" type="search" placeholder="Hľadať (názov, číslo, obchod, miesto)…" value="${esc(this._hladat || "")}"></div>
      <div class="chips">${[["", "Všetky balíky", "71,85,105"], ...Object.entries(OSOBY).map(([k, [t, rgb]]) => [k, k == "spolocny" ? "Len spoločné" : t, rgb])].map(([k, t, rgb]) =>
        `<button class="chip ${(this._osoba || "") == k ? "on" : ""}" style="${(this._osoba || "") == k ? `background:rgb(${rgb});color:#fff` : ""}" data-act="hosoba" data-v="${k}">${esc(t)}</button>`).join("")}</div>`;
    if (!vsetko) return out + `<div class="prazdne">${q || this._osoba ? "Nič som nenašiel." : "História je zatiaľ prázdna.<br><small>Prevzaté balíky sa sem presunú.</small>"}</div>`;
    let mes = "";
    out += `<div class="skup">`;
    for (const b of z) {
      const d = (b.prevzate_kedy || b.archivovane || "").slice(0, 10);
      const m = d ? `${MES[+d.slice(5, 7) - 1]} ${d.slice(0, 4)}` : "bez dátumu";
      if (m != mes) { mes = m; out += `<div class="hm">${esc(m)}</div>`; }
      const det = [b.dopravca, b.cislo.startsWith("M") ? "" : b.cislo, b.od, b.miesto].filter((x) => x).map(esc).join(" · ");
      out += `<div class="bal"><div class="hlava">
          <ha-icon icon="${b.zrusene ? "mdi:cancel" : b.smer == "odosielam" ? "mdi:package-up" : "mdi:package-check"}" style="color:rgb(100,116,139)"></ha-icon>
          <div class="txt"><div class="nazov">${b.majitel && b.majitel != "spolocny" ? this._pill(b.majitel_meno, os(b.majitel)[1]) : ""}${esc(b.nazov)}</div><div class="det">${det}</div></div>
          <div class="stav"><div>${datum(d)}${(b.prevzate_kedy || "").length > 15 ? " " + esc(b.prevzate_kedy.slice(11, 16)) : ""}</div><div class="leh">${b.peniaze_vratene ? `💶 Peniaze vrátené ${datum(b.peniaze_vratene)}${b.peniaze_potvrdil && OSOBY[b.peniaze_potvrdil] ? " · " + esc(OSOBY[b.peniaze_potvrdil][0]) : ""}` : b.caka_peniaze ? "💶 Čaká na peniaze" : b.zrusene ? "Zrušené" : b.kedy_od_dopravcu ? (b.smer == "odosielam" ? "📬 Doručené adresátovi" : "Doručené") : esc(b.stav_nazov || "")}</div></div></div>
        <div class="akcie">
          <button class="ab" data-act="hobnovit" data-c="${esc(b.cislo)}"><ha-icon icon="mdi:undo"></ha-icon><span>Vrátiť do zoznamu</span></button>
          ${b.link ? `<a class="ab" href="${esc(b.link)}" target="_blank" rel="noopener"><ha-icon icon="mdi:open-in-new"></ha-icon><span>Sledovať</span></a>` : ""}
          ${b._aktivny ? "" : `<button class="ab del" data-act="hzmazat" data-c="${esc(b.cislo)}"><ha-icon icon="mdi:delete-outline"></ha-icon></button>`}
        </div></div>`;
    }
    out += `</div>`;
    if (stran > 1) out += `<div class="strany">
      <button class="sb" data-act="hstrana" data-v="0" ${strana == 0 ? "disabled" : ""} title="Prvá"><ha-icon icon="mdi:chevron-double-left"></ha-icon></button>
      <button class="sb" data-act="hstrana" data-v="${strana - 1}" ${strana == 0 ? "disabled" : ""}><ha-icon icon="mdi:chevron-left"></ha-icon>Novšie</button>
      <span class="si">${strana + 1} / ${stran}<small>${vsetko} balíkov</small></span>
      <button class="sb" data-act="hstrana" data-v="${strana + 1}" ${strana >= stran - 1 ? "disabled" : ""}>Staršie<ha-icon icon="mdi:chevron-right"></ha-icon></button>
      <button class="sb" data-act="hstrana" data-v="${stran - 1}" ${strana >= stran - 1 ? "disabled" : ""} title="Posledná"><ha-icon icon="mdi:chevron-double-right"></ha-icon></button>
    </div>`;
    return out;
  }

  _render() {
    if (!this._hass || !this.shadowRoot) return;
    if (this._cfg.historia) {
      const f = this.shadowRoot.activeElement && this.shadowRoot.activeElement.classList.contains("hladat");
      const pos = f ? this.shadowRoot.activeElement.selectionStart : 0;
      this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="wrap">${ikony(this._historia())}</div>`;
      if (f) { const i = this.shadowRoot.querySelector(".hladat"); i.focus(); try { i.setSelectionRange(pos, pos); } catch (e) {} }
      return;
    }
    const z = this._baliky();
    const skup = {};
    for (const b of z) { const t = this._skupina(b); (skup[t[0]] = skup[t[0]] || { t, b: [] }).b.push(b); }
    let out = "";
    if (this._cfg.pridat) {
      out += this._edit == "__novy__" ? `<div class="bal aktivny">${this._formular(true)}</div>`
        : `<div class="prow"><button class="pridat" data-act="novy"><ha-icon icon="mdi:package-variant-plus"></ha-icon>Pridať balík</button>
           <button class="pridat sken" data-act="novysken" title="Pridať naskenovaním čiarového/QR kódu"><ha-icon icon="mdi:barcode-scan"></ha-icon>Skenovať</button></div>`;
    }
    if (!z.length) {
      out += `<div class="prazdne">${this._cfg.smer == "odosielam" ? "Žiadne odoslané balíky<br><small>Pri pridaní zvoľ „Odosielam“.</small>" : "Žiadne balíky na ceste 🎉<br><small>Pridaj číslo, vlož SMS alebo príde z e-mailu.</small>"}</div>`;
    }
    for (const [nazov, g] of Object.entries(skup)) {
      const [, ikona, rgb] = g.t;
      const geo = g.b.map((b) => this._hass.states["geo_location.baliky_sk_" + b.cislo.toLowerCase()]).find((x) => x);
      out += `<div class="skup"><div class="sh" style="background:linear-gradient(135deg, rgba(${rgb},.95), rgba(${rgb},.72))">
        <ha-icon icon="${ikona}"></ha-icon><div class="sn">${esc(nazov)}</div><div class="sk">${g.b.length} ks${geo && !isNaN(parseFloat(geo.state)) ? ` · ${esc(geo.state)} km` : ""}</div></div>
        ${g.b.map((b) => this._riadok(b)).join("")}</div>`;
    }
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="wrap">${ikony(out)}</div>`;
    this._qrKody();
    this._nacitajObr();
  }

  // ---------- obrázky ----------
  async _url(n) {
    const c = (window.__balikySkObr = window.__balikySkObr || {});
    if (c[n] && c[n].do > Date.now()) return c[n].url;
    const r = await this._hass.callWS({ type: "auth/sign_path", path: `/api/baliky_sk/obrazok/${n}`, expires: 3600 * 6 });
    c[n] = { url: r.path, do: Date.now() + 3600 * 5 * 1000 };
    return r.path;
  }

  _nacitajObr() {
    for (const img of this.shadowRoot.querySelectorAll("img[data-obr]")) {
      const n = img.dataset.obr;
      this._url(n).then((u) => { img.src = u; }).catch(() => { img.alt = "obrázok sa nepodarilo načítať"; });
    }
  }

  async _vyberObr(file) {
    try {
      let blob = file;
      const ok = /^image\/(jpeg|png|webp)$/.test(file.type);
      if (!ok || file.size > 2.5 * 1024 * 1024) {  // zmenšiť / prekódovať (HEIC, veľké fotky)
        const url = URL.createObjectURL(file);
        const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
        const k = Math.min(1, 2000 / Math.max(img.naturalWidth, img.naturalHeight));
        const cv = document.createElement("canvas");
        cv.width = Math.round(img.naturalWidth * k); cv.height = Math.round(img.naturalHeight * k);
        const ctx = cv.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, cv.width, cv.height); ctx.drawImage(img, 0, 0, cv.width, cv.height);
        URL.revokeObjectURL(url);
        blob = await new Promise((r) => cv.toBlob(r, "image/jpeg", 0.9));
      }
      this._obrBlob = blob;
      this._obrZmazat = false;
      if (this._obrNahlad) URL.revokeObjectURL(this._obrNahlad);
      this._obrNahlad = URL.createObjectURL(blob);
      this._chyba = "";
      const t = await this._dekoduj(blob).catch(() => null);
      if (t) this._pouziKod(t, null, true);
    } catch (e) {
      this._chyba = "Obrázok sa nepodarilo načítať.";
    }
    this._render();
  }

  async _nahrajObr(cislo) {
    const r = await this._hass.fetchWithAuth(`/api/baliky_sk/nahrat/${encodeURIComponent(cislo)}`,
      { method: "POST", body: this._obrBlob, headers: { "Content-Type": this._obrBlob.type || "image/jpeg" } });
    if (!r.ok) throw new Error("nahratie obrázka zlyhalo (" + r.status + ")");
  }

  async _qrKody() {
    const el = [...this.shadowRoot.querySelectorAll("[data-qr]")];
    if (!el.length) return;
    try {
      const Z = await this._zxing();
      const w = new Z.BrowserQRCodeSvgWriter();
      for (const e of el) {
        const svg = w.write(e.dataset.qr, 132, 132);
        e.replaceChildren(svg);
      }
    } catch (e) { /* QR sa nepodarilo – ostane len PIN */ }
  }

  // ---------- skenovanie kódov ----------
  _zxing() {
    if (window.ZXing) return Promise.resolve(window.ZXing);
    if (!window.__balikySkZx) window.__balikySkZx = new Promise((res, rej) => {
      const sc = document.createElement("script");
      sc.src = `${BAZA}/zxing.min.js?v=0.21.3`;
      sc.onload = () => (window.ZXing ? res(window.ZXing) : rej(new Error("ZXing"))); sc.onerror = rej;
      document.head.appendChild(sc);
    });
    return window.__balikySkZx;
  }

  _citac(Z) {
    const h = new Map();
    h.set(Z.DecodeHintType.TRY_HARDER, true);
    return new Z.BrowserMultiFormatReader(h);
  }

  async _dekoduj(blob) {
    if ("BarcodeDetector" in window) {  // natívne (Chrome Android) – rýchle
      try {
        const bmp = await createImageBitmap(blob);
        const r = await new window.BarcodeDetector().detect(bmp);
        if (r && r.length) return r[0].rawValue;
      } catch (e) {}
    }
    const Z = await this._zxing();
    const url = URL.createObjectURL(blob);
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
      for (const max of [1600, 1000, 2400]) {  // rôzne mierky – fotky z mobilu sú veľké
        const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
        const cv = document.createElement("canvas");
        cv.width = Math.round(img.naturalWidth * k); cv.height = Math.round(img.naturalHeight * k);
        const ctx = cv.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, cv.width, cv.height); ctx.drawImage(img, 0, 0, cv.width, cv.height);
        try { return (await this._citac(Z).decodeFromImageUrl(cv.toDataURL("image/png"))).getText(); } catch (e) {}
        if (k == 1) break;
      }
      return null;
    } finally { URL.revokeObjectURL(url); }
  }

  // z obsahu kódu (aj URL) vyber číslo zásielky
  _cisloZKodu(t) {
    const s = String(t).trim(), u = s.toUpperCase();
    const vz = [/\bZ\d{10}\b/, /\b(JJD\d{14,20}|JVGL\d{8,20})\b/, /\b[A-Z]{2}\d{9}[A-Z]{2}\b/, /\b\d{14}\b/, /\b\d{10,12}\b/];
    for (const r of vz) { const m = u.match(r); if (m) return m[0]; }
    if (/^[A-Z0-9-]{6,30}$/.test(u)) return u.replace(/-/g, "");
    return "";
  }

  _pouziKod(t, pole, zObrazka = false) {
    const f = this._form, s = String(t).trim();
    const cislo = this._cisloZKodu(s);
    const kratky = /^[A-Za-z0-9 -]{3,16}$/.test(s);
    if (pole == "pin" || (!pole && !cislo && kratky)) {
      if (pole || !f.pin) { f.pin = s.replace(/[\s-]/g, "").toUpperCase(); this._skenInfo = `✅ Kód načítaný: ${f.pin}`; }
    } else if (cislo && (pole == "cislo" || !f.cislo)) {
      f.cislo = cislo;
      if (f.dopravca == "auto" || !f.dopravca) f.dopravca = "auto";
      this._skenInfo = `✅ Číslo zásielky: ${cislo}`;
    } else if (pole == "cislo" && kratky) {
      f.cislo = s.replace(/[\s-]/g, "").toUpperCase();
      this._skenInfo = `✅ Načítané: ${f.cislo}`;
    } else if (zObrazka) {
      this._skenInfo = `V obrázku je kód: ${s.slice(0, 80)}${s.length > 80 ? "…" : ""} (obrázok sa uloží, pri balíku ho ukážeš na celú obrazovku)`;
    } else if (pole) {
      this._skenInfo = `Kód obsahuje: ${s.slice(0, 80)}${s.length > 80 ? "…" : ""} – nevyzerá ako číslo zásielky ani PIN.`;
    }
    if (!zObrazka && s.length > 16 && !cislo && this._skenBlob && !this._obrBlob && !this._obrPovodny) {
      // dlhý QR (napr. vratka) – nestačí text, ulož fotku ako obrázok
      this._obrBlob = this._skenBlob; this._obrNahlad = URL.createObjectURL(this._skenBlob);
      this._skenInfo += " · fotku som priložil ako obrázok";
    }
    this._render();
  }

  _skenuj(pole) {
    this._skenPole = pole; this._skenBlob = null;
    if (appSkener(this._hass) && !(kamera.get() == "predna" && zivaOk())) {
      appSkenuj(this._hass, "Skenovať kód", pole == "pin" ? "Namier na kód / PIN" : "Namier na čiarový kód zásielky alebo QR").then((r) => {
        if (r && r.text) this._pouziKod(r.text, pole);
        else if (r == "foto") { if (zivaOk() && !this._bezKamery) this._skenNazivo(pole); else { const i = this.shadowRoot.querySelector(".skenvstup"); if (i) { i.value = ""; i.click(); } } }
      });
      return;
    }
    if (!this._bezKamery && zivaOk()) return this._skenNazivo(pole);
    const i = this.shadowRoot.querySelector(".skenvstup");
    if (i) { i.value = ""; i.click(); }
  }

  async _skenFoto(file) {
    this._skenInfo = "⏳ Hľadám kód na fotke…"; this._render();
    try {
      const t = await this._dekoduj(file);
      this._skenBlob = file;
      if (t) this._pouziKod(t, this._skenPole);
      else { this._skenInfo = "❌ Kód som na fotke nenašiel – skús bližšie, ostro a bez odleskov."; this._render(); }
    } catch (e) { this._skenInfo = "❌ Skenovanie zlyhalo: " + (e.message || e); this._render(); }
  }

  async _skenNazivo(pole) {
    const o = document.createElement("div");
    o.style.cssText = "position:fixed;inset:0;z-index:99999;background:#000;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px";
    o.innerHTML = `<video playsinline muted style="width:100%;max-height:75vh;object-fit:cover${kamera.get() == "predna" ? ";transform:scaleX(-1)" : ""}"></video>
      <div style="color:#fff;font:600 14px sans-serif">Namier na čiarový alebo QR kód</div>
      <div style="display:flex;gap:10px"><button data-x="otoc" style="padding:10px 14px;border:none;border-radius:10px;font:600 14px sans-serif">${kamera.get() == "predna" ? "Zadná" : "Predná"}</button><button data-x="foto" style="padding:10px 14px;border:none;border-radius:10px;font:600 14px sans-serif">Odfotiť</button>
      <button data-x="zrus" style="padding:10px 14px;border:none;border-radius:10px;font:600 14px sans-serif">Zrušiť</button></div>`;
    document.body.appendChild(o);
    let citac = null, hotovo = false;
    const koniec = () => { hotovo = true; try { citac && citac.reset(); } catch (e) {} o.remove(); };
    o.querySelector('[data-x="otoc"]').onclick = () => { kamera.set(kamera.get() == "predna" ? "zadna" : "predna"); koniec(); this._skenNazivo(pole); };
    o.querySelector('[data-x="zrus"]').onclick = koniec;
    o.querySelector('[data-x="foto"]').onclick = () => { koniec(); const i = this.shadowRoot.querySelector(".skenvstup"); if (i) { i.value = ""; i.click(); } };
    try {
      const Z = await this._zxing();
      if (hotovo) return;
      citac = this._citac(Z);
      await citac.decodeFromConstraints({ video: { facingMode: kamera.get() == "predna" ? "user" : "environment" } }, o.querySelector("video"), (res) => {
        if (res && !hotovo) { koniec(); this._pouziKod(res.getText(), pole); }
      });
      if (hotovo) citac.reset();
    } catch (e) {
      koniec();
      this._bezKamery = true;  // ďalší pokus pôjde cez fotku
      this._skenInfo = "❌ Živá kamera nie je dostupná – ťukni na skener znova a kód odfoť."; this._render();
    }
  }

  // čiarový / QR kód na celú obrazovku; dlhý kód na výškovom displeji sa otočí na šírku
  _kodVelky(el) {
    let src = el.tagName == "IMG" ? el.src : "";
    const svg = el.querySelector && el.querySelector("svg");
    if (!src && svg) src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(svg));
    if (!src) return;
    const o = document.createElement("div");
    o.style.cssText = "position:fixed;inset:0;z-index:99999;background:#fff;display:flex;align-items:center;justify-content:center;cursor:pointer;overflow:hidden";
    const img = new Image();
    img.onload = () => {
      const W = innerWidth, H = innerHeight, pomer = img.naturalWidth / Math.max(1, img.naturalHeight);
      const otoc = pomer > 1.6 && H > W * 1.15;       // dlhý kód + telefón na výšku
      const dl = otoc ? H : W, kr = otoc ? W : H;      // dostupná dĺžka / šírka po otočení
      let w = dl * 0.92, h = w / pomer;
      if (h > kr * 0.7) { h = kr * 0.7; w = h * pomer; }
      o.innerHTML = `<div style="display:flex;flex-direction:column;align-items:center;gap:14px;${otoc ? "transform:rotate(90deg);" : ""}">
        <img src="${src}" style="width:${w}px;height:${h}px;image-rendering:${pomer > 1.6 ? "pixelated" : "auto"}">
        <div style="font:700 ${Math.min(34, w / 12)}px monospace;letter-spacing:.15em;color:#000">${(el.dataset.t || "").replace(/[<>&"]/g, "")}</div>
        <div style="font:500 13px sans-serif;color:#777">Ťukni kamkoľvek pre zatvorenie</div></div>`;
    };
    img.src = src;
    o.addEventListener("click", () => o.remove());
    document.body.appendChild(o);
  }

  async _zvacsi(n) {
    const u = await this._url(n);
    const o = document.createElement("div");
    o.style.cssText = "position:fixed;inset:0;z-index:99999;background:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:12px;box-sizing:border-box;cursor:pointer";
    o.innerHTML = `<img src="${u}" style="max-width:100%;max-height:calc(100% - 40px);object-fit:contain;image-rendering:auto"><div style="margin-top:10px;font:600 14px sans-serif;color:#444">Ťukni kamkoľvek pre zatvorenie</div>`;
    o.addEventListener("click", () => o.remove());
    document.body.appendChild(o);
  }

  _otvorFormular(b) {
    this._chyba = "";
    this._obrBlob = null; this._obrNahlad = ""; this._obrZmazat = false; this._skenInfo = "";
    if (!b) {
      this._edit = "__novy__";
      this._form = { smer: this._cfg.smer, vratka: "", peniaze: "", dopravca: "auto", majitel: "spolocny", vyzdvihne: "", pripomienky: "predvolene" };
      this._obrPovodny = "";
      // nedotknutý formulár sa po 2 min sám zavrie (kiosk / tablet na stene)
      const prazdny = JSON.stringify(this._form);
      clearTimeout(this._zavri);
      this._zavri = setTimeout(() => {
        if (this._edit == "__novy__" && !this._obrBlob && !this._busy && JSON.stringify(this._form) == prazdny) { this._edit = null; this._render(); }
      }, 120000);
    } else {
      this._edit = b.cislo;
      this._form = { cislo: b.cislo.startsWith("M") ? "" : b.cislo, nazov: b.nazov == b.cislo ? "" : b.nazov, dopravca: b.dopravca_kod || "ine",
        pin: b.pin || "", miesto: b.miesto_rucne || "", ulozene_do: String(b.ulozene_do || "").slice(0, 10), pripomienky: b.pripomienky || "predvolene",
        majitel: b.majitel || "spolocny", vyzdvihne: b.vyzdvihne || "", smer: b.smer || "prijimam", vratka: b.vratka ? "1" : b.reklamacia ? "r" : "", rma: b.rma || "", peniaze: b.peniaze ? "1" : "", od: b.od || "", kam: b.kam || "", adresa: b.adresa || "", zrusene: !!b.zrusene, peniaze_lehota: String(b.peniaze_lehota || 14), suma: b.suma || "" };
      this._obrPovodny = b.obrazok || "";
      this._povodny = { ...this._form };
    }
    this._render();
    const prvy = this.shadowRoot.querySelector(".form input");
    if (prvy && !b) prvy.focus();
  }

  _vstup(e) {
    if (e.target.classList && e.target.classList.contains("skenvstup")) {
      if (e.type == "change" && e.target.files && e.target.files[0]) doPamate(e.target.files[0]).then((b) => this._skenFoto(b));
      return;
    }
    if (e.target.classList && e.target.classList.contains("obrvstup")) {
      if (e.type == "change" && e.target.files && e.target.files[0]) doPamate(e.target.files[0]).then((b) => this._vyberObr(b)).catch(() => { this._chyba = "Fotku sa nepodarilo načítať."; this._render(); });
      return;
    }
    if (e.target.classList && e.target.classList.contains("hladat")) {
      if (e.type == "input") { this._hladat = e.target.value; this._strana = 0; this._render(); }
      return;
    }
    const f = e.target.dataset && e.target.dataset.f;
    if (f && this._edit) this._form[f] = e.target.value;
  }

  async _volaj(sluzba, data) {
    await this._hass.callService("baliky_sk", sluzba, data);
  }

  async _klik(e) {
    const el = e.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act, c = el.dataset.c;
    const b = c && !this._cfg.historia ? this._baliky(true).find((x) => x.cislo == c) : null;
    const ja = (this._hass.user && this._hass.user.name) || "";
    try {
      if (act == "hosoba") { this._osoba = el.dataset.v; this._strana = 0; this._render(); return; }
      if (act == "hstrana") { this._strana = +el.dataset.v; this._render(); return; }
      if (act == "hobnovit") { await this._volaj("historia", { cislo: c, akcia: "obnovit" }); return; }
      if (act == "hzmazat") { if (confirm("Natrvalo zmazať z histórie?")) await this._volaj("historia", { cislo: c, akcia: "zmazat" }); return; }
      if (act == "skenovat") { this._skenuj(el.dataset.f); return; }
      if (act == "novysken") { this._otvorFormular(null); this._skenuj("cislo"); return; }
      if (act == "zvacsit") { this._zvacsi(el.dataset.obr); return; }
      if (act == "kod") { this._kodVelky(el); return; }
      if (act == "obrpreč") { this._obrBlob = null; this._obrNahlad = ""; this._obrZmazat = true; this._render(); return; }
      if (act == "detail") { this._open.has(c) ? this._open.delete(c) : this._open.add(c); if (!this._edit) this._render(); }
      else if (act == "novy") this._otvorFormular(null);
      else if (act == "upravit") { if (this._edit == c) { this._edit = null; this._render(); } else this._otvorFormular(b); }
      else if (act == "storno") {
        if (this._edit == "storno:" + c) this._edit = null;
        else { this._chyba = ""; this._edit = "storno:" + c; this._form = { sposob: "storno", platba: "", peniaze_lehota: "14", suma: "" }; }
        this._render();
      }
      else if (act == "stornuj") {
        const f = this._form, cis = this._edit.slice(7);
        const dni = Math.min(365, Math.max(1, parseInt(f.peniaze_lehota) || 14));
        if (f.sposob == "vymazat") { if (!confirm("Naozaj úplne vymazať túto objednávku?")) return; await this._volaj("odstranit", { cislo: cis }); }
        else await this._volaj("stornovat", { cislo: cis, zaplatena: f.platba == "1", lehota: dni, suma: f.platba == "1" ? (f.suma || "").replace("€", "").trim() : "" });
        this._edit = null; this._kluc = null; this._render();
      }
      else if (act == "zrusit") { this._edit = null; this._render(); }
      else if (act == "chip") {
        this._form[el.dataset.f] = el.dataset.v;
        if (el.dataset.f == "vratka" && el.dataset.v == "1" && this._form.dopravca == "auto") this._form.dopravca = "packeta";
        this._render();
      }
      else if (act == "vyzdvihne") {
        const kto = b.vyzdvihne == el.dataset.k ? "nikto" : el.dataset.k;
        await this._volaj("zaukolovat", { cislo: c, kto, od_koho: ja });
      } else if (act == "kam") {
        await this._volaj("upravit", { cislo: c, kam: b.kam == el.dataset.k ? "" : el.dataset.k });
      } else if (act == "peniaze") {
        if (confirm(`Potvrdiť, že peniaze za „${b.nazov}“ prišli (${os(el.dataset.k)[0]})?`)) await this._volaj("peniaze_vratene", { cislo: c, kto: el.dataset.k });
      } else if (act == "reklamacia") {
        const T = { opravene: "opravené", vymenene: "vymenené za nové", peniaze: "vrátené peniaze", zamietnute: "zamietnutá" };
        if (confirm(`Reklamácia „${b.nazov}“ vybavená – ${T[el.dataset.v]}?`)) await this._volaj("reklamacia_vybavena", { cislo: c, vysledok: el.dataset.v, kto: Object.keys(OSOBY).find((k) => k != "spolocny" && os(k)[0].toLowerCase() == ja.toLowerCase()) || "" });
      } else if (act == "prevzate") {
        if (b.reklamacia) { if (confirm(`Reklamácia „${b.nazov}“ je odovzdaná predajcovi?\n\nNie je to vybavenie – ostane v „Čaká na vybavenie“ a začne bežať 30-dňová lehota. Vybavenie potvrdíš neskôr tlačidlom Opravené / Vymenené / Peniaze / Zamietnutá.`)) await this._volaj("prevzate", { cislo: c }); }
        else if (confirm(`Označiť „${b.nazov}“ ako ${b.vratka ? "odovzdanú vratku" + (b.peniaze ? " (ostane v Odoslaných, kým nepotvrdíte vrátenie peňazí)" : "") : b.smer == "odosielam" ? "vybavený" : "prevzatý"}?`)) await this._volaj("prevzate", { cislo: c });
      } else if (act == "zmazat") {
        if (confirm(`Naozaj zmazať balík „${this._form.nazov || this._edit}“?`)) {
          await this._volaj("odstranit", { cislo: this._edit });
          this._edit = null; this._kluc = null; this._render();
        }
      } else if (act == "ulozit") await this._uloz();
    } catch (err) {
      this._chyba = "Chyba: " + (err.message || err);
      if (this._edit) this._render(); else alert(this._chyba);
    }
  }

  async _uloz() {
    const f = this._form;
    const cislo = (f.cislo || "").replace(/\s/g, "").toUpperCase();
    this._busy = true; this._chyba = "";
    try {
      if (this._edit == "__novy__") {
        const vr = f.smer == "odosielam" && f.vratka == "1";
        if (!cislo && !f.nazov) { this._chyba = vr ? "Zadaj aspoň čo vraciaš." : "Zadaj číslo zásielky alebo aspoň názov."; return; }
        const res = await this._hass.callWS({ type: "call_service", domain: "baliky_sk", service: "pridat", return_response: true,
          service_data: { cislo, nazov: f.nazov || "", od: f.od || "", dopravca: f.dopravca || "auto", miesto: f.miesto || "", smer: f.smer, majitel: f.majitel, pin: f.pin || "", vratka: vr, peniaze: vr && f.peniaze == "1",
            reklamacia: f.smer == "odosielam" && f.vratka == "r", rma: f.smer == "odosielam" && f.vratka == "r" ? (f.rma || "") : "" } });
        const nc = res && res.response && res.response.cislo;
        const nb = nc ? { cislo: nc } : null;
        if (nb) {
          if (this._obrBlob) await this._nahrajObr(nb.cislo);
          const extra = {};
          if (f.ulozene_do) extra.ulozene_do = f.ulozene_do;
          if (f.pripomienky && f.pripomienky != "predvolene") extra.pripomienky = f.pripomienky;
          if (f.kam && f.smer != "odosielam") extra.kam = f.kam;
          if (vr && f.peniaze == "1") { if (parseInt(f.peniaze_lehota) > 0) extra.peniaze_lehota = Math.min(365, parseInt(f.peniaze_lehota)); if (f.suma) extra.suma = f.suma; }
          if (Object.keys(extra).length) await this._volaj("upravit", { cislo: nb.cislo, ...extra });
          if (f.vyzdvihne && (f.smer != "odosielam" || vr)) await this._volaj("zaukolovat", { cislo: nb.cislo, kto: f.vyzdvihne, od_koho: (this._hass.user && this._hass.user.name) || "" });
        }
      } else {
        const p = this._povodny || {}, d = { cislo: this._edit };
        for (const k of ["nazov", "od", "dopravca", "pin", "miesto", "ulozene_do", "pripomienky", "majitel", "smer", "kam"]) if ((f[k] || "") != (p[k] || "")) d[k] = f[k] || "";
        const vr = f.smer == "odosielam" && f.vratka == "1";
        if (vr != (p.vratka == "1")) d.vratka = vr;
        if (vr && (f.peniaze == "1") != (p.peniaze == "1")) d.peniaze = f.peniaze == "1";
        if ((vr && f.peniaze == "1") || f.zrusene) {
          if (f.peniaze_lehota != p.peniaze_lehota && parseInt(f.peniaze_lehota) > 0) d.peniaze_lehota = Math.min(365, parseInt(f.peniaze_lehota));
          if ((f.suma || "") != (p.suma || "")) d.suma = f.suma || "";
        }
        const rk = f.smer == "odosielam" && f.vratka == "r";
        if (rk != (p.vratka == "r")) d.reklamacia = rk;
        if (rk && (f.rma || "") != (p.rma || "")) d.rma = f.rma || "";
        if (cislo && cislo != this._edit) d.nove_cislo = cislo;
        if ((f.vyzdvihne || "") != (p.vyzdvihne || "")) d.vyzdvihne = f.vyzdvihne || "nikto";
        if (d.majitel === "") delete d.majitel;
        if (Object.keys(d).length > 1) await this._volaj("upravit", d);
        const kluc = d.nove_cislo ? (d.nove_cislo) : this._edit;
        if (this._obrBlob) await this._nahrajObr(kluc);
        else if (this._obrZmazat && this._obrPovodny) await this._hass.fetchWithAuth(`/api/baliky_sk/nahrat/${encodeURIComponent(kluc)}`, { method: "DELETE" });
      }
      this._edit = null; this._kluc = null;
      this._obrBlob = null; this._obrNahlad = "";
    } finally {
      this._busy = false;
      this._render();
    }
  }
}

const CSS = `
:host{display:block}
.kam{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:4px 12px 2px 42px}
.kam .kl{font-size:.9em;font-weight:600;margin-right:2px}
.kam .kb{border:1.5px solid var(--divider-color);background:transparent;color:var(--primary-text-color);border-radius:14px;padding:4px 10px;font-size:.85em;cursor:pointer}
.kam .kn{font-size:.8em;opacity:.6}
.wrap{display:flex;flex-direction:column;gap:10px}
ha-icon{--mdc-icon-size:20px;flex:none}
ha-icon.ik{--mdc-icon-size:1.2em;width:1.2em;height:1.2em;display:inline-flex;vertical-align:-.22em}
.skup{border-radius:14px;background:rgba(127,127,127,.10);overflow:hidden}
.sh{display:flex;align-items:center;gap:10px;padding:10px 12px;color:#fff}
.sh ha-icon{--mdc-icon-size:22px}
.sn{flex:1;min-width:0;font-weight:600;font-size:14px;overflow-wrap:anywhere;line-height:1.3}
.sk{font-size:12px;opacity:.9;white-space:nowrap}
.bal{border-top:1px solid rgba(127,127,127,.15)}
.bal.aktivny{background:rgba(14,165,233,.07)}
.hlava{display:flex;align-items:center;gap:10px;padding:9px 12px 4px;cursor:pointer}
.txt{flex:1;min-width:0}
.nazov{font-weight:600;font-size:14px;overflow-wrap:anywhere;line-height:1.3}
.det{font-size:12px;opacity:.7;overflow-wrap:anywhere;line-height:1.35;margin-top:2px}
.stav{text-align:right;flex:none;font-size:12px;font-weight:600}
.leh{font-size:11px;font-weight:400;opacity:.7}
.leh.hot{opacity:1;color:#ef4444;font-weight:700}
.pill{display:inline-block;padding:1px 7px;margin-right:4px;border-radius:9px;font-size:11px;font-weight:600}
.pin{display:flex;align-items:center;gap:12px;padding:4px 12px 4px 42px;flex-wrap:wrap}
.pl{font-size:12px;opacity:.7}
.pv{font-size:22px;font-weight:700;letter-spacing:.18em;font-family:monospace;user-select:all}
.pin .qr svg{display:block;background:#fff;padding:6px;border-radius:6px;width:132px;height:132px}
.pin.ck img{height:64px}
.pin img,.pin .qr{cursor:zoom-in}
.pin img{height:46px;max-width:100%;background:#fff;padding:4px 6px;border-radius:6px;image-rendering:pixelated}
.hint{padding:2px 12px 2px 42px;font-size:12px;opacity:.65}
.akcie{display:flex;gap:6px;padding:6px 12px 10px 42px;flex-wrap:wrap}
.ab{display:inline-flex;align-items:center;gap:5px;border:none;border-radius:10px;padding:6px 10px;font:inherit;font-size:12px;font-weight:600;
  background:rgba(127,127,127,.14);color:var(--primary-text-color);cursor:pointer;text-decoration:none}
.ab ha-icon{--mdc-icon-size:16px}
.ab.ok{color:rgb(34,197,94)}
.hist{margin:0 12px 10px 42px;padding:8px 10px;border-radius:10px;background:rgba(127,127,127,.08);font-size:12px;line-height:1.5}
.hist .pr{margin-top:4px;opacity:.75}
.pridat{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;border:none;border-radius:14px;padding:13px;font:inherit;font-size:15px;font-weight:600;
  color:#fff;background:linear-gradient(135deg, rgba(34,197,94,.95), rgba(34,197,94,.72));cursor:pointer}
.prazdne{padding:18px;text-align:center;opacity:.7;border-radius:14px;background:rgba(127,127,127,.10)}
.form{display:flex;flex-direction:column;gap:8px;padding:10px 12px 14px}
.ft{font-weight:700;font-size:14px}
.fl{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;opacity:.65;margin-top:2px}
.form label{display:flex;flex-direction:column;gap:3px;font-size:12px;flex:1;min-width:0}
.form label span{opacity:.7}
.form input,.form select{font:inherit;font-size:15px;padding:9px 10px;border-radius:10px;border:1px solid rgba(127,127,127,.35);
  background:var(--card-background-color, #fff);color:var(--primary-text-color);min-width:0;width:100%;box-sizing:border-box}
.dva{display:flex;gap:8px}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{flex:1;border:none;border-radius:10px;padding:9px 8px;font:inherit;font-size:13px;font-weight:600;background:rgba(127,127,127,.14);color:var(--primary-text-color);cursor:pointer;white-space:nowrap}
.fb{display:flex;gap:8px;margin-top:4px}
.btn{flex:1;display:inline-flex;align-items:center;justify-content:center;gap:6px;border:none;border-radius:12px;padding:11px 8px;font:inherit;font-size:14px;font-weight:600;
  background:rgba(127,127,127,.14);color:var(--primary-text-color);cursor:pointer}
.btn.ulozit{background:rgb(34,197,94);color:#fff}
.btn.zmazat{background:rgba(239,68,68,.15);color:rgb(239,68,68)}
.btn[disabled]{opacity:.5}
.err{color:#ef4444;font-size:13px}
.hl{display:flex}
.hladat{flex:1;font:inherit;font-size:15px;padding:10px 12px;border-radius:12px;border:1px solid rgba(127,127,127,.35);background:var(--card-background-color,#fff);color:var(--primary-text-color);min-width:0}
.hm{padding:8px 12px 4px;font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;opacity:.6;border-top:1px solid rgba(127,127,127,.15)}
.hm:first-child{border-top:none}
.ab.del{color:rgb(239,68,68)}
.obr{display:flex;align-items:center;gap:10px;padding:4px 12px 4px 42px}
.obr img{height:84px;max-width:60%;object-fit:contain;background:#fff;border-radius:8px;padding:3px;cursor:zoom-in;box-shadow:0 0 0 1px rgba(127,127,127,.25)}
.obr span{font-size:11px;opacity:.6}
.obrf{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.obrf img{height:72px;max-width:45%;object-fit:contain;background:#fff;border-radius:8px;padding:3px;box-shadow:0 0 0 1px rgba(127,127,127,.25)}
.form label.subor{flex-direction:row;flex:0 1 auto;font-size:14px;cursor:pointer}
.obrf .btn{flex:0 1 auto;padding:9px 12px}
.info{font-size:12px;padding:8px 10px;border-radius:10px;background:rgba(249,115,22,.12);color:rgb(234,88,12)}
.sk-r{display:flex;gap:6px}
.sk-r input{flex:1}
.skb{flex:none;border:none;border-radius:10px;padding:0 12px;background:rgba(14,165,233,.15);color:rgb(14,165,233);cursor:pointer}
.prow{display:flex;gap:8px}
.prow .pridat{flex:1}
.pridat.sken{flex:0 0 auto;width:auto;padding:13px 16px;background:linear-gradient(135deg, rgba(14,165,233,.95), rgba(14,165,233,.72))}
.info.sken{background:rgba(14,165,233,.12);color:rgb(2,132,199)}
.strany{display:flex;align-items:center;justify-content:center;gap:6px;margin-top:4px;flex-wrap:wrap}
.strany .sb{display:inline-flex;align-items:center;gap:2px;border:none;border-radius:12px;padding:8px 10px;font:inherit;font-weight:600;background:rgba(127,127,127,.14);color:var(--primary-text-color);cursor:pointer}
.strany .sb[disabled]{opacity:.35;cursor:default}
.strany .sb ha-icon{--mdc-icon-size:20px}
.strany .si{display:flex;flex-direction:column;align-items:center;min-width:72px;font-weight:700}
.strany .si small{font-weight:400;font-size:11px;opacity:.65}
.viac{border:none;border-radius:12px;padding:10px;font:inherit;font-weight:600;background:rgba(127,127,127,.14);color:var(--primary-text-color);cursor:pointer}
`;

if (!customElements.get("baliky-sk-card")) customElements.define("baliky-sk-card", BalikyCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "baliky-sk-card", name: "Balíky SK", preview: true, description: "Zoznam balíkov s úpravou, PIN kódmi a delegovaním" });
