// Petites icônes au trait (24 × 24), héritent de la couleur du texte.
const TRACES = {
  tableau: "M4 13h6V4H4zm0 7h6v-5H4zm10 0h6v-9h-6zm0-16v5h6V4z",
  direct: "M12 3a3 3 0 0 1 3 3v6a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
  telecharger: "M12 4v11m0 0-4-4m4 4 4-4M5 19h14",
  messages: "M4 5h16v11H8l-4 4z",
  prise: "M9 3v5m6-5v5M7 8h10v3a5 5 0 0 1-10 0zM12 16v5",
  personnes: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm-6 9a6 6 0 0 1 12 0M17 11a3 3 0 1 0 0-6m4 15a6 6 0 0 0-4-5.6",
  institution: "M3 21h18M5 21V10m14 11V10M9 21v-7m6 7v-7M2 10l10-6 10 6z",
  fiche: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7m-7 4h5",
  outil: "M14 6a4 4 0 0 0 5 5l-9 9a2 2 0 0 1-3-3l9-9a4 4 0 0 1-2-2z",
};

export default function Icone({ nom }) {
  return (
    <svg className="icone" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={TRACES[nom]} />
    </svg>
  );
}
