// Appels au hub. Les erreurs renvoyées par FastAPI sont converties en messages lisibles.

function messageErreur(statut, corps) {
  const detail = corps?.detail;
  if (Array.isArray(detail)) {
    return detail.map((e) => `${(e.loc || []).slice(1).join(".") || "requête"} : ${e.msg}`).join(" · ");
  }
  if (typeof detail === "string") return detail;
  if (statut === 0) return "Le hub ne répond pas : il est arrêté ou en train de redémarrer. Lancez demarrer.bat, puis rechargez la page.";
  if (statut >= 500) return `Le hub a rencontré une erreur interne (code ${statut}). Réessayez ; si cela persiste, regardez la fenêtre « Hub ».`;
  return `Erreur ${statut}`;
}

export async function appeler(chemin, { methode = "GET", corps, jeton, cle, formulaire, blob } = {}) {
  const enTetes = {};
  if (jeton) enTetes.Authorization = `Bearer ${jeton}`;
  if (cle) enTetes["X-API-Key"] = cle;
  let body;
  if (formulaire) body = formulaire;
  else if (corps !== undefined) {
    enTetes["Content-Type"] = "application/json";
    body = JSON.stringify(corps);
  }

  let reponse;
  try {
    reponse = await fetch(chemin, { method: methode, headers: enTetes, body });
  } catch {
    throw new Error(messageErreur(0));
  }
  if (!reponse.ok) {
    let contenu = null;
    try {
      contenu = await reponse.json();
    } catch {
      /* réponse non JSON */
    }
    // Erreur 5xx sans explication : soit le hub est arrêté (le relais ne le joint pas), soit il a planté.
    if (reponse.status >= 500 && !contenu?.detail) {
      const enVie = await fetch("/sante").then((r) => r.ok, () => false);
      throw new Error(messageErreur(enVie ? reponse.status : 0));
    }
    const erreur = new Error(messageErreur(reponse.status, contenu));
    erreur.statut = reponse.status;
    throw erreur;
  }
  return blob ? reponse.blob() : reponse.json();
}

export function construireRequete(params) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== "" && v !== null && v !== undefined) q.set(k, v);
  });
  const texte = q.toString();
  return texte ? `?${texte}` : "";
}
