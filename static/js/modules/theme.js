// Thème : clair, sombre ou système. Préférence locale + enregistrée sur le compte quand on est connecté.
export function initTheme() {
  const root = document.documentElement;
  const toggles = document.querySelectorAll("[data-theme-toggle]");
  const selects = document.querySelectorAll("[data-theme-select]");
  const csrf = () => document.querySelector("meta[name=csrf-token]")?.content || document.querySelector("[name=csrfmiddlewaretoken]")?.value;
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const read = () => { try { return localStorage.getItem("indpns-theme") || "light"; } catch (e) { return "light"; } };
  let choice = read();
  const paint = () => {
    const theme = choice === "system" ? (media.matches ? "dark" : "light") : choice;
    root.setAttribute("data-theme", theme);
    toggles.forEach((b) => { const on = String(theme === "dark"); b.setAttribute("aria-pressed", on); if (b.getAttribute("role") === "switch") b.setAttribute("aria-checked", on); });
    selects.forEach((s) => { s.value = choice; });
  };
  const set = (value, url) => {
    choice = value;
    try { localStorage.setItem("indpns-theme", value); } catch (e) {}
    paint();
    if (url && csrf()) fetch(url, { method: "POST", headers: { "X-CSRFToken": csrf(), "Content-Type": "application/x-www-form-urlencoded" }, body: "theme=" + value }).catch(() => {});
  };
  toggles.forEach((b) => b.addEventListener("click", () => set(root.getAttribute("data-theme") === "dark" ? "light" : "dark", b.dataset.saveUrl)));
  selects.forEach((s) => s.addEventListener("change", () => set(s.value, s.dataset.saveUrl)));
  media.addEventListener?.("change", () => { if (choice === "system") paint(); });
  paint();
}
