// Balíky SK – denník spracovaných e-mailov. type: custom:baliky-sk-emaily-card
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const kedy = (t) => { const d = new Date(t); return isNaN(d) ? "" : d.toLocaleString("sk-SK", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" }); };
const cisty = (t) => String(t || "").replace(/<style[\s\S]*?<\/style>/gi, "").replace(/<br\s*\/?>|<\/(p|div|tr|li|h\d)>/gi, "\n").replace(/<[^>]+>/g, " ")
  .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/[ \t ]+/g, " ").replace(/\n\s*\n+/g, "\n").trim();

// emoji → mdi ikona: kiosky a niektoré Linuxy nemajú emoji font. Mení len text medzi značkami, nie atribúty.
const EMOJI = { "📍": "map-marker", "💶": "cash", "🛠": "tools", "📦": "package-variant-closed", "🙋": "account-arrow-right", "📅": "calendar", "🔑": "key-variant",
  "✏": "pencil", "🤝": "handshake", "📷": "camera", "🚚": "truck-delivery", "🔔": "bell", "➕": "plus", "📥": "tray-arrow-down", "📤": "tray-arrow-up",
  "📬": "mailbox-up", "🎉": "party-popper", "✅": "check-circle", "⏳": "timer-sand", "❌": "close-circle", "🔄": "refresh", "⌨": "keyboard", "🗣": "account-voice",
  "🏠": "home", "🏡": "home-variant", "🏢": "office-building", "🏭": "factory", "💼": "briefcase", "🏫": "school", "🛒": "cart", "🏬": "store",
  "❓": "help-circle", "⚠": "alert", "↩": "keyboard-return", "🔍": "magnify" };
const R_IKONY = new RegExp(`<[^>]*>|mdi:[a-z0-9-]+|(${Object.keys(EMOJI).join("|")})\\uFE0F?`, "gu");
const ikony = (html) => html.replace(R_IKONY, (m, e) => (m[0] == "<" ? m : `<ha-icon class="ik" icon="${e ? "mdi:" + EMOJI[e] : m}"></ha-icon>`));
const STAVY_U = { "": "Nemeniť", pripravuje_sa: "Pripravuje sa", na_ceste: "Na ceste", dorucuje_sa: "Doručuje sa", na_vydajnom_mieste: "Čaká na vyzdvihnutie", dorucene: "Doručené", vratene: "Vracia sa" };
const DOPR_U = { "": "Podľa čísla", packeta: "Packeta", posta: "Slovenská pošta", sps: "SPS", dpd: "DPD", gls: "GLS", dhl: "DHL", ine: "Iný" };
const POLIA_U = { cislo: "Číslo zásielky", pin: "PIN", miesto: "Výdajné miesto", nazov: "Názov", stav: "Stav", ignoruj: "Ignorovať" };
const popisPravidla = (p) => p.pole == "ignoruj" ? `nespracúvať ${p.od.startsWith("sms:") ? "správy s textom" : "e-maily"} „${p.predmet}“` : p.pole == "stav" ? `„${p.predmet}“ znamená ${STAVY_U[p.stav] || p.stav}` : `${POLIA_U[p.pole]} ${p.kde == "pod" ? "pod textom" : "za textom"} „${p.pred}“`;
const zdielaj = (p) => {
  const { id, ...cist } = p;
  const telo = "Naučené pravidlo z Balíky SK. Neobsahuje e-mail, len odosielateľa a text pred hodnotou.\n\n```json\n" + JSON.stringify(cist, null, 2) + "\n```\n";
  return "https://github.com/misqb/baliky-sk/issues/new?title=" + encodeURIComponent(`Pravidlo: ${p.od} – ${POLIA_U[p.pole] || p.pole}`) + "&body=" + encodeURIComponent(telo);
};
class EmailyCard extends HTMLElement {
  setConfig(c) { this._cfg = c || {}; this._emaily = null; this._otv = {}; this._filter = ""; if (!this.shadowRoot) this.attachShadow({ mode: "open" }); }
  getCardSize() { return 10; }
  getGridOptions() { return { columns: "full", rows: "auto" }; }
  set hass(h) {
    const prvy = !this._hass; this._hass = h;
    if (prvy) { this._nacitaj(); this._timer = setInterval(() => this._nacitaj(), 60000); }
  }
  disconnectedCallback() { clearInterval(this._timer); this._timer = null; }
  connectedCallback() { if (this._hass && !this._timer) { this._nacitaj(); this._timer = setInterval(() => this._nacitaj(), 60000); } }

  async _nacitaj() {
    try {
      const r = await this._hass.callWS({ type: "call_service", domain: "baliky_sk", service: "emaily", service_data: {}, return_response: true });
      this._emaily = r.response.emaily || []; this._pravidla = r.response.pravidla || []; this._texty = r.response.texty || []; this._entry = r.response.entry_id; this._chyba = "";
    } catch (e) { this._chyba = e.message || String(e); }
    if (!this._uc) this._render();  // rozpísané učenie neprekresľuj
  }

  async _text(e) {
    const k = e.entry_id + "|" + e.uid;
    if (this._otv[k] && this._otv[k] !== true) return;
    this._otv[k] = "Načítavam…"; this._render();
    try {
      const r = await this._hass.callWS({ type: "call_service", domain: "imap", service: "fetch", service_data: { entry: e.entry_id || this._entry, uid: String(e.uid) }, return_response: true });
      this._otv[k] = cisty(r.response.text) || "(prázdny text)";
    } catch (err) { this._otv[k] = "E-mail sa nepodarilo načítať (možno už bol zo schránky zmazaný). " + (err.message || ""); }
    this._render();
  }

  _ucPanel(k) {
    const u = this._uc; if (!u || u.k != k) return "";
    const p = (n, t, ph) => `<label><span>${t}</span><input data-u="${n}" value="${esc(u.v[n] || "")}" placeholder="${ph}"></label>`;
    const s = (n, t, o) => `<label><span>${t}</span><select data-u="${n}">${Object.entries(o).map(([x, y]) => `<option value="${x}" ${(u.v[n] || "") == x ? "selected" : ""}>${y}</option>`).join("")}</select></label>`;
    if (u.sms) return `<div class="uc"><b>Naučiť z textu alebo SMS</b>
      <label class="cely"><span>Text správy</span><textarea data-u="text" rows="4" placeholder="Vlož celú SMS alebo upozornenie">${esc(u.v.text || "")}</textarea></label>
      <div class="od">Vyplň len to, čo sa rozpoznalo zle. Hodnoty skopíruj z textu presne tak, ako tam sú.</div>
      <div class="ug">${p("cislo", "Číslo zásielky", "")}${s("dopravca", "Dopravca", DOPR_U)}${p("pin", "PIN", "")}${p("miesto", "Výdajné miesto", "")}${p("nazov", "Názov", "čo v balíku je")}${p("znak", "Slovo, podľa ktorého správu spoznám", "nepovinné, napr. názov obchodu")}${s("stav", "Správa znamená", STAVY_U)}${p("veta", "Veta, ktorá to hovorí", "len pri stave alebo ignorovaní")}</div>
      ${u.sprava ? `<div class="v ${u.zle ? "err" : ""}">${esc(u.sprava)}</div>` : ""}
      <div class="ak"><button data-a="ulozuc" ${u.busy ? "disabled" : ""}>Naučiť a spracovať</button><button data-a="ignoruj" ${u.busy ? "disabled" : ""}>Také správy ignorovať</button><button data-a="zavriuc">Zavrieť</button></div></div>`;
    return `<div class="uc"><b>Naučiť z tohto e-mailu</b>
      <div class="od">Vyplň len to, čo sa rozpoznalo zle. Hodnoty skopíruj z textu vyššie presne tak, ako tam sú.</div>
      <div class="ug">${p("cislo", "Číslo zásielky", "")}${s("dopravca", "Dopravca", DOPR_U)}${p("pin", "PIN", "")}${p("miesto", "Výdajné miesto", "")}${p("nazov", "Názov", "čo v balíku je")}${s("stav", "E-mail s týmto predmetom znamená", STAVY_U)}</div>
      ${u.sprava ? `<div class="v ${u.zle ? "err" : ""}">${esc(u.sprava)}</div>` : ""}
      <div class="ak"><button data-a="ulozuc" ${u.busy ? "disabled" : ""}>Naučiť a spracovať</button><button data-a="ignoruj" ${u.busy ? "disabled" : ""}>Také e-maily ignorovať</button><button data-a="zavriuc">Zavrieť</button></div></div>`;
  }

  async _nauc(e, ignorovat) {
    const u = this._uc, v = Object.fromEntries(Object.entries(u.v).filter(([, x]) => String(x || "").trim()));
    if (ignorovat ? !confirm(u.sms ? "Správy s touto vetou sa už nebudú spracúvať. Pokračovať?" : "E-maily od tohto odosielateľa s rovnakým predmetom sa už nebudú spracúvať. Pokračovať?") : !["cislo", "pin", "miesto", "nazov", "stav"].some((x) => v[x])) {
      if (!ignorovat) { u.sprava = "Vyplň aspoň jeden údaj."; u.zle = true; this._render(); }
      return;
    }
    u.busy = true; u.sprava = ""; this._render();
    try {
      const r = (await this._hass.callWS({ type: "call_service", domain: "baliky_sk", service: u.sms ? "nauc_text" : "nauc", service_data: u.sms ? (ignorovat ? { text: v.text || "", veta: v.veta || "", znak: v.znak || "", ignorovat: true } : { text: "", ...v }) : { uid: String(e.uid), entry_id: e.entry_id || "", ...(ignorovat ? { ignorovat: true } : v) }, return_response: true })).response;
      const men = (z) => (z || []).map((x) => POLIA_U[x] || x).join(", ");
      u.zle = !r.ok;
      u.sprava = r.ok ? `Naučené: ${men(r.naucene)}.` + (r.nenajdene?.length ? ` Nepodarilo sa: ${men(r.nenajdene)} (v texte som to presne takto nenašiel).` : "") + (r.vysledok?.length ? "\n" + r.vysledok.join("\n") : "") : r.chyba;
    } catch (err) { u.zle = true; u.sprava = "Chyba: " + (err.message || err); }
    u.busy = false; await this._nacitaj();
    if (u.sms && u.k != "novy") { const x = (this._texty || []).find((y) => y.text == String(u.v.text || "").trim()); if (x) u.k = "sms|" + x.id; }
    this._render();
  }

  _textyHtml() {
    const X = this._texty || [], u = this._uc;
    return `<details class="prv sms" ${this._smsOtv || (u && u.sms) ? "open" : ""}><summary>SMS a iné správy (${X.length})</summary>
      ${u && u.sms && u.k == "novy" ? this._ucPanel("novy") : `<div class="ak"><button data-a="novysms">Vložiť vlastný text</button></div>`}
      ${X.map((x) => `<div class="m sm"><div class="r1"><div class="p">${esc(x.zdroj)}</div><div class="d">${kedy(x.cas)}</div></div><div class="od">${esc(x.text)}</div>
        ${x.vysledok.length ? `<div class="v">${ikony(x.vysledok.map(esc).join("\n"))}</div>` : `<div class="v nic">${x.poznamka ? esc(x.poznamka) : "— nič sa nerozpoznalo"}</div>`}
        ${u && u.k == "sms|" + x.id ? this._ucPanel(u.k) : `<div class="ak"><button data-a="ucsms" data-p="${esc(x.id)}">Naučiť</button></div>`}</div>`).join("")}</details>`;
  }

  _pravidlaHtml() {
    const P = this._pravidla || []; if (!P.length) return "";
    return `<details class="prv" ${this._prOtv ? "open" : ""}><summary>Naučené pravidlá (${P.length})</summary>
      ${P.map((p) => `<div class="pv"><div><b>${esc(p.od.startsWith("sms:") ? "SMS: " + p.od.slice(4) : p.od)}</b><div class="od">${esc(popisPravidla(p))}</div></div>
        <button data-a="zdielaj" data-p="${esc(p.id)}" title="Zdieľať s ostatnými na GitHube"><ha-icon icon="mdi:share-variant"></ha-icon></button>
        <button data-a="zmazpr" data-p="${esc(p.id)}" title="Zabudnúť"><ha-icon icon="mdi:delete-outline"></ha-icon></button></div>`).join("")}
      <div class="od">Zdieľaním pomôžeš ostatným: po kontrole sa pravidlo dostane do ďalšej verzie.</div></details>`;
  }

  async _znova(e, el) {
    if (!confirm(`Spracovať znova e-mail „${e.predmet}“?\nMôže pridať alebo aktualizovať balík (a poslať notifikáciu).`)) return;
    el.disabled = true; el.textContent = "…";
    try {
      const r = await this._hass.callWS({ type: "call_service", domain: "baliky_sk", service: "email_znova", service_data: { uid: String(e.uid), entry_id: e.entry_id }, return_response: true });
      const v = r.response;
      alert(v.ok ? (v.vysledok?.length ? "" + v.vysledok.join("\n") : "Nič sa nerozpoznalo.") : "Chyba: " + v.chyba);
    } catch (err) { alert("Chyba: " + (err.message || err)); }
    this._nacitaj();
  }

  _render() {
    const em = this._emaily, f = this._filter.toLowerCase();
    const zoz = (em || []).filter((e) => !f || (e.predmet + " " + e.od + " " + e.ukazka + " " + (e.vysledok || []).join(" ")).toLowerCase().includes(f));
    const ok = (em || []).filter((e) => e.vysledok?.length).length;
    this.shadowRoot.innerHTML = `<style>
      ha-card{padding:14px 16px}
      .hd{display:flex;align-items:center;gap:10px;margin-bottom:10px}
      .chip{width:38px;height:38px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:rgba(14,165,233,.18);color:rgb(14,165,233);flex:none}
      .ttl{font-size:16px;font-weight:700}.sub{font-size:12px;color:var(--secondary-text-color)}
      .rf{margin-left:auto;border:none;background:rgba(127,127,127,.12);color:var(--primary-text-color);border-radius:10px;padding:8px 10px;cursor:pointer}
      input{width:100%;box-sizing:border-box;padding:9px 12px;border-radius:12px;border:1px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);font:inherit;margin-bottom:10px}
      .m{padding:10px 12px;border-radius:14px;background:rgba(127,127,127,.07);margin-bottom:8px;cursor:pointer}
      .r1{display:flex;gap:8px;align-items:baseline}.p{font-weight:600;font-size:14px;flex:1;min-width:0;overflow-wrap:anywhere}
      .d{font-size:12px;color:var(--secondary-text-color);white-space:nowrap}
      .od{font-size:12px;color:var(--secondary-text-color);margin-top:2px;overflow-wrap:anywhere}
      .v{font-size:12px;margin-top:6px;padding:6px 8px;border-radius:10px;background:rgba(16,185,129,.12);color:rgb(16,185,129);white-space:pre-wrap;overflow-wrap:anywhere}
      .v.nic{background:rgba(127,127,127,.12);color:var(--secondary-text-color)}.v.err{background:rgba(239,68,68,.12);color:rgb(239,68,68)}
      .t{margin-top:8px;font-size:12.5px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:420px;overflow:auto;padding:10px;border-radius:10px;background:var(--card-background-color);border:1px solid var(--divider-color);cursor:text;user-select:text}
      .ak{display:flex;gap:6px;margin-top:8px}.ak button{border:none;border-radius:10px;padding:7px 12px;font:600 12px sans-serif;cursor:pointer;background:rgba(14,165,233,.16);color:rgb(14,165,233)}
      ha-icon.ik{--mdc-icon-size:1.2em;width:1.2em;height:1.2em;display:inline-flex;vertical-align:-.22em}
      .uc{margin-top:8px;padding:12px;border-radius:12px;background:rgba(14,165,233,.08);cursor:default}.ug{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px;margin-top:8px}
      .uc label span{display:block;font-size:12px;color:var(--secondary-text-color);margin-bottom:3px}.uc textarea,.uc input,.uc select{width:100%;box-sizing:border-box;padding:9px 12px;border-radius:12px;border:1px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);font:inherit;margin:0}
      .cely{display:block;margin:8px 0}.m.sm{cursor:default;margin-top:8px}.sms{margin:0 0 10px}.ak{flex-wrap:wrap}.prv{margin-top:10px;font-size:13px}.prv summary{cursor:pointer;font-weight:600;padding:6px 0}.pv{display:flex;align-items:center;gap:6px;padding:8px 0;border-top:1px solid var(--divider-color)}.pv>div{flex:1;min-width:0;overflow-wrap:anywhere}
      .pv button{border:none;background:rgba(127,127,127,.12);color:var(--primary-text-color);border-radius:10px;padding:7px;cursor:pointer;display:flex}.pv ha-icon{--mdc-icon-size:18px}
      .pr{text-align:center;color:var(--secondary-text-color);padding:20px}
    </style><ha-card>
      <div class="hd"><div class="chip"><ha-icon icon="mdi:email-fast-outline"></ha-icon></div>
        <div><div class="ttl">E-maily o balíkoch</div><div class="sub">${em ? `${em.length} e-mailov · ${ok} rozpoznaných · ťukni = celý text` : "Načítavam…"}</div></div>
        <button class="rf" data-a="obnov" title="Obnoviť"><ha-icon icon="mdi:refresh"></ha-icon></button></div>
      ${this._textyHtml()}
      <input class="hl" placeholder="Hľadať (predmet, odosielateľ, číslo balíka…)" value="${esc(this._filter)}">
      ${this._chyba ? `<div class="v err">${esc(this._chyba)}</div>` : ""}
      ${em && !zoz.length ? `<div class="pr">Žiadne e-maily${f ? " pre toto hľadanie" : ""}.</div>` : ""}
      ${zoz.map((e, i) => {
        const k = e.entry_id + "|" + e.uid, t = this._otv[k];
        const v = e.vysledok?.length ? `<div class="v">${ikony(e.vysledok.map(esc).join("\n"))}</div>`
          : e.poznamka.startsWith("chyba") ? `<div class="v err">${esc(e.poznamka)}</div>`
          : `<div class="v nic">${e.poznamka ? esc(e.poznamka) : "— nič sa nerozpoznalo"}</div>`;
        return `<div class="m" data-i="${i}"><div class="r1"><div class="p">${esc(e.predmet || "(bez predmetu)")}</div><div class="d">${kedy(e.datum || e.prijate)}</div></div>
          <div class="od">${esc(e.od)}${e.poznamka && e.vysledok?.length ? " · " + esc(e.poznamka) : ""}</div>${v}
          ${t ? `<div class="t">${esc(t === true ? "" : t)}</div><div class="ak"><button data-a="znova" data-i="${i}">↻ Spracovať znova</button><button data-a="uc" data-i="${i}">Naučiť</button><button data-a="zavri" data-i="${i}">Zavrieť</button></div>${this._ucPanel(k)}` : ""}</div>`;
      }).join("")}
      ${this._pravidlaHtml()}
    </ha-card>`;
    this.shadowRoot.querySelectorAll("[data-u]").forEach((x) => { x.oninput = () => { this._uc.v[x.dataset.u] = x.value; }; });
    const det = this.shadowRoot.querySelector("details.prv:not(.sms)"); if (det) det.ontoggle = () => { this._prOtv = det.open; };
    const ds = this.shadowRoot.querySelector("details.sms"); if (ds) ds.ontoggle = () => { this._smsOtv = ds.open; };
    const inp = this.shadowRoot.querySelector("input.hl");
    inp.oninput = () => { this._filter = inp.value; const pos = inp.selectionStart; this._render(); const n = this.shadowRoot.querySelector("input.hl"); n.focus(); n.setSelectionRange(pos, pos); };
    this.shadowRoot.querySelector("ha-card").onclick = (ev) => {
      const b = ev.target.closest("button[data-a]");
      if (b) {
        ev.stopPropagation();
        const u = this._uc, e = zoz[+b.dataset.i] || (u && u.e);
        if (b.dataset.a == "uc") { this._uc = { k: e.entry_id + "|" + e.uid, e, v: {} }; return this._render(); }
        if (b.dataset.a == "novysms") { this._uc = { k: "novy", sms: true, v: {} }; return this._render(); }
        if (b.dataset.a == "ucsms") { const x = this._texty.find((y) => y.id == b.dataset.p); this._uc = { k: "sms|" + x.id, sms: true, v: { text: x.text } }; return this._render(); }
        if (b.dataset.a == "ulozuc") return this._nauc(u.e, false);
        if (b.dataset.a == "ignoruj") return this._nauc(u.e, true);
        if (b.dataset.a == "zavriuc") { this._uc = null; return this._render(); }
        if (b.dataset.a == "zdielaj") { const p = this._pravidla.find((x) => x.id == b.dataset.p); if (confirm(`Otvorí sa GitHub s predvyplneným hlásením. Je verejné, odošleš ho až tam:\n\n${p.od}\n${popisPravidla(p)}\n\nNie je v ňom tvoje meno, adresa ani iný osobný údaj?`)) window.open(zdielaj(p), "_blank", "noopener"); return; }
        if (b.dataset.a == "zmazpr") { if (!confirm("Zabudnúť toto pravidlo?")) return; this._hass.callService("baliky_sk", "pravidlo_zmazat", { id: b.dataset.p }).then(() => this._nacitaj()); return; }
        if (b.dataset.a == "obnov") return this._nacitaj();
        if (b.dataset.a == "znova") return this._znova(e, b);
        if (b.dataset.a == "zavri") { this._uc = null; delete this._otv[e.entry_id + "|" + e.uid]; return this._render(); }
      }
      if (ev.target.closest(".t,.uc,.prv")) return;
      const m = ev.target.closest(".m[data-i]"); if (m) this._text(zoz[+m.dataset.i]);
    };
  }
}
if (!customElements.get("baliky-sk-emaily-card")) customElements.define("baliky-sk-emaily-card", EmailyCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "baliky-sk-emaily-card", name: "Balíky SK – e-maily", description: "Denník spracovaných e-mailov o balíkoch" });
