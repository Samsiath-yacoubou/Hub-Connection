import { useEffect, useState } from "react";

// Palette validée (scripts/validate_palette.js de la méthode dataviz) : 4 premières teintes,
// adjacentes, en mode clair et sombre. L'ordre des catégories est fixe : une catégorie garde
// toujours sa couleur, quel que soit le filtre.
const CLAIR = {
  series: ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"],
  autre: "#898781",
  surface: "#ffffff",
  grille: "#e1e0d9",
  axe: "#c3c2b7",
  texteDiscret: "#898781",
  sequentiel: ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"],
  vide: "#f0efec",
};

const SOMBRE = {
  series: ["#3987e5", "#d95926", "#199e70", "#c98500"],
  autre: "#898781",
  surface: "#1a2029",
  grille: "#2c3442",
  axe: "#383835",
  texteDiscret: "#98a2b3",
  sequentiel: ["#0d366b", "#104281", "#184f95", "#1c5cab", "#256abf", "#2a78d6", "#3987e5", "#5598e7", "#6da7ec", "#86b6ef", "#9ec5f4", "#b7d3f6", "#cde2fb"],
  vide: "#252c38",
};

export const ORDRE_CATEGORIES = [
  "cycle_effets_physiques",
  "corps_humeur_fertilite",
  "choix_changement_arret",
  "idees_recues_rumeurs",
  "autre",
];

export function couleurCategorie(theme, categorie) {
  const i = ORDRE_CATEGORIES.indexOf(categorie);
  return i >= 0 && i < 4 ? theme.series[i] : theme.autre;
}

// Couleur d'une case de carte de chaleur : un seul bleu, du clair (peu) au foncé (beaucoup).
export function couleurIntensite(theme, valeur, max) {
  if (!valeur) return { fond: theme.vide, encre: "inherit" };
  const rang = Math.min(theme.sequentiel.length - 1, Math.round((valeur / max) * (theme.sequentiel.length - 1)));
  const sombre = theme === SOMBRE;
  const foncee = sombre ? rang < 7 : rang >= 7;
  return { fond: theme.sequentiel[rang], encre: foncee ? "#ffffff" : "#0b0b0b" };
}

export function useTheme() {
  const requete = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const [sombre, setSombre] = useState(requete?.matches ?? false);
  useEffect(() => {
    if (!requete) return undefined;
    const ecouter = (e) => setSombre(e.matches);
    requete.addEventListener("change", ecouter);
    return () => requete.removeEventListener("change", ecouter);
  }, [requete]);
  return sombre ? SOMBRE : CLAIR;
}
