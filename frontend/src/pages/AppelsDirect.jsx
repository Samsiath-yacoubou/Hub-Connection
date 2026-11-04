import { useEffect, useMemo, useRef, useState } from "react";
import { CATEGORIES, LANGUES, formaterDate } from "../libelles.js";

const LOCUTEURS = { appelante: "Appelante", conseillere: "Conseillère", mixte: "Appel" };

function minutes(secondes) {
  const s = Math.max(0, Math.round(secondes));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// Applique un événement reçu du hub à la liste des appels
function appliquer(appels, e) {
  if (e.type === "etat") return Object.fromEntries(e.appels.map((a) => [a.appel_id, a]));
  const courant = appels[e.appel_id] || { appel_id: e.appel_id, segments: [] };
  if (e.type === "debut") return { ...appels, [e.appel_id]: { ...e, segments: e.segments || [] } };
  if (e.type === "fin") return { ...appels, [e.appel_id]: { ...courant, ...e, segments: courant.segments } };
  if (e.type === "segment") {
    const { type, appel_id, ...segment } = e;
    const autres = courant.segments.filter((s) => s.sequence !== segment.sequence);
    return { ...appels, [e.appel_id]: { ...courant, segments: [...autres, segment].sort((a, b) => a.sequence - b.sequence) } };
  }
  return appels;
}

function Duree({ appel }) {
  const [, tic] = useState(0);
  useEffect(() => {
    if (appel.etat !== "en_cours") return undefined;
    const minuteur = setInterval(() => tic((n) => n + 1), 1000);
    return () => clearInterval(minuteur);
  }, [appel.etat]);
  const secondes = appel.etat === "en_cours" ? (Date.now() - new Date(appel.debut)) / 1000 : appel.duree_s;
  return <span className="tabulaire">{minutes(secondes)}</span>;
}

function EtatSegment({ s }) {
  if (s.etat === "en_cours") return <span className="discret">traduction en cours…</span>;
  if (s.etat === "en_attente") return <span className="discret">en attente de l'API de langue</span>;
  if (s.etat === "erreur") return <span className="texte-erreur">traduction impossible : {s.erreur}</span>;
  return null;
}

function Transcription({ appel }) {
  const fin = useRef(null);
  useEffect(() => {
    fin.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [appel.segments.length, appel.etat]);

  return (
    <section className="carte transcription">
      <div className="titre-page">
        <h3>
          {appel.source} · <Duree appel={appel} />
        </h3>
        <span className={`badge ${appel.etat === "en_cours" ? "statut-erreur" : appel.etat === "termine" ? "vert" : "gris"}`}>
          {appel.etat === "en_cours" ? "● en direct" : appel.etat === "finalisation" ? "enregistrement…" : appel.etat === "termine" ? "terminé" : appel.etat}
        </span>
      </div>
      {appel.segments.length === 0 && <p className="discret">En attente de parole…</p>}
      <ol className="fil">
        {appel.segments.map((s) => (
          <li key={s.sequence} className={`replique piste-${s.piste}`}>
            <div className="replique-entete">
              <span className="tabulaire discret">{minutes(s.debut_s)}</span>
              <strong>{LOCUTEURS[s.piste]}</strong>
              {s.langue && <span className="badge">{LANGUES[s.langue] || s.langue}</span>}
            </div>
            {s.traduction && <p className="replique-traduction">{s.traduction}</p>}
            {s.transcription && s.transcription !== s.traduction && <p className="replique-originale">{s.transcription}</p>}
            <EtatSegment s={s} />
          </li>
        ))}
      </ol>
      {appel.etat === "termine" && (
        <p className="alerte succes">
          Appel enregistré (message n°{appel.message_id})
          {appel.categorie ? ` · préoccupation : ${CATEGORIES[appel.categorie] || appel.categorie}` : " · classement en attente de la traduction"}.
        </p>
      )}
      <div ref={fin} />
    </section>
  );
}

export default function AppelsDirect({ jeton, onSessionExpiree }) {
  const [appels, setAppels] = useState({});
  const [apiBranchee, setApiBranchee] = useState(null);
  const [connexion, setConnexion] = useState("connexion");
  const [choisi, setChoisi] = useState(null);

  useEffect(() => {
    let ws;
    let fermeVolontaire = false;
    let relance;
    function connecter() {
      setConnexion("connexion");
      ws = new WebSocket(`${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/admin/appels/direct`);
      ws.onopen = () => ws.send(JSON.stringify({ jeton }));
      ws.onmessage = (m) => {
        const e = JSON.parse(m.data);
        if (e.type === "erreur") {
          fermeVolontaire = true;
          onSessionExpiree();
          return;
        }
        if (e.type === "etat") {
          setApiBranchee(e.api_langue_branchee);
          setConnexion("ok");
        }
        setAppels((a) => appliquer(a, e));
        if (e.type === "debut") setChoisi((c) => c ?? e.appel_id);
      };
      ws.onclose = () => {
        if (fermeVolontaire) return;
        setConnexion("perdue");
        relance = setTimeout(connecter, 3000);
      };
    }
    connecter();
    return () => {
      fermeVolontaire = true;
      clearTimeout(relance);
      ws?.close();
    };
  }, [jeton, onSessionExpiree]);

  const liste = useMemo(
    // Appels en cours d'abord, puis du plus récent au plus ancien
    () => Object.values(appels).sort((a, b) => (b.etat === "en_cours") - (a.etat === "en_cours") || (a.debut < b.debut ? 1 : -1)),
    [appels]
  );
  const enCours = liste.filter((a) => a.etat === "en_cours");
  const selection = appels[choisi] || enCours[0] || liste[0];

  return (
    <div className="page">
      <div className="titre-page">
        <h2>Appels en direct</h2>
        <span className={`connexion-etat ${connexion}`}>
          <span className="pastille" />
          {connexion === "ok" ? "Connecté au hub" : connexion === "perdue" ? "Connexion perdue, nouvelle tentative…" : "Connexion…"}
        </span>
      </div>
      <p className="discret">
        Pendant l'appel, la ligne verte transmet le son au hub ; chaque phrase est transcrite et traduite en français par l'API de langue
        et s'affiche ici. À la fin, l'appel est enregistré et classé automatiquement. Seule la parole de l'appelante est conservée.
      </p>
      {apiBranchee === false && (
        <p className="alerte erreur">
          L'API de langue n'est pas branchée : les appels sont reçus et enregistrés, mais ne seront traduits qu'une fois l'API branchée.
        </p>
      )}

      <div className="appels-direct">
        <section className="carte liste-appels">
          <h3>
            En cours <span className="badge">{enCours.length}</span>
          </h3>
          {liste.length === 0 && <p className="discret">Aucun appel pour l'instant.</p>}
          <ul>
            {liste.map((a) => (
              <li key={a.appel_id}>
                <button className={selection?.appel_id === a.appel_id ? "appel-item actif" : "appel-item"} onClick={() => setChoisi(a.appel_id)}>
                  <span className={`pastille ${a.etat === "en_cours" ? "direct" : ""}`} />
                  <span className="appel-texte">
                    <strong>{a.source}</strong>
                    <span className="discret">
                      {formaterDate(a.debut)} · <Duree appel={a} /> · {a.segments.length} phrase(s)
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
        {selection ? <Transcription appel={selection} /> : <section className="carte transcription discret">Sélectionnez un appel.</section>}
      </div>
    </div>
  );
}
