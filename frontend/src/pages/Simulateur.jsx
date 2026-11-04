import { useState } from "react";
import { appeler } from "../api.js";

function exemple() {
  // Heure locale avec son décalage (ex. 2026-11-04T09:34:00+01:00)
  const d = new Date();
  const deux = (n) => String(Math.abs(n)).padStart(2, "0");
  const decalage = -d.getTimezoneOffset();
  const maintenant =
    `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}T${deux(d.getHours())}:${deux(d.getMinutes())}:${deux(d.getSeconds())}` +
    `${decalage >= 0 ? "+" : "-"}${deux(Math.floor(Math.abs(decalage) / 60))}:${deux(Math.abs(decalage) % 60)}`;
  const suffixe = Date.now().toString(36);
  return JSON.stringify(
    {
      messages: [
        {
          id_externe: `test-${suffixe}-1`,
          contenu: "Depuis que j'ai l'implant, j'ai des maux de tête tous les jours",
          langue: "fr",
          survenu_le: maintenant,
          zone: "Cotonou",
          tranche_age: "15-24",
          consentement: true,
        },
        {
          id_externe: `test-${suffixe}-2`,
          canal: "audio",
          audio_url: "https://exemple.bj/appels/test.mp3",
          langue: "fon",
          survenu_le: maintenant,
          zone: "Abomey",
          consentement: true,
        },
        {
          id_externe: `test-${suffixe}-3`,
          contenu: "Cette femme n'a pas donné son accord",
          langue: "fr",
          survenu_le: maintenant,
          consentement: false,
        },
      ],
    },
    null,
    2
  );
}

function Rapport({ rapport }) {
  return (
    <div className="carte rapport">
      <h3>Réponse du hub</h3>
      <div className="chiffres">
        <div className="chiffre">
          <span className="valeur">{rapport.recus}</span>
          <span className="discret">reçus</span>
        </div>
        <div className="chiffre statut-traite">
          <span className="valeur">{rapport.crees}</span>
          <span className="discret">enregistrés</span>
        </div>
        <div className="chiffre">
          <span className="valeur">{rapport.doublons}</span>
          <span className="discret">doublons</span>
        </div>
        <div className="chiffre statut-en_attente">
          <span className="valeur">{rapport.refuses_consentement}</span>
          <span className="discret">sans consentement</span>
        </div>
        <div className="chiffre statut-erreur">
          <span className="valeur">{rapport.erreurs.length}</span>
          <span className="discret">invalides</span>
        </div>
      </div>
      {rapport.erreurs.length > 0 && (
        <ul className="liste-erreurs">
          {rapport.erreurs.map((e) => (
            <li key={e.index}>
              Message n°{e.index + 1} : {e.detail}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function Simulateur() {
  const [cle, setCle] = useState("");
  const [connexion, setConnexion] = useState(null);
  const [corps, setCorps] = useState(exemple);
  const [fichier, setFichier] = useState(null);
  const [rapport, setRapport] = useState(null);
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(false);

  async function executer(fn) {
    setErreur("");
    setRapport(null);
    setEnCours(true);
    try {
      await fn();
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(false);
    }
  }

  const tester = () =>
    executer(async () => {
      setConnexion(null);
      setConnexion(await appeler("/v1/connexion", { cle: cle.trim() }));
    });

  const envoyer = () =>
    executer(async () => {
      let donnees;
      try {
        donnees = JSON.parse(corps);
      } catch (err) {
        throw new Error(`JSON invalide : ${err.message}`);
      }
      setRapport(await appeler("/v1/messages", { methode: "POST", cle: cle.trim(), corps: donnees }));
    });

  const importer = () =>
    executer(async () => {
      const formulaire = new FormData();
      formulaire.append("fichier", fichier);
      setRapport(await appeler("/v1/fichier", { methode: "POST", cle: cle.trim(), formulaire }));
    });

  return (
    <div className="page">
      <div className="titre-page">
        <h2>Simulateur de solution partenaire</h2>
      </div>
      <p className="discret">
        Cet écran se comporte comme une ligne verte, un chatbot ou une application qui envoie ses données au hub. Il utilise la clé API
        de la solution (onglet « Solutions connectées »), et non le jeton administrateur.
      </p>

      <section className="carte">
        <label>
          Clé API de la solution
          <div className="ligne">
            <input type="password" value={cle} onChange={(e) => setCle(e.target.value)} placeholder="hub_…" />
            <button onClick={tester} disabled={!cle.trim() || enCours}>
              Tester la connexion
            </button>
          </div>
        </label>
        {connexion && (
          <p className="alerte succes">
            Connectée en tant que « {connexion.source} » (mode {connexion.mode}).
          </p>
        )}
      </section>

      <div className="grille deux">
        <section className="carte">
          <div className="titre-page">
            <h3>Envoyer des messages (push)</h3>
            <button className="lien" onClick={() => setCorps(exemple())}>
              Nouvel exemple
            </button>
          </div>
          <textarea rows={22} value={corps} onChange={(e) => setCorps(e.target.value)} spellCheck={false} />
          <button className="principal" onClick={envoyer} disabled={!cle.trim() || enCours}>
            Envoyer au hub
          </button>
        </section>

        <section className="carte">
          <h3>Importer un fichier</h3>
          <p className="discret">
            CSV (séparateur « ; » ou « , ») ou JSON. Colonnes attendues : id_externe, contenu, langue, survenu_le, zone, consentement
            (oui/non).
          </p>
          <input type="file" accept=".csv,.json" onChange={(e) => setFichier(e.target.files[0] || null)} />
          <button className="principal" onClick={importer} disabled={!cle.trim() || !fichier || enCours}>
            Importer
          </button>
        </section>
      </div>

      {erreur && <p className="alerte erreur">{erreur}</p>}
      {rapport && <Rapport rapport={rapport} />}
    </div>
  );
}
