import { useCallback, useEffect, useState } from "react";
import { appeler } from "../api.js";
import { MODELES_CONFIG, MODELES_CONNECTEUR, MODES, TYPES_SOURCE, formaterDate, libelle } from "../libelles.js";

const ADRESSE_HUB = window.location.origin;

function lireJson(texte) {
  if (!texte.trim()) return {};
  const valeur = JSON.parse(texte);
  if (typeof valeur !== "object" || Array.isArray(valeur) || valeur === null) throw new Error("La config doit être un objet JSON { ... }");
  return valeur;
}

function CleAffichee({ nom, cle, webhook, onFermer }) {
  const [copie, setCopie] = useState(false);
  async function copier() {
    try {
      await navigator.clipboard.writeText(cle);
      setCopie(true);
    } catch {
      setCopie(false);
    }
  }
  return (
    <div className="carte cle-affichee">
      <h3>Clé API de « {nom} »</h3>
      <p>
        Transmettez-la à la solution partenaire. <strong>Elle ne sera plus jamais affichée</strong> : en cas de perte, il faudra en
        générer une nouvelle.
      </p>
      <code className="cle">{cle}</code>
      {webhook && (
        <>
          <p>
            <strong>Adresse du webhook</strong> à coller dans la plateforme du chatbot
            {webhook === "meta" ? " (Meta n'accepte pas d'en-tête : la clé est dans l'adresse)" : " (avec l'en-tête X-API-Key si possible)"} :
          </p>
          <code className="cle">
            {ADRESSE_HUB}/v1/webhooks/{webhook}
            {webhook === "meta" ? `?cle=${cle}` : ""}
          </code>
        </>
      )}
      <div className="actions">
        <button className="principal" onClick={copier}>
          {copie ? "Copiée ✓" : "Copier"}
        </button>
        <button onClick={onFermer}>J'ai noté la clé</button>
      </div>
    </div>
  );
}

