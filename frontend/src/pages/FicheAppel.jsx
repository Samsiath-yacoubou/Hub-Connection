import { useState } from "react";
import { appeler } from "../api.js";
import { CATEGORIES, LANGUES, METHODES_LIBELLES } from "../libelles.js";

const DEPARTEMENTS = ["Alibori", "Atacora", "Atlantique", "Borgou", "Collines", "Couffo", "Donga", "Littoral", "Mono", "Ouémé", "Plateau", "Zou"];
const ISSUES = { information: "Information donnée", orientation: "Orientation vers un centre", reference: "Référence médicale", rappel: "Rappel prévu", autre: "Autre" };
const TRANCHES = ["15-19", "20-24", "25-34", "35-49", "50+"];

function maintenantLocal() {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

const VIDE = { quand: "", duree_min: "", langue: "fr", zone: "", tranche_age: "", methode: "", motif_declare: "", issue_appel: "", resume: "", id_conseillere: "" };

export default function FicheAppel() {
  const [cle, setCle] = useState("");
  const [fiche, setFiche] = useState({ ...VIDE, quand: maintenantLocal() });
  const [audio, setAudio] = useState(null);
  const [consentement, setConsentement] = useState(false);
  const [resultat, setResultat] = useState(null);
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(false);

  const champ = (nom) => ({ value: fiche[nom], onChange: (e) => setFiche((f) => ({ ...f, [nom]: e.target.value })) });

  async function enregistrer(e) {
    e.preventDefault();
    setErreur("");
    setResultat(null);
    if (!audio && !fiche.resume.trim()) {
      setErreur("Ajoutez l'enregistrement de l'appel ou un résumé de la préoccupation.");
      return;
    }
    const message = {
      id_externe: `fiche-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
      survenu_le: new Date(fiche.quand).toISOString(),
      langue: fiche.langue || null,
      zone: fiche.zone || null,
      tranche_age: fiche.tranche_age || null,
      methode: fiche.methode || null,
      motif_declare: fiche.motif_declare || null,
      issue_appel: fiche.issue_appel || null,
      duree_s: fiche.duree_min ? Math.round(Number(fiche.duree_min) * 60) : null,
      id_conseillere: fiche.id_conseillere.trim() || null,
      consentement,
      ...(audio ? {} : { canal: "texte", contenu: fiche.resume.trim() }),
      extra: audio && fiche.resume.trim() ? { resume_conseillere: fiche.resume.trim() } : {},
    };
    setEnCours(true);
    try {
      let r;
      if (audio) {
        const formulaire = new FormData();
        formulaire.append("fichier", audio);
        formulaire.append("message", JSON.stringify(message));
        r = await appeler("/v1/audio", { methode: "POST", cle: cle.trim(), formulaire });
      } else {
        r = await appeler("/v1/messages", { methode: "POST", cle: cle.trim(), corps: { messages: [message] } });
      }
      if (r.crees === 1) {
        setResultat("Fiche enregistrée.");
        setFiche((f) => ({ ...VIDE, quand: maintenantLocal(), id_conseillere: f.id_conseillere, langue: f.langue }));
        setAudio(null);
        setConsentement(false);
        e.target.reset();
      } else if (r.refuses_consentement) {
        setErreur("Fiche non enregistrée : l'appelante n'a pas donné son accord.");
      } else {
        setErreur(r.erreurs?.[0]?.detail || "Fiche non enregistrée.");
      }
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="page">
      <div className="titre-page">
        <h2>Fiche d'appel</h2>
      </div>
      <p className="discret">
        Pour les conseillères de la ligne verte : une fiche par appel. La préoccupation que vous notez sert aussi à vérifier le
        classement automatique.
      </p>

      <form className="carte formulaire" onSubmit={enregistrer}>
        <div className="champs">
          <label>
            Clé API de la ligne verte
            <input type="password" value={cle} onChange={(e) => setCle(e.target.value)} placeholder="hub_…" required />
          </label>
          <label>
            Mon identifiant de conseillère
            <input {...champ("id_conseillere")} placeholder="Ex. C07 (pseudonymisé)" />
          </label>
        </div>
        <div className="champs">
          <label>
            Date et heure de l'appel
            <input type="datetime-local" {...champ("quand")} required />
          </label>
          <label>
            Durée (minutes)
            <input type="number" min="0" step="0.5" {...champ("duree_min")} />
          </label>
          <label>
            Langue de l'appel
            <select {...champ("langue")}>
              {Object.entries(LANGUES).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            Département
            <select {...champ("zone")}>
              <option value="">Non précisé</option>
              {DEPARTEMENTS.map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
          </label>
          <label>
            Tranche d'âge
            <select {...champ("tranche_age")}>
              <option value="">Non précisée</option>
              {TRANCHES.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <label>
            Méthode concernée
            <select {...champ("methode")}>
              <option value="">Aucune / non précisée</option>
              {Object.entries(METHODES_LIBELLES).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            Préoccupation principale
            <select {...champ("motif_declare")}>
              <option value="">Non précisée</option>
              {Object.entries(CATEGORIES).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            Issue de l'appel
            <select {...champ("issue_appel")}>
              <option value="">Non précisée</option>
              {Object.entries(ISSUES).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label>
          Résumé de la préoccupation, en français (obligatoire sans enregistrement)
          <textarea rows={3} {...champ("resume")} className="texte-libre" placeholder="Ex. Saignements depuis 3 semaines avec l'implant, inquiète." />
        </label>
        <label>
          Enregistrement de l'appel (facultatif)
          <input type="file" accept="audio/*,.mp3,.wav,.ogg,.opus,.m4a,.amr,.webm" onChange={(e) => setAudio(e.target.files[0] || null)} />
        </label>
        <label className="case">
          <input type="checkbox" checked={consentement} onChange={(e) => setConsentement(e.target.checked)} />
          L'appelante a accepté que son appel soit utilisé, de façon anonyme, pour améliorer les services.
        </label>
        {erreur && <p className="alerte erreur">{erreur}</p>}
        {resultat && <p className="alerte succes">{resultat}</p>}
        <div className="actions">
          <button className="principal" disabled={enCours || !cle.trim()}>
            {enCours ? "Enregistrement…" : "Enregistrer la fiche"}
          </button>
        </div>
      </form>
    </div>
  );
}
