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
    btn.textContent = "Copied ✓";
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
  document.querySelectorAll("[data-gallery]").forEach((g) => {
    const main = g.querySelector("[data-main]");
    const counter = g.querySelector("[data-counter]");
    const thumbs = g.querySelectorAll("[data-thumb]");
    thumbs.forEach((t) => t.addEventListener("click", () => {
      main.src = t.dataset.thumb;
      thumbs.forEach((x) => x.setAttribute("aria-current", x === t ? "true" : "false"));
      counter.textContent = `Full-body photo · ${t.dataset.index}/${thumbs.length}`;
    }));
  });

  // ---------- share ----------
  document.querySelectorAll("[data-share]").forEach((btn) => btn.addEventListener("click", async () => {
    const data = { title: btn.dataset.title, url: location.href };
    if (navigator.share) { try { await navigator.share(data); } catch (_) {} return; }
    await navigator.clipboard?.writeText(location.href);
    btn.lastChild.textContent = "Link copied";
    setTimeout(() => (btn.lastChild.textContent = "Share"), 2000);
  }));

  // ---------- shop all links ----------
  document.querySelectorAll("[data-shop-all]").forEach((btn) => btn.addEventListener("click", () => {
    const links = [...document.querySelectorAll("[data-shop-link]")];
    let blocked = false;
    links.forEach((a) => { if (!window.open(a.href, "_blank", "noopener")) blocked = true; });
    if (blocked) alert("Your browser opened only some tabs. Tap Shop next to each piece to open the rest.");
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
      if (btn) { btn.disabled = picked.length < 2 || picked.length > 4; btn.textContent = picked.length >= 2 ? `Compare ${picked.length} selected` : "Compare side by side"; }
      if (status) status.textContent = picked.length > 4 ? "You can compare up to 4 looks." : `${picked.length} selected. Pick 2 to 4.`;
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
      summary.textContent = `Keeping ${keep} · dropping ${drop}`;
    };
    form.addEventListener("change", update);
  });

  // ---------- post form: pieces, platform detection, total ----------
  const PLATFORMS = [
    ["Shopee", ["shopee.co.th", "shope.ee", "shopee.com"]],
    ["TikTok Shop", ["tiktok.com"]],
    ["Lazada", ["lazada.co.th", "lazada.com"]],
    ["IG shop", ["instagram.com"]],
  ];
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
        p.querySelector("[data-piece-label]").textContent = `Piece ${i + 1}`;
        const price = parseInt((p.querySelector("[data-price]").value || "").replace(/[^\d]/g, ""), 10);
        if (!isNaN(price)) { total += price; count++; }
        const url = p.querySelector("[data-url]");
        const out = p.querySelector("[data-detected]");
        if (!url.value.trim()) { out.textContent = ""; return; }
        const name = detect(url.value);
        out.classList.toggle("bad", !name);
        out.textContent = name ? `✓ ${name} detected · add the name and price from the shop page` : "This link doesn't open a shop item.";
      });
      totalEl.textContent = `${fmt(total)} · ${count} pcs`;
    };
    form.addEventListener("input", refresh);
    form.querySelector("[data-add-piece]")?.addEventListener("click", () => {
      if (list.querySelectorAll("[data-piece]").length >= 8) return alert("Up to 8 pieces per look.");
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
        rm.textContent = "Remove";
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
