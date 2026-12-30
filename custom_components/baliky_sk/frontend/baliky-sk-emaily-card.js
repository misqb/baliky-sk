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
      this._emaily = r.response.emaily || []; this._entry = r.response.entry_id; this._chyba = "";
    } catch (e) { this._chyba = e.message || String(e); }
    this._render();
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
      .pr{text-align:center;color:var(--secondary-text-color);padding:20px}
    </style><ha-card>
      <div class="hd"><div class="chip"><ha-icon icon="mdi:email-fast-outline"></ha-icon></div>
        <div><div class="ttl">E-maily o balíkoch</div><div class="sub">${em ? `${em.length} e-mailov · ${ok} rozpoznaných · ťukni = celý text` : "Načítavam…"}</div></div>
        <button class="rf" data-a="obnov" title="Obnoviť"><ha-icon icon="mdi:refresh"></ha-icon></button></div>
      <input placeholder="Hľadať (predmet, odosielateľ, číslo balíka…)" value="${esc(this._filter)}">
      ${this._chyba ? `<div class="v err">${esc(this._chyba)}</div>` : ""}
      ${em && !zoz.length ? `<div class="pr">Žiadne e-maily${f ? " pre toto hľadanie" : ""}.</div>` : ""}
      ${zoz.map((e, i) => {
        const k = e.entry_id + "|" + e.uid, t = this._otv[k];
        const v = e.vysledok?.length ? `<div class="v">${ikony(e.vysledok.map(esc).join("\n"))}</div>`
          : e.poznamka.startsWith("chyba") ? `<div class="v err">${esc(e.poznamka)}</div>`
          : `<div class="v nic">${e.poznamka ? esc(e.poznamka) : "— nič sa nerozpoznalo"}</div>`;
        return `<div class="m" data-i="${i}"><div class="r1"><div class="p">${esc(e.predmet || "(bez predmetu)")}</div><div class="d">${kedy(e.datum || e.prijate)}</div></div>
          <div class="od">${esc(e.od)}${e.poznamka && e.vysledok?.length ? " · " + esc(e.poznamka) : ""}</div>${v}
          ${t ? `<div class="t">${esc(t === true ? "" : t)}</div><div class="ak"><button data-a="znova" data-i="${i}">↻ Spracovať znova</button><button data-a="zavri" data-i="${i}">Zavrieť</button></div>` : ""}</div>`;
      }).join("")}
    </ha-card>`;
    const inp = this.shadowRoot.querySelector("input");
    inp.oninput = () => { this._filter = inp.value; const pos = inp.selectionStart; this._render(); const n = this.shadowRoot.querySelector("input"); n.focus(); n.setSelectionRange(pos, pos); };
    this.shadowRoot.querySelector("ha-card").onclick = (ev) => {
      const b = ev.target.closest("button[data-a]");
      if (b) {
        ev.stopPropagation();
        const e = zoz[+b.dataset.i];
        if (b.dataset.a == "obnov") return this._nacitaj();
        if (b.dataset.a == "znova") return this._znova(e, b);
        if (b.dataset.a == "zavri") { delete this._otv[e.entry_id + "|" + e.uid]; return this._render(); }
      }
      if (ev.target.closest(".t")) return;
      const m = ev.target.closest(".m[data-i]"); if (m) this._text(zoz[+m.dataset.i]);
    };
  }
}
if (!customElements.get("baliky-sk-emaily-card")) customElements.define("baliky-sk-emaily-card", EmailyCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "baliky-sk-emaily-card", name: "Balíky SK – e-maily", description: "Denník spracovaných e-mailov o balíkoch" });
