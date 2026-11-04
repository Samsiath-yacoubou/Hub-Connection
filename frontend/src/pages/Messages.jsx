import { useCallback, useEffect, useState } from "react";
import { appeler, construireRequete } from "../api.js";
import { CATEGORIES, LANGUES, STATUTS, formaterDate, libelle } from "../libelles.js";

const PAR_PAGE = 50;
const FILTRES_VIDES = { source_id: "", statut: "", categorie: "", langue: "", zone: "" };

export default function Messages({ jeton, onSessionExpiree }) {
  const [sources, setSources] = useState([]);
  const [filtres, setFiltres] = useState(FILTRES_VIDES);
  const [page, setPage] = useState(0);
  const [messages, setMessages] = useState([]);
  const [ouvert, setOuvert] = useState(null);
  const [erreur, setErreur] = useState("");
  const [chargement, setChargement] = useState(false);

  const signaler = useCallback(
    (err) => {
      if (err.statut === 401) onSessionExpiree();
      setErreur(err.message);
    },
    [onSessionExpiree]
  );

  useEffect(() => {
    appeler("/admin/sources", { jeton }).then(setSources).catch(signaler);
  }, [jeton, signaler]);

  const charger = useCallback(async () => {
    setChargement(true);
    try {
      const q = construireRequete({ ...filtres, limite: PAR_PAGE, decalage: page * PAR_PAGE });
      setMessages(await appeler(`/admin/messages${q}`, { jeton }));
      setErreur("");
    } catch (err) {
      signaler(err);
    } finally {
      setChargement(false);
    }
  }, [filtres, page, jeton, signaler]);

  useEffect(() => {
    charger();
  }, [charger]);

  function changerFiltre(nom, valeur) {
    setPage(0);
    setFiltres((f) => ({ ...f, [nom]: valeur }));
  }

  async function exporter() {
    try {
      const fichier = await appeler(`/admin/export.csv${construireRequete(filtres)}`, { jeton, blob: true });
      const lien = document.createElement("a");
      lien.href = URL.createObjectURL(fichier);
      lien.download = "messages.csv";
      lien.click();
      URL.revokeObjectURL(lien.href);
    } catch (err) {
      signaler(err);
    }
  }

  const nomSource = Object.fromEntries(sources.map((s) => [s.id, s.nom]));

  return (
    <div className="page">
      <div className="titre-page">
        <h2>Messages</h2>
        <div className="actions">
          <button onClick={charger}>Actualiser</button>
          <button className="principal" onClick={exporter}>
            Exporter en CSV
          </button>
        </div>
      </div>

      <section className="carte filtres">
        <select value={filtres.source_id} onChange={(e) => changerFiltre("source_id", e.target.value)}>
          <option value="">Toutes les sources</option>
          {sources.map((s) => (
            <option key={s.id} value={s.id}>
              {s.nom}
            </option>
          ))}
        </select>
        <select value={filtres.statut} onChange={(e) => changerFiltre("statut", e.target.value)}>
          <option value="">Tous les statuts</option>
          {Object.entries(STATUTS).map(([v, t]) => (
            <option key={v} value={v}>
              {t}
            </option>
          ))}
        </select>
        <select value={filtres.categorie} onChange={(e) => changerFiltre("categorie", e.target.value)}>
          <option value="">Toutes les préoccupations</option>
          {Object.entries(CATEGORIES).map(([v, t]) => (
            <option key={v} value={v}>
              {t}
            </option>
          ))}
        </select>
        <input placeholder="Langue (fr, fon…)" value={filtres.langue} onChange={(e) => changerFiltre("langue", e.target.value.trim().toLowerCase())} />
        <input placeholder="Zone" value={filtres.zone} onChange={(e) => changerFiltre("zone", e.target.value)} />
        <button
          className="lien"
          onClick={() => {
            setPage(0);
            setFiltres(FILTRES_VIDES);
          }}
        >
          Effacer
        </button>
      </section>

      {erreur && <p className="alerte erreur">{erreur}</p>}

      <section className="carte tableau-conteneur">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Source</th>
              <th>Langue</th>
              <th>Texte (français)</th>
              <th>Préoccupation</th>
              <th>Méthode</th>
              <th>Zone</th>
              <th>Statut</th>
            </tr>
          </thead>
          <tbody>
            {!chargement && messages.length === 0 && (
              <tr>
                <td colSpan={8} className="discret">
                  Aucun message ne correspond.
                </td>
              </tr>
            )}
            {messages.map((m) => (
              <MessageLigne
                key={m.id}
                message={m}
                source={nomSource[m.source_id] || `#${m.source_id}`}
                ouvert={ouvert === m.id}
                jeton={jeton}
                onBasculer={() => setOuvert(ouvert === m.id ? null : m.id)}
              />
            ))}
          </tbody>
        </table>
      </section>

      <div className="pagination">
        <button disabled={page === 0} onClick={() => setPage(page - 1)}>
          ← Précédents
        </button>
        <span className="discret">Page {page + 1}</span>
        <button disabled={messages.length < PAR_PAGE} onClick={() => setPage(page + 1)}>
          Suivants →
        </button>
      </div>
    </div>
  );
}

