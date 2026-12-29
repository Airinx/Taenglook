// Swipe to choose: drag, buttons or keys (← skip, → like, Z undo).
(function () {
  const deckEl = document.querySelector("[data-deck]");
  if (!deckEl) return;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const cards = JSON.parse(deckEl.querySelector("[data-deck-json]").textContent);
  const total = parseInt(deckEl.dataset.total, 10);
  let done = parseInt(deckEl.dataset.done, 10) || 0;
  let index = 0;
  const history = [];
  let liked = [];

  const empty = deckEl.querySelector("[data-deck-empty]");
  const progress = document.querySelector("[data-progress]");
  const counts = document.querySelectorAll("[data-liked-count]");
  const list = document.querySelector("[data-liked-list]");
  const compareLinks = document.querySelectorAll("[data-compare-link]");
  const fmt = (n) => "฿" + Number(n).toLocaleString("en-US");

  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function cardNode(c, behind) {
    const node = el("article", "swipe-card" + (behind ? " behind" : ""));
    node.setAttribute("aria-label", T("{title}, {total} total", { title: c.title, total: fmt(c.total) }));
    const photo = el("div", "swipe-photo");
    if (c.cover) { const img = el("img"); img.src = c.cover; img.alt = ""; img.draggable = false; photo.appendChild(img); }
    node.appendChild(photo);
    node.appendChild(el("span", "stamp like", "LIKE"));
    node.appendChild(el("span", "stamp skip", "SKIP"));
    const meta = el("div", "swipe-meta");
    meta.appendChild(el("span", "strong", c.title));
    meta.appendChild(el("span", "price", fmt(c.total)));
    meta.appendChild(el("span", "caption", T("{pieces} pieces · {size} · {shops}", { pieces: c.pieces, size: c.size, shops: c.shops })));
    const link = el("a", "caption", "See pieces");
    link.href = c.url; link.style.cssText = "color:var(--ink);font-weight:600;text-align:right";
    meta.appendChild(link);
    node.appendChild(meta);
    return node;
  }

  function render() {
    deckEl.querySelectorAll(".swipe-card").forEach((n) => n.remove());
    const rest = cards.slice(index, index + 2).reverse();
    rest.forEach((c, i) => deckEl.appendChild(cardNode(c, rest.length === 2 && i === 0)));
    empty.classList.toggle("hidden", index < cards.length);
    progress.textContent = Math.min(done + 1, total);
    const top = deckEl.querySelector(".swipe-card:not(.behind)");
    if (top) attachDrag(top);
  }

  function updateLiked(items) {
    liked = items;
    counts.forEach((c) => (c.textContent = items.length));
    const url = deckEl.dataset.compareUrl + "?from=swipe&ids=" + items.map((i) => i.id).join(",");
    compareLinks.forEach((a) => { a.href = url; a.setAttribute("aria-disabled", items.length < 2 ? "true" : "false"); });
    if (list) {
      list.replaceChildren(...items.map((i) => {
        const a = el("a", "liked-item"); a.href = "/looks/" + i.id;
        const img = el("img"); img.src = i.cover || ""; img.alt = "";
        const span = el("span"); span.appendChild(el("span", "strong", i.title)); span.appendChild(document.createElement("br"));
        span.appendChild(el("span", "caption", fmt(i.total) + " total"));
        a.append(img, span); return a;
      }));
    }
  }

  async function send(action, lookId) {
    const res = await fetch("/api/swipe", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Accept: "application/json" },
      body: JSON.stringify({ action, look_id: lookId }),
    });
    if (res.status === 401) { window.openLoginSheet?.(); return; }
    updateLiked((await res.json()).liked);
  }

  function decide(action) {
    if (index >= cards.length) return;
    const top = deckEl.querySelector(".swipe-card:not(.behind)");
    const card = cards[index];
    const dir = action === "like" ? 1 : -1;
    if (top) {
      top.style.transition = "transform .25s ease-out, opacity .25s";
      top.style.transform = `translateX(${dir * 140}%) rotate(${dir * 18}deg)`;
      top.style.opacity = "0";
    }
    history.push(action);
    index++; done++;
    send(action, card.id);
    setTimeout(render, 220);
  }

  function undo() {
    if (!history.length) return;
    history.pop();
    index--; done--;
    send("undo");
    render();
  }

  function attachDrag(node) {
    let startX = 0, dx = 0, dragging = false;
    const like = node.querySelector(".stamp.like"), skip = node.querySelector(".stamp.skip");
    node.addEventListener("pointerdown", (e) => {
      if (e.target.closest("a")) return;
      dragging = true; startX = e.clientX; dx = 0;
      node.setPointerCapture(e.pointerId); node.style.transition = "none"; node.style.cursor = "grabbing";
    });
    node.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      dx = e.clientX - startX;
      node.style.transform = `translateX(${dx}px) rotate(${dx / 18}deg)`;
      like.style.opacity = Math.max(0, Math.min(1, dx / 90));
      skip.style.opacity = Math.max(0, Math.min(1, -dx / 90));
    });
    const end = () => {
      if (!dragging) return;
      dragging = false; node.style.cursor = "";
      if (Math.abs(dx) > 100) return decide(dx > 0 ? "like" : "skip");
      node.style.transition = "transform .2s"; node.style.transform = ""; like.style.opacity = 0; skip.style.opacity = 0;
    };
    node.addEventListener("pointerup", end);
    node.addEventListener("pointercancel", end);
  }

  document.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => {
    const a = b.dataset.act; a === "undo" ? undo() : decide(a);
  }));
  document.addEventListener("keydown", (e) => {
    if (e.target.matches("input, textarea")) return;
    if (e.key === "ArrowRight") decide("like");
    else if (e.key === "ArrowLeft") decide("skip");
    else if (e.key.toLowerCase() === "z") undo();
  });
  compareLinks.forEach((a) => a.addEventListener("click", (e) => {
    if (liked.length < 2) { e.preventDefault(); alert(T("Like at least 2 looks to compare them.")); }
  }));

  // Start with what the server already knows (likes from earlier in this session).
  fetch("/api/swipe", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Accept: "application/json" }, body: "{}" })
    .then((r) => r.json()).then((d) => updateLiked(d.liked)).catch(() => {});
  render();
})();
