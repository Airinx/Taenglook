// Retro theme: close the notice on the home page and keep it closed for this visit.
(function () {
  const notice = document.querySelector("[data-notice]");
  if (!notice) return;
  try { if (sessionStorage.getItem("notice-closed")) return notice.remove(); } catch (_) {}
  notice.querySelectorAll("[data-notice-close]").forEach((b) => b.addEventListener("click", () => {
    notice.remove();
    try { sessionStorage.setItem("notice-closed", "1"); } catch (_) {}
  }));
})();
