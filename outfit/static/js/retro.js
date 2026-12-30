// Retro theme, home page: the look, its shop links and its budget change together every few seconds.
(function () {
  const desk = document.querySelector("[data-desk]");
  const shots = desk ? [...desk.querySelectorAll(".win-look")] : [];
  if (shots.length < 2) return;
  const EVERY = 6000;
  const buttons = [...desk.querySelectorAll("[data-rotate]")];
  const wide = window.matchMedia("(min-width: 1024px)");
  let now = 0, timer = null, busy = false, tallest = 0;
  let paused = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let held = false, onScreen = true;

  const keepHeight = () => {  // desktop: a look with fewer pieces must not pull the feed up
    desk.style.minHeight = "";
    if (!wide.matches) { tallest = 0; return; }
    tallest = Math.max(tallest, desk.offsetHeight);
    desk.style.minHeight = tallest + "px";
  };
  async function show(next, focus) {
    if (busy) return;
    busy = true;
    const img = shots[next].querySelector("img");
    if (img) { img.loading = "eager"; try { await Promise.race([img.decode(), new Promise((r) => setTimeout(r, 4000))]); } catch (_) {} }
    now = next;
    desk.querySelectorAll("[data-feature]").forEach((w) => { w.hidden = Number(w.dataset.feature) !== now; });
    keepHeight();
    if (focus) shots[now].querySelector(focus)?.focus({ preventScroll: true });
    busy = false;
  }
  const next = () => (now + 1) % shots.length;
  function plan() {
    clearTimeout(timer);
    if (paused || held || !onScreen || document.hidden) return;
    timer = setTimeout(async () => { await show(next()); plan(); }, EVERY);
  }
  function label() {
    buttons.forEach((b) => { b.hidden = false; b.classList.toggle("is-paused", paused); b.setAttribute("aria-label", T(paused ? "Play" : "Pause")); b.title = b.getAttribute("aria-label"); });
  }
  buttons.forEach((b) => b.addEventListener("click", () => { paused = !paused; label(); plan(); }));
  desk.querySelectorAll("[data-next]").forEach((a) => a.addEventListener("click", async (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    await show(next(), "[data-next]");
    plan();
  }));
  // Wait while someone is reading prices or about to press a shop link.
  desk.querySelectorAll(".win-list, .win-budget").forEach((w) => {
    w.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") { held = true; plan(); } });
    w.addEventListener("pointerleave", () => { held = false; plan(); });
    w.addEventListener("focusin", () => { held = true; plan(); });
    w.addEventListener("focusout", () => { held = false; plan(); });
  });
  document.addEventListener("visibilitychange", plan);
  // Stop once the photo is scrolled away, so nothing below it moves while reading.
  const seen = new Set();
  const watch = new IntersectionObserver((list) => {
    list.forEach((e) => (e.isIntersecting ? seen.add(e.target) : seen.delete(e.target)));
    if (!busy) { onScreen = seen.size > 0; plan(); }
  }, { threshold: 0.4 });
  shots.forEach((s) => watch.observe(s));
  window.addEventListener("resize", () => { tallest = 0; keepHeight(); });
  label(); keepHeight(); plan();
})();
