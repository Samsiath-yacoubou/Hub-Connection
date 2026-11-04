export const CATEGORIES = {
  cycle_effets_physiques: "Cycle et effets physiques",
  corps_humeur_fertilite: "Corps, humeur et fertilité",
  choix_changement_arret: "Choix, changement et arrêt",
  idees_recues_rumeurs: "Idées reçues et rumeurs",
  autre: "Autre",
};

export const TYPES_SOURCE = {
  ligne_verte: "Ligne verte",
  chatbot: "Chatbot",
  application: "Application",
  plateforme_info: "Plateforme d'information",
  reseau_social: "Réseau social",
  ambassadrice: "Ambassadrice",
  autre: "Autre",
};

export const MODES = {
  push: "Push : la solution envoie ses données",
  pull: "Pull : le hub va chercher les données",
  fichier: "Fichier : import CSV / JSON",
  don: "Don (ambassadrice)",
};

// Modèles prêts à l'emploi pour connecter une solution (type, mode et config préremplis)
export const MODELES_CONNECTEUR = {
  aucun: { titre: "Configuration libre" },
  whatsapp_meta: {
    titre: "Chatbot WhatsApp (API Meta, webhook)",
    type: "chatbot",
    mode: "push",
    webhook: "meta",
    config: {
      meta_verify_token: "choisissez-un-mot-secret",
      meta_app_secret: "${META_APP_SECRET}",
      meta_access_token: "${WHATSAPP_TOKEN}",
      valeurs_par_defaut: { consentement: true, langue: "fr" },
    },
  },
  turn: {
    titre: "Chatbot Turn.io (webhook)",
    type: "chatbot",
    mode: "push",
    webhook: "turn",
    config: {
      turn_secret: "${TURN_SECRET}",
      turn_api_url: "https://whatsapp.turn.io",
      turn_token: "${TURN_TOKEN}",
      valeurs_par_defaut: { consentement: true, langue: "fr" },
    },
  },
  rapidpro_webhook: {
    titre: "Chatbot RapidPro / TextIt (webhook d'un flux)",
    type: "chatbot",
    mode: "push",
    webhook: "rapidpro",
    config: { valeurs_par_defaut: { consentement: true, langue: "fr" } },
  },
  rapidpro_pull: {
    titre: "Chatbot RapidPro / TextIt (lecture par API)",
    type: "chatbot",
    mode: "pull",
    config: { connecteur: "rapidpro", url: "https://textit.com", jeton: "${RAPIDPRO_TOKEN}", valeurs_par_defaut: { consentement: true, langue: "fr" } },
  },
  ligne_verte: {
    titre: "Ligne verte (enregistrements + fiches d'appel)",
    type: "ligne_verte",
    mode: "push",
    config: {},
  },
  rest: {
    titre: "API REST générique (lecture)",
    type: "application",
    mode: "pull",
    config: null, // reprend MODELES_CONFIG.pull
  },
};

export const STATUTS = {
  recu: "Reçu",
  en_attente: "En attente",
  traite: "Traité",
  erreur: "Erreur",
};

export function libelle(table, cle, vide = "Non renseigné") {
  if (cle === null || cle === undefined || cle === "None") return vide;
  return table[cle] || cle;
}

export function formaterDate(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

// Modèles de config proposés à la création d'une source
export const MODELES_CONFIG = {
  push: {},
  fichier: { valeurs_par_defaut: { langue: "fr" } },
  pull: {
    connecteur: "rest",
    url: "https://api.partenaire.example/messages",
    en_tetes: { Authorization: "Bearer ${PARTENAIRE_TOKEN}" },
    chemin_liste: "data",
    parametre_curseur: "depuis",
    champ_curseur: "date",
    mapping: { id_externe: "id", contenu: "texte", survenu_le: "date", zone: "commune" },
    valeurs_par_defaut: { consentement: true, langue: "fr" },
  },
};

export const LANGUES = {
  fr: "Français",
  fon: "Fon",
  yo: "Yoruba",
  bba: "Bariba",
  ddn: "Dendi",
  tbz: "Ditammari",
  ajg: "Adja",
  gej: "Mina",
  en: "Anglais",
};

export const METHODES_LIBELLES = {
  implant: "Implant",
  pilule: "Pilule",
  injectable: "Injectable",
  diu: "DIU / stérilet",
  preservatif: "Préservatif",
  collier: "Collier du cycle",
};

export const CANAUX = { texte: "Texte", audio: "Audio (appels)" };

export const nombre = (n) => (n ?? 0).toLocaleString("fr-FR");
