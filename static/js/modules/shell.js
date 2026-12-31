// Barre latérale UNIQUE des pages connectées (même comportement que Mindus Forge) :
// espace personnel : ouverte par défaut sur ordinateur ; administration : fermée par défaut ;
// téléphone : tiroir fermé par défaut. Le bouton menu de la barre du haut l'ouvre et la ferme.
export function initShell() {
  const sb = document.getElementById("sidebar");
  if (!sb) return;
  const overlay = document.querySelector(".mf-overlay");
  const toggles = document.querySelectorAll("[data-shell-toggle]");
  const desktop = matchMedia("(min-width: 1024px)");
  const isAdmin = document.body.classList.contains("admin-console");
  const set = (open, focus) => {
    document.body.classList.toggle("sb-open", open);
    toggles.forEach((b) => b.setAttribute("aria-expanded", String(open)));
    sb.toggleAttribute("inert", !open);
    if (focus) (open ? sb.querySelector("a, button, summary") : toggles[0])?.focus({ preventScroll: true });
  };
  const initial = () => set(desktop.matches && !isAdmin);
  initial();
  requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.add("shell-ready")));
  desktop.addEventListener("change", initial);
  toggles.forEach((b) => b.addEventListener("click", () => { const open = !document.body.classList.contains("sb-open"); set(open, !desktop.matches); }));
  document.querySelectorAll("[data-shell-close]").forEach((b) => b.addEventListener("click", () => set(false, true)));
  overlay?.addEventListener("click", () => set(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !desktop.matches && document.body.classList.contains("sb-open")) set(false, true); });
}
