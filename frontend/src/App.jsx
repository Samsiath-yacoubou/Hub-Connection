import { useCallback, useEffect, useState } from "react";
import { appeler } from "./api.js";
import TableauDeBord from "./pages/TableauDeBord.jsx";
import Sources from "./pages/Sources.jsx";
import Messages from "./pages/Messages.jsx";
import Simulateur from "./pages/Simulateur.jsx";
import FicheAppel from "./pages/FicheAppel.jsx";
import AppelsDirect from "./pages/AppelsDirect.jsx";
import Ambassadrices from "./pages/Ambassadrices.jsx";
import JeuxDeDonnees from "./pages/JeuxDeDonnees.jsx";
import Institutions from "./pages/Institutions.jsx";
import EspaceAmbassadrice from "./ambassadrice/EspaceAmbassadrice.jsx";
import Icone from "./Icone.jsx";

// Navigation par rubriques. « roles » : qui voit la page (admin = équipe du projet, institution = partenaire institutionnel).
const RUBRIQUES = [
  {
    titre: "Pilotage",
    pages: [
      { id: "bord", titre: "Tableau de bord", icone: "tableau", Composant: TableauDeBord, roles: ["admin", "institution"] },
      { id: "direct", titre: "Appels en direct", icone: "direct", Composant: AppelsDirect, roles: ["admin"] },
    ],
  },
  {
    titre: "Données",
    pages: [
      { id: "donnees", titre: "Jeux de données", icone: "telecharger", Composant: JeuxDeDonnees, roles: ["admin", "institution"] },
      { id: "messages", titre: "Messages", icone: "messages", Composant: Messages, roles: ["admin"] },
    ],
  },
  {
    titre: "Connexions",
    pages: [
      { id: "sources", titre: "Solutions connectées", icone: "prise", Composant: Sources, roles: ["admin"] },
      { id: "ambassadrices", titre: "Ambassadrices", icone: "personnes", Composant: Ambassadrices, roles: ["admin"] },
      { id: "institutions", titre: "Institutions", icone: "institution", Composant: Institutions, roles: ["admin"] },
    ],
  },
  {
    titre: "Outils",
    pages: [
      { id: "fiche", titre: "Fiche d'appel", icone: "fiche", Composant: FicheAppel, roles: ["admin"] },
      { id: "simulateur", titre: "Simulateur", icone: "outil", Composant: Simulateur, roles: ["admin"] },
    ],
  },
];

const PAGES = RUBRIQUES.flatMap((r) => r.pages);

// Lien personnel d'une ambassadrice : #/ambassadrice/<jeton>?facebook=ok
function lireRouteAmbassadrice() {
  const m = window.location.hash.match(/^#\/ambassadrice\/([^?]+)(?:\?(.*))?$/);
  if (!m) return null;
  return { jeton: decodeURIComponent(m[1]), facebook: new URLSearchParams(m[2] || "").get("facebook") };
}

const lirePage = () => window.location.hash.replace(/^#\//, "") || "bord";

function lireSession() {
  try {
    return JSON.parse(sessionStorage.getItem("hub_session") || "null");
  } catch {
    return null;
  }
}

function Connexion({ onConnecte }) {
  const [jeton, setJeton] = useState("");
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(false);

  async function valider(e) {
    e.preventDefault();
    setEnCours(true);
    setErreur("");
    try {
      const profil = await appeler("/donnees/moi", { jeton: jeton.trim() });
      onConnecte({ jeton: jeton.trim(), profil });
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="connexion">
      <form className="carte" onSubmit={valider}>
        <div className="connexion-marque">
          <span className="logo" aria-hidden="true" />
          <div>
            <h1>Plateforme PF</h1>
            <p className="discret">Préoccupations des femmes en contraception, en temps réel</p>
          </div>
        </div>
        <label>
          Clé d'accès
          <input
            type="password"
            value={jeton}
            onChange={(e) => setJeton(e.target.value)}
            placeholder="Clé institution (inst_…) ou jeton administrateur"
            autoFocus
            required
          />
        </label>
        {erreur && <p className="alerte erreur">{erreur}</p>}
        <button className="principal" disabled={enCours}>
          {enCours ? "Vérification…" : "Se connecter"}
        </button>
        <p className="discret petit">
          Les institutions partenaires reçoivent leur clé de l'équipe du projet. Les données affichées sont anonymisées.
        </p>
      </form>
    </div>
  );
}

export default function App() {
  const [ambassadrice, setAmbassadrice] = useState(lireRouteAmbassadrice);
  useEffect(() => {
    const ecouter = () => setAmbassadrice(lireRouteAmbassadrice());
    window.addEventListener("hashchange", ecouter);
    return () => window.removeEventListener("hashchange", ecouter);
  }, []);
  if (ambassadrice) return <EspaceAmbassadrice jeton={ambassadrice.jeton} retourFacebook={ambassadrice.facebook} />;
  return <Espace />;
}

function Espace() {
  const [session, setSession] = useState(lireSession);
  const [page, setPage] = useState(lirePage);

  useEffect(() => {
    const ecouter = () => setPage(lirePage());
    window.addEventListener("hashchange", ecouter);
    return () => window.removeEventListener("hashchange", ecouter);
  }, []);

  function connecter(valeur) {
    try {
      sessionStorage.setItem("hub_session", JSON.stringify(valeur));
    } catch {
      /* stockage indisponible : la session durera le temps de l'onglet */
    }
    setSession(valeur);
  }

  const deconnecter = useCallback(() => {
    try {
      sessionStorage.removeItem("hub_session");
    } catch {
      /* rien à faire */
    }
    setSession(null);
  }, []);

  if (!session) return <Connexion onConnecte={connecter} />;

  const { role, nom, niveau } = session.profil;
  const visibles = PAGES.filter((p) => p.roles.includes(role));
  const courante = visibles.find((p) => p.id === page) || visibles[0];
  const { Composant } = courante;

  return (
    <div className="appli">
      <aside className="barre-laterale">
        <div className="marque-laterale">
          <span className="logo" aria-hidden="true" />
          <div>
            <strong>Plateforme PF</strong>
            <span className="discret petit">Connexion des solutions</span>
          </div>
        </div>
        <nav aria-label="Navigation principale">
          {RUBRIQUES.map((r) => {
            const pages = r.pages.filter((p) => p.roles.includes(role));
            if (!pages.length) return null;
            return (
              <div key={r.titre} className="rubrique">
                <span className="rubrique-titre">{r.titre}</span>
                {pages.map((p) => (
                  <a key={p.id} href={`#/${p.id}`} className={p.id === courante.id ? "lien-nav actif" : "lien-nav"}
                     aria-current={p.id === courante.id ? "page" : undefined}>
                    <Icone nom={p.icone} />
                    {p.titre}
                  </a>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="profil">
          <div>
            <strong>{nom}</strong>
            <span className="discret petit">
              {role === "admin" ? "Équipe du projet" : `Institution · accès ${niveau === "detaille" ? "détaillé" : "agrégé"}`}
            </span>
          </div>
          <button className="lien" onClick={deconnecter}>
            Se déconnecter
          </button>
        </div>
      </aside>
      <main className="contenu">
        <Composant jeton={session.jeton} profil={session.profil} onSessionExpiree={deconnecter} />
      </main>
    </div>
  );
}