function FormulaireSource({ jeton, onCree, onAnnuler }) {
  const [modele, setModele] = useState("aucun");
  const [nom, setNom] = useState("");
  const [type, setType] = useState("ligne_verte");
  const [mode, setMode] = useState("push");
  const [pays, setPays] = useState("BJ");
  const [config, setConfig] = useState("{}");
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(false);

  function changerMode(m) {
    setMode(m);
    setConfig(JSON.stringify(MODELES_CONFIG[m], null, 2));
  }

  function changerModele(id) {
    setModele(id);
    const m = MODELES_CONNECTEUR[id];
    if (!m.mode) return;
    setType(m.type);
    setMode(m.mode);
    setConfig(JSON.stringify(m.config ?? MODELES_CONFIG[m.mode], null, 2));
  }

  async function envoyer(e) {
    e.preventDefault();
    setErreur("");
    let configObjet;
    try {
      configObjet = lireJson(config);
    } catch (err) {
      setErreur(`Config invalide : ${err.message}`);
      return;
    }
    setEnCours(true);
    try {
      const source = await appeler("/admin/sources", {
        methode: "POST",
        jeton,
        corps: { nom: nom.trim(), type, mode, pays: pays.trim().toUpperCase(), config: configObjet },
      });
      onCree({ ...source, webhook: MODELES_CONNECTEUR[modele].webhook });
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <form className="carte formulaire" onSubmit={envoyer}>
      <h3>Connecter une nouvelle solution</h3>
      <label>
        Modèle
        <select value={modele} onChange={(e) => changerModele(e.target.value)}>
          {Object.entries(MODELES_CONNECTEUR).map(([v, m]) => (
            <option key={v} value={v}>
              {m.titre}
            </option>
          ))}
        </select>
      </label>
      <p className="discret">
        Les secrets s'écrivent <code>{"${NOM_VARIABLE}"}</code> : leur valeur est lue dans le fichier .env du hub et n'est jamais
        stockée en base.
      </p>
      <div className="champs">
        <label>
          Nom
          <input value={nom} onChange={(e) => setNom(e.target.value)} placeholder="Ex. Ligne Verte ABMS" required minLength={2} />
        </label>
        <label>
          Type
          <select value={type} onChange={(e) => setType(e.target.value)}>
            {Object.entries(TYPES_SOURCE).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label>
          Mode de connexion
          <select value={mode} onChange={(e) => changerMode(e.target.value)}>
            {Object.entries(MODES).filter(([v]) => v !== "don").map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label>
          Pays (code)
          <input value={pays} onChange={(e) => setPays(e.target.value)} maxLength={2} minLength={2} required />
        </label>
      </div>
      <label>
        Config (JSON) : url, mapping des champs, valeurs par défaut…
        <textarea rows={mode === "pull" ? 14 : 5} value={config} onChange={(e) => setConfig(e.target.value)} spellCheck={false} />
      </label>
      {erreur && <p className="alerte erreur">{erreur}</p>}
      <div className="actions">
        <button className="principal" disabled={enCours}>
          {enCours ? "Création…" : "Créer"}
        </button>
        <button type="button" onClick={onAnnuler}>
          Annuler
        </button>
      </div>
    </form>
  );
}

function EditeurConfig({ source, jeton, onEnregistre, onAnnuler }) {
  const [config, setConfig] = useState(JSON.stringify(source.config, null, 2));
  const [erreur, setErreur] = useState("");

  async function enregistrer() {
    try {
      const resultat = await appeler(`/admin/sources/${source.id}`, { methode: "PATCH", jeton, corps: { config: lireJson(config) } });
      onEnregistre(resultat);
    } catch (err) {
      setErreur(err.message);
    }
  }

  return (
    <tr>
      <td colSpan={7}>
        <textarea rows={12} value={config} onChange={(e) => setConfig(e.target.value)} spellCheck={false} />
        {erreur && <p className="alerte erreur">{erreur}</p>}
        <div className="actions">
          <button className="principal" onClick={enregistrer}>
            Enregistrer la config
          </button>
          <button onClick={onAnnuler}>Annuler</button>
        </div>
      </td>
    </tr>
  );
}

export default function Sources({ jeton, onSessionExpiree }) {
  const [sources, setSources] = useState([]);
  const [formulaire, setFormulaire] = useState(false);
  const [cle, setCle] = useState(null);
  const [edition, setEdition] = useState(null);
  const [erreur, setErreur] = useState("");
  const [info, setInfo] = useState("");

  const signaler = useCallback(
    (err) => {
      if (err.statut === 401) onSessionExpiree();
      setInfo("");
      setErreur(err.message);
    },
    [onSessionExpiree]
  );

  const charger = useCallback(async () => {
    try {
      setSources(await appeler("/admin/sources", { jeton }));
    } catch (err) {
      signaler(err);
    }
  }, [jeton, signaler]);

  useEffect(() => {
    charger();
  }, [charger]);

  async function action(promesse, messageSucces) {
    setErreur("");
    try {
      const resultat = await promesse;
      if (messageSucces) setInfo(messageSucces(resultat));
      await charger();
      return resultat;
    } catch (err) {
      signaler(err);
      return null;
    }
  }

  function basculer(source) {
    action(
      appeler(`/admin/sources/${source.id}`, { methode: "PATCH", jeton, corps: { actif: !source.actif } }),
      () => `« ${source.nom} » ${source.actif ? "désactivée" : "réactivée"}.`
    );
  }

  async function renouveler(source) {
    if (!window.confirm(`Générer une nouvelle clé pour « ${source.nom} » ? L'ancienne cessera immédiatement de fonctionner.`)) return;
    const resultat = await action(appeler(`/admin/sources/${source.id}/cle`, { methode: "POST", jeton }));
    if (resultat) setCle({ nom: resultat.nom, cle: resultat.cle_api });
  }

  function synchroniser(source) {
    action(
      appeler(`/admin/sources/${source.id}/synchroniser`, { methode: "POST", jeton }),
      (r) => `Synchro « ${source.nom} » : ${r.crees} nouveau(x), ${r.doublons} doublon(s), ${r.erreurs.length} erreur(s).`
    );
  }

  return (
    <div className="page">
      <div className="titre-page">
        <h2>Solutions connectées</h2>
        {!formulaire && (
          <button className="principal" onClick={() => setFormulaire(true)}>
            + Connecter une solution
          </button>
        )}
      </div>
      {erreur && <p className="alerte erreur">{erreur}</p>}
      {info && <p className="alerte succes">{info}</p>}
      {cle && <CleAffichee {...cle} onFermer={() => setCle(null)} />}
      {formulaire && (
        <FormulaireSource
          jeton={jeton}
          onAnnuler={() => setFormulaire(false)}
          onCree={(source) => {
            setFormulaire(false);
            setInfo(`« ${source.nom} » est connectée.`);
            if (source.cle_api) setCle({ nom: source.nom, cle: source.cle_api, webhook: source.webhook });
            charger();
          }}
        />
      )}

      <section className="carte tableau-conteneur">
        <table>
          <thead>
            <tr>
              <th>Nom</th>
              <th>Type</th>
              <th>Mode</th>
              <th>Clé</th>
              <th>Dernière synchro</th>
              <th>État</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {sources.length === 0 && (
              <tr>
                <td colSpan={7} className="discret">
                  Aucune solution connectée pour l'instant.
                </td>
              </tr>
            )}
            {sources.map((s) => (
              <SourceLigne
                key={s.id}
                source={s}
                enEdition={edition === s.id}
                onEditer={() => setEdition(edition === s.id ? null : s.id)}
                onBasculer={() => basculer(s)}
                onRenouveler={() => renouveler(s)}
                onSynchroniser={() => synchroniser(s)}
              >
                {edition === s.id && (
                  <EditeurConfig
                    source={s}
                    jeton={jeton}
                    onAnnuler={() => setEdition(null)}
                    onEnregistre={() => {
                      setEdition(null);
                      setInfo(`Config de « ${s.nom} » enregistrée.`);
                      charger();
                    }}
                  />
                )}
              </SourceLigne>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function SourceLigne({ source: s, onEditer, onBasculer, onRenouveler, onSynchroniser, children }) {
  return (
    <>
      <tr className={s.actif ? "" : "inactive"}>
        <td>
          <strong>{s.nom}</strong>
          <div className="discret">#{s.id} · {s.pays}</div>
        </td>
        <td>{libelle(TYPES_SOURCE, s.type)}</td>
        <td>
          <span className="badge">{s.mode}</span>
        </td>
        <td>{s.prefixe_cle ? <code>{s.prefixe_cle}…</code> : <span className="discret">—</span>}</td>
        <td>{s.mode === "pull" ? formaterDate(s.derniere_synchro) : <span className="discret">—</span>}</td>
        <td>
          <span className={`badge ${s.actif ? "vert" : "gris"}`}>{s.actif ? "Active" : "Désactivée"}</span>
        </td>
        <td className="actions-ligne">
          {s.mode === "pull" && (
            <button onClick={onSynchroniser} disabled={!s.actif}>
              Synchroniser
            </button>
          )}
          {(s.mode === "push" || s.mode === "fichier") && <button onClick={onRenouveler}>Nouvelle clé</button>}
          <button onClick={onEditer}>Config</button>
          <button onClick={onBasculer}>{s.actif ? "Désactiver" : "Réactiver"}</button>
        </td>
      </tr>
      {children}
    </>
  );
}
