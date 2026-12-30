// Thai/English: the word list comes from <script type="application/json" id="i18n"> (empty in English).
try { window.I18N = JSON.parse(document.getElementById("i18n")?.textContent || "{}"); } catch (_) { window.I18N = {}; }
window.T = (text, vars = {}) => {
  let out = (window.I18N && window.I18N[text]) || text;
  for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(v);
  return out;
};
// Small progressive enhancements. Every page still works without JavaScript.
(function () {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const loggedIn = document.body.dataset.loggedIn === "1";
  const backdrop = document.querySelector("[data-backdrop]");
  let lastFocus = null;

  // ---------- sheets (login, report, filters) ----------
  function openSheet(el) {
    if (!el) return;
    lastFocus = document.activeElement;
    el.classList.add("open");
    backdrop?.classList.add("open");
    const first = el.querySelector("input, button, select, textarea, a[href]");
    first?.focus();
  }
  function closeSheets() {
    document.querySelectorAll(".sheet.open").forEach((s) => s.classList.remove("open"));
    backdrop?.classList.remove("open");
    lastFocus?.focus?.();
  }
  window.openLoginSheet = () => openSheet(document.getElementById("login-sheet"));
  backdrop?.addEventListener("click", closeSheets);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheets(); });
  document.addEventListener("click", (e) => {
    const opener = e.target.closest("[data-open]");
    if (opener) {
      e.preventDefault();
      if (opener.hasAttribute("data-needs-login") && !loggedIn) return window.openLoginSheet();
      openSheet(document.getElementById(opener.dataset.open));
    }
    if (e.target.closest("[data-close]")) { e.preventDefault(); closeSheets(); }
    const dismiss = e.target.closest("[data-dismiss]");
    if (dismiss) dismiss.closest(".flash")?.remove();
  });
  setTimeout(() => document.querySelectorAll(".flash.success, .flash.info").forEach((f) => f.remove()), 6000);

  // Guests who press an action that needs an account see the login sheet.
  document.querySelectorAll("[data-needs-login-form]").forEach((form) => {
    form.addEventListener("submit", (e) => { if (!loggedIn) { e.preventDefault(); window.openLoginSheet(); } });
  });
  document.querySelectorAll("button[data-needs-login][type=submit]").forEach((btn) => {
    btn.addEventListener("click", (e) => { if (!loggedIn) { e.preventDefault(); window.openLoginSheet(); } });
  });

  // ---------- copy-to-clipboard buttons (admin affiliate page) ----------
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-copy]");
    if (!btn) return;
    try { await navigator.clipboard.writeText(btn.dataset.copy); } catch (_) { return; }
    const old = btn.textContent;
    btn.textContent = T("Copied ✓");
    setTimeout(() => (btn.textContent = old), 1500);
  });

  // ---------- confirm before destructive actions ----------
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => { if (!confirm(form.dataset.confirm)) e.preventDefault(); });
  });

  // ---------- save (heart) ----------
  document.addEventListener("submit", async (e) => {
    const form = e.target.closest("[data-save-form]");
    if (!form) return;
    e.preventDefault();
    if (!loggedIn) return window.openLoginSheet();
    const btn = form.querySelector("button");
    try {
      const res = await fetch(form.action, { method: "POST", headers: { "X-CSRF-Token": csrf, Accept: "application/json" } });
      if (res.status === 401) return window.openLoginSheet();
      const data = await res.json();
      btn.setAttribute("aria-pressed", data.saved ? "true" : "false");
      const label = btn.querySelector("span");
      if (label && btn.dataset.labelOn) label.textContent = data.saved ? btn.dataset.labelOn : btn.dataset.labelOff;
    } catch (_) { form.submit(); }
  });

  // ---------- feed filters submit as you tap ----------
  document.querySelectorAll("form[data-autosubmit]").forEach((form) => {
    form.addEventListener("change", () => {
      if (form.classList.contains("sheet") && window.matchMedia("(max-width: 1023px)").matches) return; // phone: wait for "Show looks"
      form.submit();
    });
  });
  // Radio chips can be tapped again to clear them.
  document.querySelectorAll('.chip-input input[type="radio"]').forEach((r) => {
    r.addEventListener("mousedown", () => { r.dataset.was = r.checked ? "1" : ""; });
    r.addEventListener("click", () => {
      if (r.dataset.was === "1") { r.checked = false; r.dataset.was = ""; r.form?.dispatchEvent(new Event("change", { bubbles: true })); }
    });
  });

  // ---------- look gallery ----------
  // Style chips: at most N ticked; the rest are greyed out until one is unticked.
  document.querySelectorAll("[data-max-pick]").forEach((box) => {
    const max = Number(box.dataset.maxPick), boxes = [...box.querySelectorAll("input[type=checkbox]")];
    const sync = () => { const full = boxes.filter((b) => b.checked).length >= max; boxes.forEach((b) => { b.disabled = full && !b.checked; }); };
    boxes.forEach((b) => b.addEventListener("change", sync));
    sync();
  });

  document.querySelectorAll("[data-gallery]").forEach((g) => {
    const main = g.querySelector("[data-main]");
    const counter = g.querySelector("[data-counter]");
    const thumbs = g.querySelectorAll("[data-thumb]");
    thumbs.forEach((t) => t.addEventListener("click", () => {
      main.src = t.dataset.thumb;
      thumbs.forEach((x) => x.setAttribute("aria-current", x === t ? "true" : "false"));
      counter.textContent = T("Full-body photo · {i}/{n}", { i: t.dataset.index, n: thumbs.length });
    }));
  });

  // ---------- share ----------
  document.querySelectorAll("[data-share]").forEach((btn) => btn.addEventListener("click", async () => {
    const data = { title: btn.dataset.title, url: location.href };
    if (navigator.share) { try { await navigator.share(data); } catch (_) {} return; }
    await navigator.clipboard?.writeText(location.href);
    btn.lastChild.textContent = T("Link copied");
    setTimeout(() => (btn.lastChild.textContent = T("Share")), 2000);
  }));

  // ---------- saved: pick looks to compare ----------
  document.querySelectorAll("[data-compare-pick]").forEach((form) => {
    const btn = form.querySelector("[data-compare-btn]");
    const ids = form.querySelector("[data-ids]");
    const status = form.querySelector("[data-pick-status]");
    const update = () => {
      const picked = [...form.querySelectorAll('input[name="pick"]:checked')].map((c) => c.value);
      ids.value = picked.join(",");
      form.querySelectorAll(".card.selectable").forEach((c) => c.classList.toggle("is-selected", c.querySelector("input").checked));
      if (btn) { btn.disabled = picked.length < 2 || picked.length > 4; btn.textContent = picked.length >= 2 ? T("Compare {n} selected", { n: picked.length }) : T("Compare side by side"); }
      if (status) status.textContent = picked.length > 4 ? T("You can compare up to 4 looks.") : T("{n} selected. Pick 2 to 4.", { n: picked.length });
    };
    form.addEventListener("click", (e) => {
      const card = e.target.closest(".card.selectable");
      if (!card || e.target.matches('input[name="pick"]')) return;
      e.preventDefault();
      const box = card.querySelector('input[name="pick"]');
      box.checked = !box.checked;
      update();
    });
    form.addEventListener("change", update);
    form.addEventListener("submit", () => form.querySelectorAll('input[name="pick"]').forEach((c) => (c.disabled = true)));
  });

  // ---------- compare: keep / drop ----------
  document.querySelectorAll("[data-compare-form]").forEach((form) => {
    const summary = form.querySelector("[data-decision-summary]");
    const update = (e) => {
      // Phone cards and the desktop table each have Keep/Drop buttons: keep them in step.
      const changed = e?.target?.closest?.("[data-decision]");
      if (changed) form.querySelectorAll(`input[data-decision="${changed.dataset.decision}"][value="${changed.value}"]`)
        .forEach((r) => (r.checked = true));
      let keep = 0, drop = 0;
      form.querySelectorAll("[data-keep]").forEach((input) => {
        const id = input.dataset.keep;
        const dropped = form.querySelector(`input[data-decision="${id}"][value="drop"]`).checked;
        input.disabled = dropped;
        form.querySelectorAll(`[data-col="${id}"]`).forEach((td) => td.classList.toggle("dropped", dropped));
        dropped ? drop++ : keep++;
      });
      summary.textContent = T("Keeping {keep} · dropping {drop}", { keep, drop });
    };
    form.addEventListener("change", update);
  });

  // ---------- post form: pieces, platform detection, total ----------
  const PLATFORMS = [
    ["Shopee", ["shopee.co.th", "shope.ee", "shp.ee", "shopee.com"]],
    ["TikTok Shop", ["tiktok.com"]],
    ["Lazada", ["lazada.co.th", "lazada.com"]],
    ["IG shop", ["instagram.com"]],
  ];
  const SHORT = ["s.shopee.co.th", "shope.ee", "shp.ee", "s.lazada.co.th", "c.lazada.co.th", "vt.tiktok.com", "vm.tiktok.com"];
  function isShort(url) {
    try {
      const h = new URL(url.trim().match(/^https?:\/\//) ? url.trim() : "https://" + url.trim()).hostname.toLowerCase();
      return SHORT.some((d) => h === d || h.endsWith("." + d));
    } catch (_) { return false; }
  }
  function detect(url) {
    try {
      const u = new URL(url.trim().match(/^https?:\/\//) ? url.trim() : "https://" + url.trim());
      const host = u.hostname.toLowerCase();
      for (const [name, domains] of PLATFORMS) if (domains.some((d) => host === d || host.endsWith("." + d))) return name;
    } catch (_) {}
    return null;
  }
  document.querySelectorAll("[data-post-form]").forEach((form) => {
    const list = form.querySelector("[data-pieces]");
    const tpl = document.getElementById("piece-template");
    const totalEl = form.querySelector("[data-total]");
    const fmt = (n) => "฿" + n.toLocaleString("en-US");
    const refresh = () => {
      let total = 0, count = 0;
      list.querySelectorAll("[data-piece]").forEach((p, i) => {
        p.querySelector("[data-piece-label]").textContent = T("Piece {n}", { n: i + 1 });
        const price = parseInt((p.querySelector("[data-price]").value || "").replace(/[^\d]/g, ""), 10);
        if (!isNaN(price)) { total += price; count++; }
        const url = p.querySelector("[data-url]");
        const out = p.querySelector("[data-detected]");
        if (!url.value.trim()) { out.textContent = ""; return; }
        const name = detect(url.value);
        out.classList.toggle("bad", !name);
        if (out.dataset.forUrl === url.value.trim() && out.dataset.msg) { out.textContent = out.dataset.msg; return; }
        out.textContent = name === "Lazada" ? T("✓ Lazada detected")
          : name ? T("✓ {shop} detected · add the name and price from the shop page", { shop: name }) : T("This link doesn't open a shop item.");
      });
      totalEl.textContent = T("{total} · {n} pcs", { total: fmt(total), n: count });
    };
    form.addEventListener("input", refresh);

    // Lazada: fill the price (and name) from the link. The member can still change them.
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
    const lookups = new WeakMap();
    const lookup = async (urlInput) => {
      const piece = urlInput.closest("[data-piece]");
      const url = urlInput.value.trim();
      const shop = detect(url);
      if (!piece || !shop || shop === "IG shop" || lookups.get(urlInput) === url) return;
      lookups.set(urlInput, url);
      const out = piece.querySelector("[data-detected]");
      const say = (msg) => { out.dataset.forUrl = url; out.dataset.msg = msg; out.textContent = msg; };
      const priceEl = piece.querySelector("[data-price]");
      const nameEl = piece.querySelector('input[name="item_name"]');
      say(isShort(url) ? T("✓ {shop} short link · opening it…", { shop }) : shop === "Lazada" ? T("✓ Lazada detected · getting the price…") : T("✓ {shop} detected", { shop }));
      try {
        const r = await fetch("/api/lookup-price", {
          method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify({ url }),
        });
        const d = await r.json();
        if (urlInput.value.trim() !== url) return;  // link changed while we waited
        if (d.reason === "short_link") {
          out.classList.add("bad");
          say(d.message || T("We couldn't open this short link. Copy the item's full address instead."));
          return;
        }
        if (d.url && d.url !== url) {  // short link opened: show the full product link
          urlInput.value = d.url;
          lookups.set(urlInput, d.url);
          out.dataset.forUrl = d.url;
        }
        const now = urlInput.value.trim();
        const sayNow = (msg) => { out.dataset.forUrl = now; out.dataset.msg = msg; out.textContent = msg; };
        if (!d.ok || !d.price) {
          sayNow(shop === "Lazada" ? T("✓ Lazada link · couldn't get the price, please type it")
            : T("✓ {shop} detected · add the name and price from the shop page", { shop }));
          refresh();
          return;
        }
        const typed = priceEl.value.trim() && priceEl.dataset.auto !== "1";
        if (!typed) { priceEl.value = d.price; priceEl.dataset.auto = "1"; }
        if (!nameEl.value.trim() && d.name) { nameEl.value = d.name.slice(0, 80); nameEl.dataset.auto = "1"; }
        sayNow(typed && parseInt(priceEl.value.replace(/[^\d]/g, ""), 10) !== d.price
          ? T("✓ Lazada price is {price} · you typed a different price", { price: "฿" + d.price.toLocaleString("en-US") })
          : T("✓ Price from Lazada: {price}{stock} · change it if it's different", { price: "฿" + d.price.toLocaleString("en-US"), stock: d.out_of_stock ? T(" · out of stock") : "" }));
        refresh();
      } catch (_) {
        say(T("✓ Lazada link · couldn't get the price, please type it"));
      }
    };
    let timer;
    list.addEventListener("input", (e) => {
      if (e.target.matches("[data-price]")) e.target.dataset.auto = "";  // member's own price wins
      if (!e.target.matches("[data-url]")) return;
      clearTimeout(timer);
      timer = setTimeout(() => lookup(e.target), 600);
    });
    list.addEventListener("paste", (e) => {
      if (e.target.matches("[data-url]")) setTimeout(() => lookup(e.target), 50);
    });
    form.querySelector("[data-add-piece]")?.addEventListener("click", () => {
      if (list.querySelectorAll("[data-piece]").length >= 8) return alert(T("Up to 8 pieces per look."));
      list.appendChild(tpl.content.cloneNode(true));
      refresh();
      list.lastElementChild.querySelector("[data-url]").focus();
    });
    list.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-remove-piece]");
      if (!btn) return;
      if (list.querySelectorAll("[data-piece]").length === 1) return;
      btn.closest("[data-piece]").remove();
      refresh();
    });
    // Normalise "s.shopee.co.th/abc" to a full https link before sending.
    form.addEventListener("submit", () => form.querySelectorAll("[data-url]").forEach((u) => {
      if (u.value.trim() && !/^https?:\/\//i.test(u.value.trim())) u.value = "https://" + u.value.trim();
    }));
    const input = form.querySelector("[data-photo-input]");
    const previews = form.querySelector("[data-previews]");
    // Picking photos again ADDS to the ones already picked (phones often allow one at a time).
    let picked = [];
    const render = () => {
      previews.querySelectorAll("[data-new]").forEach((n) => n.remove());
      picked.forEach((file, i) => {
        const fig = document.createElement("figure");
        fig.dataset.new = "1";
        const img = document.createElement("img");
        img.alt = "New photo preview";
        img.src = URL.createObjectURL(file);
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "btn btn-quiet btn-sm";
        rm.textContent = T("Remove");
        rm.addEventListener("click", () => { picked.splice(i, 1); sync(); });
        fig.append(img, rm);
        previews.appendChild(fig);
      });
      form.querySelector("[data-dropzone]").classList.toggle("has-files", picked.length > 0 || !!previews.querySelector("figure"));
    };
    const sync = () => {
      try {
        const dt = new DataTransfer();
        picked.forEach((f) => dt.items.add(f));
        input.files = dt.files;
      } catch (_) { /* very old browsers: keep only the last pick */ }
      render();
    };
    input?.addEventListener("change", () => {
      const kept = previews.querySelectorAll('input[name="keep_photo"]:checked').length;
      picked = [...picked, ...input.files].slice(0, Math.max(0, 3 - kept));
      sync();
    });
    refresh();
  });
})();
