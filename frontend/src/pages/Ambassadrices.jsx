import { useCallback, useEffect, useState } from "react";
import { appeler } from "../api.js";
import { formaterDate, nombre } from "../libelles.js";

const STATUTS_AMB = { invitee: "Invitée", active: "Active", retiree: "Retirée" };

function LienAffiche({ nom, lien, onFermer }) {
  const [copie, setCopie] = useState(false);
  return (
    <div className="carte cle-affichee">
      <h3>Lien personnel de {nom}</h3>
      <p>
        Envoyez-le-lui par un canal sûr (WhatsApp, e-mail). <strong>Il ne sera plus affiché</strong> : en cas de perte, générez-en un
        nouveau.
      </p>
      <code className="cle">{lien}</code>
      <div className="actions">
        <button
          className="principal"
          onClick={() =>
            navigator.clipboard.writeText(lien).then(
              () => setCopie(true),
              () => setCopie(false)
            )
          }
        >
          {copie ? "Copié ✓" : "Copier le lien"}
        </button>
        <button onClick={onFermer}>J'ai envoyé le lien</button>
      </div>
    </div>
  );
}

export default function Ambassadrices({ jeton, onSessionExpiree }) {
  const [liste, setListe] = useState([]);
  const [nomUsage, setNomUsage] = useState("");
  const [organisation, setOrganisation] = useState("");
  const [lien, setLien] = useState(null);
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
      setListe(await appeler("/admin/ambassadrices", { jeton }));
    } catch (err) {
      signaler(err);
    }
  }, [jeton, signaler]);

  useEffect(() => {
    charger();
  }, [charger]);

  async function inviter(e) {
    e.preventDefault();
    setErreur("");
    try {
      const r = await appeler("/admin/ambassadrices", {
        methode: "POST",
        jeton,
        corps: { nom_usage: nomUsage.trim(), organisation: organisation.trim() || null },
      });
      setLien({ nom: r.nom_usage, lien: r.lien });
      setNomUsage("");
      setOrganisation("");
      charger();
    } catch (err) {
      signaler(err);
    }
  }

  async function nouveauLien(a) {
    if (!window.confirm(`Générer un nouveau lien pour ${a.nom_usage} ? L'ancien cessera de fonctionner.`)) return;
    try {
      const r = await appeler(`/admin/ambassadrices/${a.id}/lien`, { methode: "POST", jeton });
      setLien({ nom: a.nom_usage, lien: r.lien });
    } catch (err) {
      signaler(err);
    }
  }

  async function retirer(a) {
    if (!window.confirm(`Retirer ${a.nom_usage} et supprimer définitivement toutes ses données ?`)) return;
    try {
      const r = await appeler(`/admin/ambassadrices/${a.id}`, { methode: "DELETE", jeton });
      setInfo(`${a.nom_usage} retirée : ${nombre(r.messages_supprimes)} élément(s) supprimé(s).`);
      charger();
    } catch (err) {
      signaler(err);
    }
  }

  return (
    <div className="page">
      <div className="titre-page">
        <h2>Programme Ambassadrices</h2>
        <button onClick={charger}>Actualiser</button>
      </div>
      <p className="discret">
        Des personnes de confiance (militantes, relais communautaires) acceptent de partager ce qui, dans leur activité en ligne,
        concerne la contraception. Chacune reçoit un lien personnel, donne son consentement, puis connecte ses pages Facebook ou
        partage une partie de son historique, filtré sur son propre appareil. Elle peut tout retirer à tout moment.
      </p>
      {erreur && <p className="alerte erreur">{erreur}</p>}
      {info && <p className="alerte succes">{info}</p>}
      {lien && <LienAffiche {...lien} onFermer={() => setLien(null)} />}

      <form className="carte formulaire" onSubmit={inviter}>
        <h3>Inviter une ambassadrice</h3>
        <div className="champs">
          <label>
            Nom d'usage
            <input value={nomUsage} onChange={(e) => setNomUsage(e.target.value)} placeholder="Ex. Awa (Cotonou)" required minLength={2} />
          </label>
          <label>
            Organisation (facultatif)
            <input value={organisation} onChange={(e) => setOrganisation(e.target.value)} placeholder="Ex. Réseau des jeunes féministes" />
          </label>
        </div>
        <div className="actions">
          <button className="principal">Créer le lien d'invitation</button>
        </div>
      </form>

      <section className="carte tableau-conteneur">
        <table>
          <thead>
            <tr>
              <th>Ambassadrice</th>
              <th>Statut</th>
              <th>Consentement</th>
              <th>Pages connectées</th>
              <th className="nombre">Éléments donnés</th>
              <th className="nombre">Total</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {liste.length === 0 && (
              <tr>
                <td colSpan={7} className="discret">
                  Aucune ambassadrice pour l'instant.
                </td>
              </tr>
            )}
            {liste.map((a) => (
              <tr key={a.id} className={a.statut === "retiree" ? "inactive" : ""}>
                <td>
                  <strong>{a.nom_usage}</strong>
                  <div className="discret">{a.organisation || "—"}</div>
                </td>
                <td>
                  <span className={`badge ${a.statut === "active" ? "vert" : a.statut === "retiree" ? "gris" : "statut-en_attente"}`}>
                    {STATUTS_AMB[a.statut]}
                  </span>
                </td>
                <td>{a.statut === "retiree" ? `retirée le ${formaterDate(a.retiree_le)}` : formaterDate(a.consentement_le)}</td>
                <td>{a.pages.length ? a.pages.map((p) => p.nom).join(", ") : <span className="discret">—</span>}</td>
                <td className="nombre">{nombre(a.elements_donnes)}</td>
                <td className="nombre">{nombre(a.messages_total)}</td>
                <td className="actions-ligne">
                  {a.statut !== "retiree" && (
                    <>
                      <button onClick={() => nouveauLien(a)}>Nouveau lien</button>
                      <button onClick={() => retirer(a)}>Retirer</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
