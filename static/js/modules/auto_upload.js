// Envoi automatique : dès qu'un fichier est choisi, le formulaire part tout seul et une roue tourne.
// Sans JavaScript, le bouton d'envoi classique reste affiché.
const t = (name, fallback) => document.querySelector(`meta[name="t-${name}"]`)?.content || fallback;

function busyBox(host, label) {
  const box = document.createElement("div");
  box.className = "au-busy";
  box.setAttribute("role", "status");
  box.innerHTML = '<span class="au-spinner" aria-hidden="true"></span>';
  const text = document.createElement("span");
  text.textContent = label;
  box.appendChild(text);
  host.appendChild(box);
  return box;
}

function initForms() {
  const forms = [...document.querySelectorAll("form[data-auto-upload]")];
  let sending = false, locked = [];

  forms.forEach((form) => {
    form.classList.add("au-on");
    const host = form.closest(".card") || form;

    form.addEventListener("change", (e) => {
      if (sending) return;
      // « Effacer le fichier actuel » reste une action volontaire : on réaffiche le bouton.
      if (e.target.matches('input[type=checkbox][name$="-clear"]')) {
        form.classList.toggle("au-on", !e.target.checked);
        return;
      }
      const file = form.querySelector("input[type=file]");
      if (!file || !file.files.length) return;
      // Un champ obligatoire manque (ex. la version) : on le signale, l'envoi partira une fois rempli.
      if (!form.checkValidity()) { form.reportValidity(); return; }
      form.requestSubmit();
    });

    form.addEventListener("submit", (e) => {
      if (sending) { e.preventDefault(); return; }          // anti double envoi
      sending = true;
      host.classList.add("au-host");
      busyBox(host, t("uploading", "Uploading…"));
      // les autres envois attendent la fin de celui-ci (sinon le navigateur l'annulerait)
      locked = [...document.querySelectorAll("form input[type=file], form button[type=submit]")].filter((el) => el.form !== form && !el.disabled);
      locked.forEach((el) => { el.disabled = true; });
    });
  });

  // Retour arrière du navigateur : on remet la page dans son état normal.
  window.addEventListener("pageshow", (e) => {
    if (!e.persisted) return;
    sending = false;
    locked.forEach((el) => { el.disabled = false; });
    locked = [];
    document.querySelectorAll(".au-busy").forEach((b) => b.remove());
    forms.forEach((f) => { const i = f.querySelector("input[type=file]"); if (i) i.value = ""; });
  });
}

// Logo du produit (étape 1) : aperçu immédiat. Il est enregistré avec l'étape.
function initPreviews() {
  document.querySelectorAll("[data-wizard-form] input[type=file][name=logo]").forEach((input) => {
    const field = input.closest(".field") || input.parentElement;
    let url = null, status = null;
    input.addEventListener("change", () => {
      status?.remove(); status = null;
      const f = input.files[0];
      if (!f) return;
      status = document.createElement("div");
      status.className = "au-preview";
      status.setAttribute("role", "status");
      status.innerHTML = '<span class="au-spinner" aria-hidden="true"></span>';
      field.appendChild(status);
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(f);
      const img = new Image(), box = status;
      img.width = 72; img.height = 72; img.alt = ""; img.className = "wz-logo";
      img.onload = () => {
        const text = document.createElement("span");
        text.textContent = t("file-ready", "Image ready. It is saved with this step.");
        box.replaceChildren(img, text);
      };
      img.onerror = () => {
        const text = document.createElement("span");
        text.textContent = t("file-unreadable", "This file is not a readable image.");
        box.replaceChildren(text);
      };
      img.src = url;
    });
  });
}

export function initAutoUpload() { initForms(); initPreviews(); }
