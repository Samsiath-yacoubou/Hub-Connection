import { useCallback, useEffect, useState } from "react";
import { appeler } from "../api.js";
import { formaterDate, nombre } from "../libelles.js";

const NIVEAUX = { agrege: "Agrégé", detaille: "Détaillé" };

function CleAffichee({ nom, cle, onFermer }) {
  const [copie, setCopie] = useState(false);
  return (
    <div className="carte cle-affichee">
      <h3>Clé d'accès de « {nom} »</h3>
      <p>
        Transmettez-la à la personne référente par un canal sûr. Elle s'en sert pour se connecter à la plateforme et pour l'accès
        automatique (API). <strong>Elle ne sera plus affichée.</strong>
      </p>
      <code className="cle">{cle}</code>
      <div className="actions">
        <button className="principal" onClick={() => navigator.clipboard.writeText(cle).then(() => setCopie(true), () => setCopie(false))}>
          {copie ? "Copiée ✓" : "Copier la clé"}
        </button>
        <button onClick={onFermer}>J'ai transmis la clé</button>
      </div>
    </div>
  );
}

export default function Institutions({ jeton, onSessionExpiree }) {
  const [liste, setListe] = useState([]);
  const [journal, setJournal] = useState([]);
  const [form, setForm] = useState({ nom: "", contact: "", niveau: "agrege" });
  const [cle, setCle] = useState(null);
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
      const [l, j] = await Promise.all([
        appeler("/admin/institutions", { jeton }),
        appeler("/admin/institutions/journal?limite=100", { jeton }),
      ]);
      setListe(l);
      setJournal(j);
    } catch (err) {
      signaler(err);
    }
  }, [jeton, signaler]);

  useEffect(() => {
    charger();
  }, [charger]);

  async function creer(e) {
    e.preventDefault();
    setErreur("");
    try {
      const r = await appeler("/admin/institutions", {
        methode: "POST",
        jeton,
        corps: { nom: form.nom.trim(), contact: form.contact.trim() || null, niveau: form.niveau },
      });
      setCle({ nom: r.nom, cle: r.cle });
      setForm({ nom: "", contact: "", niveau: "agrege" });
      charger();
    } catch (err) {
      signaler(err);
    }
  }

  async function modifier(i, corps, message) {
    try {
      await appeler(`/admin/institutions/${i.id}`, { methode: "PATCH", jeton, corps });
      setInfo(message);
      charger();
    } catch (err) {
      signaler(err);
    }
  }

  async function nouvelleCle(i) {
    if (!window.confirm(`Générer une nouvelle clé pour ${i.nom} ? L'ancienne cessera immédiatement de fonctionner.`)) return;
    try {
      const r = await appeler(`/admin/institutions/${i.id}/cle`, { methode: "POST", jeton });
      setCle({ nom: r.nom, cle: r.cle });
      charger();
    } catch (err) {
      signaler(err);
    }
  }

  return (
    <div className="page">
      <div className="titre-page">
        <div>
          <h2>Institutions</h2>
          <p className="discret">
            Les institutions (ministères, Partenariat de Ouagadougou, bailleurs, chercheurs) consultent le tableau de bord et téléchargent
            les jeux de données. Accès <strong>agrégé</strong> : statistiques seulement. Accès <strong>détaillé</strong> : en plus, les
            messages anonymisés un par un.
          </p>
        </div>
        <button onClick={charger}>Actualiser</button>
      </div>
      {erreur && <p className="alerte erreur">{erreur}</p>}
      {info && <p className="alerte succes">{info}</p>}
      {cle && <CleAffichee {...cle} onFermer={() => setCle(null)} />}

      <form className="carte formulaire" onSubmit={creer}>
        <h3>Donner un accès</h3>
        <div className="champs">
          <label>
            Institution
            <input value={form.nom} onChange={(e) => setForm({ ...form, nom: e.target.value })} placeholder="Ex. Ministère de la Santé – DSME" required minLength={2} />
          </label>
          <label>
            Personne référente (facultatif)
            <input value={form.contact} onChange={(e) => setForm({ ...form, contact: e.target.value })} placeholder="Nom ou e-mail" />
          </label>
          <label>
            Niveau d'accès
            <select value={form.niveau} onChange={(e) => setForm({ ...form, niveau: e.target.value })}>
              <option value="agrege">Agrégé (statistiques)</option>
              <option value="detaille">Détaillé (avec messages anonymisés)</option>
            </select>
          </label>
        </div>
        <div className="actions">
          <button className="principal">Créer la clé d'accès</button>
        </div>
      </form>

      <section className="carte tableau-conteneur">
        <table>
          <thead>
            <tr>
              <th>Institution</th>
              <th>Niveau</th>
              <th>Clé</th>
              <th>Dernier accès</th>
              <th className="nombre">Téléchargements</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {liste.length === 0 && (
              <tr>
                <td colSpan={6} className="discret">
                  Aucune institution pour l'instant.
                </td>
              </tr>
            )}
            {liste.map((i) => (
              <tr key={i.id} className={i.actif ? "" : "inactive"}>
                <td>
                  <strong>{i.nom}</strong>
                  <div className="discret">{i.contact || "—"}</div>
                </td>
                <td>
                  <span className={`badge ${i.niveau === "detaille" ? "statut-en_attente" : "vert"}`}>{NIVEAUX[i.niveau]}</span>
                  {!i.actif && <span className="badge gris">désactivée</span>}
                </td>
                <td>
                  <code>{i.prefixe_cle}…</code>
                </td>
                <td>{formaterDate(i.dernier_acces)}</td>
                <td className="nombre">{nombre(i.telechargements)}</td>
                <td className="actions-ligne">
                  <button
                    onClick={() =>
                      modifier(i, { niveau: i.niveau === "agrege" ? "detaille" : "agrege" }, `${i.nom} : accès ${i.niveau === "agrege" ? "détaillé" : "agrégé"}.`)
                    }
                  >
                    Passer en {i.niveau === "agrege" ? "détaillé" : "agrégé"}
                  </button>
                  <button onClick={() => nouvelleCle(i)}>Nouvelle clé</button>
                  <button onClick={() => modifier(i, { actif: !i.actif }, `${i.nom} ${i.actif ? "désactivée" : "réactivée"}.`)}>
                    {i.actif ? "Désactiver" : "Réactiver"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="carte tableau-conteneur">
        <h3 className="entete-tableau">Journal des téléchargements</h3>
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Qui</th>
              <th>Jeu de données</th>
              <th>Format</th>
              <th className="nombre">Lignes</th>
              <th>Filtres</th>
            </tr>
          </thead>
          <tbody>
            {journal.length === 0 && (
              <tr>
                <td colSpan={6} className="discret">
                  Aucun téléchargement.
                </td>
              </tr>
            )}
            {journal.map((t, n) => (
              <tr key={n}>
                <td>{formaterDate(t.quand)}</td>
                <td>{t.qui}</td>
                <td>
                  <code>{t.jeu}</code>
                </td>
                <td>{t.format}</td>
                <td className="nombre">{nombre(t.lignes)}</td>
                <td className="discret petit">
                  {Object.entries(t.filtres)
                    .map(([k, v]) => `${k} : ${String(v).slice(0, 10)}`)
                    .join(" · ") || "aucun"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