function Ecoute({ id, jeton }) {
  const [adresse, setAdresse] = useState(null);
  const [erreur, setErreur] = useState("");
  useEffect(() => () => adresse && URL.revokeObjectURL(adresse), [adresse]);
  async function charger() {
    try {
      setAdresse(URL.createObjectURL(await appeler(`/admin/messages/${id}/audio`, { jeton, blob: true })));
    } catch (err) {
      setErreur(err.message);
    }
  }
  if (erreur) return <span className="alerte erreur">{erreur}</span>;
  if (!adresse) return <button onClick={charger}>Écouter l'enregistrement</button>;
  return <audio controls autoPlay src={adresse} />;
}

function MessageLigne({ message: m, source, ouvert, onBasculer, jeton }) {
  return (
    <>
      <tr className="cliquable" onClick={onBasculer}>
        <td>{formaterDate(m.survenu_le)}</td>
        <td>{source}</td>
        <td>
          {LANGUES[m.langue] || m.langue || "—"}
          {m.canal === "audio" && <span className="badge">audio</span>}
        </td>
        <td className="texte">{m.texte_fr || <span className="discret">{m.canal === "audio" ? "(enregistrement audio)" : m.contenu}</span>}</td>
        <td>
          {m.categorie ? libelle(CATEGORIES, m.categorie) : "—"}
          {m.classe_par === "mots_cles" && <span className="badge gris" title="Classement provisoire par mots-clés">provisoire</span>}
        </td>
        <td>{m.methode || "—"}</td>
        <td>{m.zone || "—"}</td>
        <td>
          <span className={`badge statut-${m.statut}`}>{libelle(STATUTS, m.statut)}</span>
        </td>
      </tr>
      {ouvert && (
        <tr className="detail">
          <td colSpan={8}>
            <dl>
              <dt>Identifiant chez la source</dt>
              <dd>{m.id_externe}</dd>
              <dt>Texte d'origine (anonymisé)</dt>
              <dd>{m.contenu || "—"}</dd>
              {(m.audio_disponible || m.audio_url) && (
                <>
                  <dt>Enregistrement</dt>
                  <dd>{m.audio_disponible ? <Ecoute id={m.id} jeton={jeton} /> : m.audio_url}</dd>
                </>
              )}
              {(m.motif_declare || m.duree_s || m.issue_appel) && (
                <>
                  <dt>Fiche de la conseillère</dt>
                  <dd>
                    {m.motif_declare ? libelle(CATEGORIES, m.motif_declare) : "préoccupation non notée"}
                    {m.motif_declare && m.categorie && (
                      <span className={`badge ${m.motif_declare === m.categorie ? "vert" : "statut-en_attente"}`}>
                        {m.motif_declare === m.categorie ? "accord avec l'IA" : "désaccord avec l'IA"}
                      </span>
                    )}
                    {m.duree_s ? ` · ${Math.round(m.duree_s / 60)} min` : ""}
                    {m.issue_appel ? ` · ${m.issue_appel}` : ""}
                  </dd>
                </>
              )}
              {m.transcription && (
                <>
                  <dt>Transcription</dt>
                  <dd>{m.transcription}</dd>
                </>
              )}
              <dt>Tranche d'âge</dt>
              <dd>{m.tranche_age || "—"}</dd>
              <dt>Reçu le</dt>
              <dd>{formaterDate(m.recu_le)}</dd>
              {m.erreur && (
                <>
                  <dt>Remarque</dt>
                  <dd>{m.erreur}</dd>
                </>
              )}
            </dl>
          </td>
        </tr>
      )}
    </>
  );
}
