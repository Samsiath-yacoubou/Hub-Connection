import { useCallback, useEffect, useState } from "react";
import { appeler, construireRequete } from "../api.js";
import { CATEGORIES, LANGUES } from "../libelles.js";
import Icone from "../Icone.jsx";

const PERIODES = [
  { id: "30", titre: "30 jours", jours: 30 },
  { id: "90", titre: "90 jours", jours: 90 },
  { id: "365", titre: "12 mois", jours: 365 },
  { id: "tout", titre: "Tout", jours: null },
  { id: "libre", titre: "Dates…", jours: null },
];
const FORMATS = { csv: "CSV", xlsx: "Excel", json: "JSON" };
const NIVEAUX = { agrege: "Agrégé", detaille: "Détaillé" };

function nomDepuisEntete(reponseEntete, defaut) {
  const m = /filename="([^"]+)"/.exec(reponseEntete || "");
  return m ? m[1] : defaut;
}

function Dictionnaire({ colonnes }) {
  return (
    <table className="dictionnaire">
      <thead>
        <tr>
          <th>Variable</th>
          <th>Type</th>
          <th>Description</th>
        </tr>
      </thead>
      <tbody>
        {colonnes.map((c) => (
          <tr key={c.nom}>
            <td>
              <code>{c.nom}</code>
            </td>
            <td>{c.type}</td>
            <td>{c.description}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function CarteJeu({ jeu, telecharger, enCours }) {
  const [ouvert, setOuvert] = useState(false);
  return (
    <article className={`carte jeu ${jeu.accessible ? "" : "verrouille"}`}>
      <header className="jeu-entete">
        <h3>{jeu.titre}</h3>
        <span className={`badge ${jeu.niveau === "detaille" ? "statut-en_attente" : "vert"}`}>{NIVEAUX[jeu.niveau]}</span>
      </header>
      <p>{jeu.description}</p>
      {jeu.usages.length > 0 && (
        <ul className="usages">
          {jeu.usages.map((u) => (
            <li key={u}>{u}</li>
          ))}
        </ul>
      )}
      <p className="discret petit">
        {jeu.colonnes.length} variables
        {jeu.secret_statistique ? " · secret statistique appliqué" : ""}
      </p>
      {jeu.accessible ? (
        <div className="actions">
          {Object.entries(FORMATS).map(([f, t]) => (
            <button key={f} className={f === "xlsx" ? "principal" : ""} onClick={() => telecharger(jeu, f)} disabled={enCours === `${jeu.id}.${f}`}>
              <Icone nom="telecharger" /> {enCours === `${jeu.id}.${f}` ? "Préparation…" : t}
            </button>
          ))}
        </div>
      ) : (
        <p className="alerte erreur petit">Accès détaillé requis : demandez-le à l'équipe du projet.</p>
      )}
      <button className="lien" onClick={() => setOuvert(!ouvert)} aria-expanded={ouvert}>
        {ouvert ? "Masquer le dictionnaire des variables" : "Voir le dictionnaire des variables"}
      </button>
      {ouvert && (
        <div className="defilement-x">
          <Dictionnaire colonnes={jeu.colonnes} />
        </div>
      )}
    </article>
  );
}

export default function JeuxDeDonnees({ jeton, profil, onSessionExpiree }) {
  const [catalogue, setCatalogue] = useState(null);
  const [periode, setPeriode] = useState("365");
  const [dates, setDates] = useState({ depuis: "", jusqua: "" });
  const [filtres, setFiltres] = useState({ zone: "", langue: "", categorie: "" });
  const [erreur, setErreur] = useState("");
  const [info, setInfo] = useState("");
  const [enCours, setEnCours] = useState("");

  const signaler = useCallback(
    (err) => {
      if (err.statut === 401) onSessionExpiree();
      setInfo("");
      setErreur(err.message);
    },
    [onSessionExpiree]
  );

  useEffect(() => {
    appeler("/donnees/catalogue", { jeton }).then(setCatalogue).catch(signaler);
  }, [jeton, signaler]);

  function parametres() {
    const p = { ...filtres };
    const choix = PERIODES.find((x) => x.id === periode);
    if (choix.jours) p.depuis = new Date(Date.now() - choix.jours * 86400000).toISOString();
    if (periode === "libre") {
      if (dates.depuis) p.depuis = new Date(`${dates.depuis}T00:00:00`).toISOString();
      if (dates.jusqua) p.jusqua = new Date(`${dates.jusqua}T23:59:59`).toISOString();
    }
    return p;
  }

  async function telecharger(jeu, format) {
    setErreur("");
    setEnCours(`${jeu.id}.${format}`);
    try {
      const reponse = await fetch(`/donnees/jeux/${jeu.id}${construireRequete({ ...parametres(), format })}`, {
        headers: { Authorization: `Bearer ${jeton}` },
      });
      if (!reponse.ok) {
        const corps = await reponse.json().catch(() => ({}));
        throw Object.assign(new Error(corps.detail || `Erreur ${reponse.status}`), { statut: reponse.status });
      }
      const fichier = await reponse.blob();
      const lien = document.createElement("a");
      lien.href = URL.createObjectURL(fichier);
      lien.download = nomDepuisEntete(reponse.headers.get("content-disposition"), `${jeu.id}.${format}`);
      lien.click();
      URL.revokeObjectURL(lien.href);
      setInfo(`« ${jeu.titre} » téléchargé (${FORMATS[format]}).`);
    } catch (err) {
      signaler(err);
    } finally {
      setEnCours("");
    }
  }

  if (!catalogue) return erreur ? <p className="alerte erreur">{erreur}</p> : <p className="discret">Chargement du catalogue…</p>;

  const exempleApi = `curl -H "Authorization: Bearer ${profil.role === "admin" ? "<clé>" : "<votre clé inst_…>"}" \\
  "${window.location.origin}/donnees/jeux/agregats_hebdomadaires?format=csv&depuis=2026-01-01"`;

  return (
    <div className="page">
      <div className="titre-page">
        <div>
          <h2>Jeux de données</h2>
          <p className="discret">
            Téléchargez les données anonymisées de la plateforme pour vos analyses, rapports et travaux de planification.
          </p>
        </div>
      </div>

      <section className="barre-filtres">
        <div className="segments" role="group" aria-label="Période">
          {PERIODES.map((p) => (
            <button key={p.id} className={periode === p.id ? "segment actif" : "segment"} onClick={() => setPeriode(p.id)}>
              {p.titre}
            </button>
          ))}
        </div>
        {periode === "libre" && (
          <>
            <input type="date" aria-label="Depuis" value={dates.depuis} onChange={(e) => setDates({ ...dates, depuis: e.target.value })} />
            <input type="date" aria-label="Jusqu'à" value={dates.jusqua} onChange={(e) => setDates({ ...dates, jusqua: e.target.value })} />
          </>
        )}
        <select aria-label="Zone" value={filtres.zone} onChange={(e) => setFiltres({ ...filtres, zone: e.target.value })}>
          <option value="">Toutes les zones</option>
          {catalogue.filtres.zones.map((z) => (
            <option key={z}>{z}</option>
          ))}
        </select>
        <select aria-label="Langue" value={filtres.langue} onChange={(e) => setFiltres({ ...filtres, langue: e.target.value })}>
          <option value="">Toutes les langues</option>
          {catalogue.filtres.langues.map((l) => (
            <option key={l} value={l}>
              {LANGUES[l] || l}
            </option>
          ))}
        </select>
        <select aria-label="Préoccupation" value={filtres.categorie} onChange={(e) => setFiltres({ ...filtres, categorie: e.target.value })}>
          <option value="">Toutes les préoccupations</option>
          {catalogue.filtres.categories.map((c) => (
            <option key={c} value={c}>
              {CATEGORIES[c]}
            </option>
          ))}
        </select>
      </section>
      <p className="discret petit">Les filtres s'appliquent à tous les téléchargements ci-dessous.</p>

      {erreur && <p className="alerte erreur">{erreur}</p>}
      {info && <p className="alerte succes">{info}</p>}

      <div className="grille-jeux">
        {catalogue.jeux.map((j) => (
          <CarteJeu key={j.id} jeu={j} telecharger={telecharger} enCours={enCours} />
        ))}
      </div>

      <div className="grille-tableau">
        <section className="carte">
          <h3>Conditions d'utilisation</h3>
          <p>{catalogue.licence}</p>
          <p className="discret petit">
            Protection des personnes : aucune donnée directement identifiante ; nom des solutions partenaires remplacé par leur type ;
            dans les jeux agrégés, les effectifs inférieurs à {catalogue.seuil_secret} sont masqués (secret statistique). Chaque
            téléchargement est enregistré.
          </p>
        </section>
        <section className="carte">
          <h3>Accès automatique (API)</h3>
          <p className="discret">
            Vos équipes techniques peuvent récupérer les jeux directement depuis R, Python, Stata ou un entrepôt de données, avec la même
            clé.
          </p>
          <pre className="code">{exempleApi}</pre>
          <p className="discret petit">
            Paramètres : <code>format</code> (csv, xlsx, json), <code>depuis</code>, <code>jusqua</code>, <code>zone</code>,{" "}
            <code>langue</code>, <code>categorie</code>. Catalogue complet : <code>/donnees/catalogue</code>.
          </p>
        </section>
      </div>
    </div>
  );
}
