// Retro theme: drag the home page windows by their title bar, bring one to the front, close the notice.
(function () {
  const desk = document.querySelector("[data-desk]");
  if (!desk) return;
  const notice = desk.querySelector("[data-notice]");
  const remember = () => { try { sessionStorage.setItem("notice-closed", "1"); } catch (_) {} };
  try { if (sessionStorage.getItem("notice-closed")) notice?.remove(); } catch (_) {}
  desk.querySelectorAll("[data-notice-close]").forEach((b) => b.addEventListener("click", () => { notice.remove(); remember(); }));

  const wide = window.matchMedia("(min-width: 1024px)");
  let top = 10;
  desk.querySelectorAll("[data-win]").forEach((win) => {
    let x = 0, y = 0, start = null;
    const bar = win.querySelector("[data-drag]");
    const front = () => {
      if (!wide.matches) return;
      desk.querySelectorAll("[data-win]").forEach((w) => w.classList.toggle("is-front", w === win));
      win.style.zIndex = ++top;
    };
    win.addEventListener("pointerdown", front);
    bar.addEventListener("pointerdown", (e) => {
      if (!wide.matches || e.button !== 0 || e.target.closest("button")) return;
      const r = win.getBoundingClientRect();
      // Keep a piece of the title bar on screen so the window can always be dragged back.
      start = { px: e.clientX, py: e.clientY, x, y,
        minX: x - r.left - r.width + 90, maxX: x + window.innerWidth - r.left - 90, minY: y - (r.top + window.scrollY) };
      bar.setPointerCapture(e.pointerId);
    });
    bar.addEventListener("pointermove", (e) => {
      if (!start) return;
      x = Math.min(start.maxX, Math.max(start.minX, start.x + e.clientX - start.px));
      y = Math.max(start.minY, start.y + e.clientY - start.py);
      win.style.transform = `translate(${x}px, ${y}px)`;
    });
    const stop = () => { start = null; };
    bar.addEventListener("pointerup", stop);
    bar.addEventListener("pointercancel", stop);
  });
  wide.addEventListener("change", () => { if (!wide.matches) desk.querySelectorAll("[data-win]").forEach((w) => { w.style.transform = ""; w.style.zIndex = ""; }); });
})();
