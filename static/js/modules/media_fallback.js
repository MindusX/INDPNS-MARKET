// Image de produit introuvable : au lieu de l'icône « image cassée », on affiche un visuel neutre.
// Ne touche qu'aux images servies par le site lui-même (/media/…). Aucun effet sur les autres images.
const PLACEHOLDER = "data:image/svg+xml;utf8," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 400" fill="none" stroke="#8b95a5" stroke-width="10" ' +
  'stroke-linecap="round" stroke-linejoin="round" opacity=".55"><rect x="236" y="130" width="168" height="140" rx="18"/>' +
  '<circle cx="283" cy="177" r="14"/><path d="M236 252l52-50 38 36 24-22 54 48"/></svg>');

function isSiteMedia(img) {
  try { return new URL(img.currentSrc || img.src, location.href).pathname.startsWith("/media/"); } catch (e) { return false; }
}

function useFallback(img) {
  if (!img || img.dataset.mediaMissing || !isSiteMedia(img)) return;
  img.dataset.mediaMissing = "1";
  img.removeAttribute("srcset");
  img.src = PLACEHOLDER;
}

export function initMediaFallback() {
  // Les erreurs d'image ne « remontent » pas : on les capte en phase de capture sur tout le document.
  document.addEventListener("error", (e) => { if (e.target && e.target.tagName === "IMG") useFallback(e.target); }, true);
  // Images déjà en échec avant l'exécution de ce script.
  const sweep = () => document.querySelectorAll("img").forEach((img) => { if (img.complete && img.naturalWidth === 0 && img.getAttribute("src")) useFallback(img); });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", sweep); else sweep();
  window.addEventListener("load", sweep);
}
