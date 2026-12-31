// Icônes Lucide chargées en ligne (balise <script> dans components/head.html) : remplace <i data-lucide="…"> par le SVG.
export function initIcons() {
  const draw = () => window.lucide && window.lucide.createIcons();
  draw();
  // Éléments ajoutés ensuite en JavaScript (messages, visionneuse, menus).
  let queued = false;
  new MutationObserver(() => {
    if (queued || !document.querySelector("i[data-lucide]")) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; draw(); });
  }).observe(document.body, { childList: true, subtree: true });
}
