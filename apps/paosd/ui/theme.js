// Sáng, tối hoặc theo Windows (ADR-0079). Nạp trong <head> trước khi vẽ, để trang không nháy màu.
(() => {
  const KEY = "paos_theme", NEXT = { auto: "light", light: "dark", dark: "auto" };
  const NAME = { auto: "◐ Theo Windows", light: "☀ Sáng", dark: "☾ Tối" };
  const system = matchMedia("(prefers-color-scheme: dark)");
  const saved = () => { try { return NAME[localStorage.getItem(KEY)] ? localStorage.getItem(KEY) : "auto"; } catch { return "auto"; } };
  const apply = () => { const pick = saved(); document.documentElement.dataset.theme = pick === "auto" ? (system.matches ? "dark" : "light") : pick; };
  const label = (button) => { button.textContent = NAME[saved()]; button.setAttribute("aria-label", `Giao diện: ${NAME[saved()].slice(2)}. Bấm để đổi`); };
  apply();
  system.addEventListener("change", apply);
  addEventListener("storage", apply); // đổi ở một tab thì tab kia đổi theo
  addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("theme");
    label(button);
    button.addEventListener("click", () => { try { localStorage.setItem(KEY, NEXT[saved()]); } catch { /* không lưu được thì thôi */ } apply(); label(button); });
  });
})();
