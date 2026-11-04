// Lecture de l'archive « Télécharger vos informations » de Facebook, ENTIÈREMENT dans le navigateur.
// Rien n'est envoyé tant que l'ambassadrice n'a pas relu et validé la sélection.
//
// - Les messages privés (Messenger) sont exclus d'office : ils concernent d'autres personnes.
// - Seuls les champs de texte écrits ou recherchés par elle sont lus (pas les titres « X a commenté
//   la publication de Y », pas les noms d'auteurs).
// - Seuls les textes qui parlent de contraception (mêmes mots-clés que le hub) sont retenus.
import JSZip from "jszip";

const CHEMINS_EXCLUS = [/messages\//i, /inbox\//i, /message_requests/i, /archived_threads/i, /filtered_threads/i, /e2ee/i];
const CHAMPS_TEXTE = ["post", "comment", "text", "query", "name", "description"];
const TAILLE_MAX_TEXTE = 5000;

function typeDepuisChemin(chemin) {
  const c = chemin.toLowerCase();
  if (c.includes("search")) return "recherche";
  if (c.includes("comment")) return "commentaire";
  if (c.includes("group")) return "publication_groupe";
  if (c.includes("saved")) return "enregistrement";
  if (c.includes("post")) return "publication";
  return "autre";
}

// Facebook encode ses exports en « mojibake » (UTF-8 lu comme Latin-1) : on répare.
function reparerEncodage(texte) {
  if (![...texte].every((c) => c.charCodeAt(0) < 256)) return texte;
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(texte, (c) => c.charCodeAt(0)));
  } catch {
    return texte;
  }
}

export function creerFiltre({ mots_cles: motsCles, longueur_mot_entier: longueurMotEntier }) {
  const echapper = (m) => m.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const motif = new RegExp(
    motsCles.map((m) => `(?<![a-z])${echapper(m)}${m.length <= longueurMotEntier ? "(?![a-z])" : ""}`).join("|")
  );
  const normaliser = (t) =>
    t.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/’/g, "'");
  return (texte) => motif.test(normaliser(texte));
}

// Parcourt un objet JSON : chaque objet portant un "timestamp" définit la date des textes qu'il contient.
function extraireTextes(noeud, dateParent, type, sortie) {
  if (Array.isArray(noeud)) {
    noeud.forEach((n) => extraireTextes(n, dateParent, type, sortie));
    return;
  }
  if (!noeud || typeof noeud !== "object") return;
  const date = typeof noeud.timestamp === "number" ? noeud.timestamp : dateParent;
  for (const [cle, valeur] of Object.entries(noeud)) {
    if (typeof valeur === "string" && CHAMPS_TEXTE.includes(cle) && date) {
      sortie.push({ texte: reparerEncodage(valeur).trim().slice(0, TAILLE_MAX_TEXTE), date, type });
    } else if (typeof valeur === "object") {
      extraireTextes(valeur, date, type, sortie);
    }
  }
}

export async function lireArchive(fichier, estPertinent, surProgression = () => {}) {
  const zip = await JSZip.loadAsync(fichier);
  const fichiers = Object.values(zip.files).filter(
    (f) => !f.dir && f.name.toLowerCase().endsWith(".json") && !CHEMINS_EXCLUS.some((r) => r.test(f.name))
  );
  const exclus = Object.values(zip.files).filter((f) => !f.dir && CHEMINS_EXCLUS.some((r) => r.test(f.name))).length;

  const tous = [];
  for (const [i, f] of fichiers.entries()) {
    surProgression(i + 1, fichiers.length);
    try {
      extraireTextes(JSON.parse(await f.async("string")), null, typeDepuisChemin(f.name), tous);
    } catch {
      /* fichier illisible : ignoré */
    }
  }

  const vus = new Set();
  const retenus = [];
  for (const e of tous) {
    if (e.texte.length < 3 || !estPertinent(e.texte)) continue;
    const cle = `${e.type}|${e.date}|${e.texte}`;
    if (vus.has(cle)) continue;
    vus.add(cle);
    retenus.push({ ...e, date: new Date(e.date * 1000).toISOString() });
  }
  retenus.sort((a, b) => (a.date < b.date ? 1 : -1));
  return { analyses: tous.length, fichiers: fichiers.length, fichiersExclus: exclus, retenus };
}
