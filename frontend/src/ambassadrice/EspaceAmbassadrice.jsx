import { useCallback, useEffect, useState } from "react";
import { appeler } from "../api.js";
import { formaterDate, nombre } from "../libelles.js";
import { creerFiltre, lireArchive } from "./lecteurExport.js";

const TYPES = {
  publication: "Publication",
  commentaire: "Commentaire",
  recherche: "Recherche",
  enregistrement: "Élément enregistré",
  publication_groupe: "Publication dans un groupe",
  autre: "Autre",
};

function TexteConsentement() {
  return (
    <div className="consentement">
      <h3>Ce que vous acceptez</h3>
      <ul>
        <li>
          <strong>Le but :</strong> comprendre les questions et les inquiétudes des femmes sur la contraception, pour que les
          institutions y répondent mieux. Les résultats sont toujours publiés sous forme de statistiques globales.
        </li>
        <li>
          <strong>Ce qui est lu :</strong> uniquement ce qui parle de contraception, de planification familiale ou du cycle
          (publications, commentaires, recherches). Tout le reste est ignoré et n'est jamais stocké.
        </li>
        <li>
          <strong>Ce qui n'est jamais lu :</strong> vos messages privés (Messenger), vos photos, vos contacts, votre mot de passe.
        </li>
        <li>
          <strong>Si vous connectez une page Facebook :</strong> le hub lit les commentaires publics liés à la contraception sous
          vos publications. Les noms des personnes qui commentent ne sont pas conservés.
        </li>
        <li>
          <strong>Vos droits :</strong> vous pouvez tout retirer à tout moment depuis cette page. Toutes vos données sont alors
          supprimées définitivement.
        </li>
      </ul>
    </div>
  );
}

function Don({ jeton, onEnvoye }) {
  const [filtre, setFiltre] = useState(null);
  const [lecture, setLecture] = useState(null);
  const [progression, setProgression] = useState("");
  const [selection, setSelection] = useState(new Set());
  const [rapport, setRapport] = useState(null);
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(false);

  useEffect(() => {
    appeler("/ambassadrices/filtre").then((f) => setFiltre(() => creerFiltre(f))).catch((e) => setErreur(e.message));
  }, []);

  async function lire(fichier) {
    setErreur("");
    setRapport(null);
    setLecture(null);
    setEnCours(true);
    try {
      const resultat = await lireArchive(fichier, filtre, (i, n) => setProgression(`Analyse sur votre appareil : ${i} / ${n} fichiers`));
      setLecture(resultat);
      setSelection(new Set(resultat.retenus.map((_, i) => i)));
    } catch {
      setErreur("Impossible de lire ce fichier. Vérifiez qu'il s'agit bien de l'archive .zip téléchargée depuis Facebook, au format JSON.");
    } finally {
      setEnCours(false);
      setProgression("");
    }
  }

  function basculer(i) {
    setSelection((s) => {
      const n = new Set(s);
      n.has(i) ? n.delete(i) : n.add(i);
      return n;
    });
  }

  async function envoyer() {
    setEnCours(true);
    setErreur("");
    try {
      const elements = lecture.retenus.filter((_, i) => selection.has(i)).map(({ texte, date, type }) => ({ texte, date, type }));
      let total = { crees: 0, doublons: 0 };
      for (let i = 0; i < elements.length; i += 1000) {
        const r = await appeler(`/ambassadrices/${jeton}/don`, { methode: "POST", corps: { elements: elements.slice(i, i + 1000) } });
        total = { crees: total.crees + r.crees, doublons: total.doublons + r.doublons };
      }
      setRapport(total);
      setLecture(null);
      onEnvoye();
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <section className="carte">
      <h3>Partager une partie de mon historique Facebook</h3>
      <ol className="etapes">
        <li>
          Sur Facebook : <strong>Paramètres → Espace comptes → Vos informations et autorisations → Télécharger vos informations</strong>.
        </li>
        <li>
          Choisissez <strong>format JSON</strong>, puis cochez au minimum « Publications », « Commentaires » et « Historique des
          recherches ». Facebook vous envoie un fichier .zip.
        </li>
        <li>
          Déposez ce fichier ici. <strong>Il est analysé sur votre appareil</strong> : rien n'est envoyé avant que vous ayez relu et
          validé la sélection.
        </li>
      </ol>
      <input type="file" accept=".zip" disabled={!filtre || enCours} onChange={(e) => e.target.files[0] && lire(e.target.files[0])} />
      {progression && <p className="discret">{progression}</p>}
      {erreur && <p className="alerte erreur">{erreur}</p>}
      {rapport && (
        <p className="alerte succes">
          Merci ! {nombre(rapport.crees)} élément(s) partagé(s)
          {rapport.doublons ? `, ${nombre(rapport.doublons)} déjà reçu(s) auparavant` : ""}.
        </p>
      )}

      {lecture && (
        <div className="apercu-don">
          <p>
            {nombre(lecture.analyses)} textes analysés dans {nombre(lecture.fichiers)} fichiers
            {lecture.fichiersExclus ? ` (${nombre(lecture.fichiersExclus)} fichiers de messages privés ignorés sans être ouverts)` : ""}.{" "}
            <strong>{nombre(lecture.retenus.length)} parlent de contraception.</strong> Décochez ce que vous ne souhaitez pas partager.
          </p>
          {lecture.retenus.length > 0 && (
            <>
              <ul className="liste-don">
                {lecture.retenus.map((e, i) => (
                  <li key={i}>
                    <label>
                      <input type="checkbox" checked={selection.has(i)} onChange={() => basculer(i)} />
                      <span>
                        <span className="discret">
                          {TYPES[e.type]} · {formaterDate(e.date)}
                        </span>
                        <br />
                        {e.texte}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
              <div className="actions">
                <button className="principal" onClick={envoyer} disabled={!selection.size || enCours}>
                  {enCours ? "Envoi…" : `Partager ${nombre(selection.size)} élément(s)`}
                </button>
                <button onClick={() => setLecture(null)}>Annuler</button>
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}

export default function EspaceAmbassadrice({ jeton, retourFacebook }) {
  const [espace, setEspace] = useState(null);
  const [erreur, setErreur] = useState("");
  const [accord, setAccord] = useState(false);
  const [retiree, setRetiree] = useState(null);

  const charger = useCallback(async () => {
    try {
      setEspace(await appeler(`/ambassadrices/${jeton}`));
    } catch (err) {
      setErreur(err.message);
    }
  }, [jeton]);

  useEffect(() => {
    charger();
  }, [charger]);

  async function consentir() {
    try {
      setEspace({ ...espace, ...(await appeler(`/ambassadrices/${jeton}/consentement`, { methode: "POST", corps: { accepte: true, version: espace.version_consentement } })) });
    } catch (err) {
      setErreur(err.message);
    }
  }

  async function connecterFacebook() {
    try {
      const { url } = await appeler(`/ambassadrices/${jeton}/facebook`);
      window.location.href = url;
    } catch (err) {
      setErreur(err.message);
    }
  }

  async function retirer() {
    if (!window.confirm("Retirer votre participation ? Toutes vos données seront supprimées définitivement et ce lien ne fonctionnera plus.")) return;
    try {
      setRetiree(await appeler(`/ambassadrices/${jeton}`, { methode: "DELETE" }));
    } catch (err) {
      setErreur(err.message);
    }
  }

  if (retiree) {
    return (
      <div className="espace-public">
        <section className="carte">
          <h2>Participation retirée</h2>
          <p>{nombre(retiree.messages_supprimes)} élément(s) supprimé(s) définitivement. Merci pour votre contribution.</p>
        </section>
      </div>
    );
  }
  if (erreur && !espace) {
    return (
      <div className="espace-public">
        <p className="alerte erreur">{erreur}</p>
      </div>
    );
  }
  if (!espace) return <div className="espace-public discret">Chargement…</div>;

  return (
    <div className="espace-public page">
      <header>
        <p className="marque">Programme Ambassadrices</p>
        <h2>Bonjour {espace.nom_usage}</h2>
        <p className="discret">
          Votre participation aide à comprendre plus vite les inquiétudes des femmes sur la contraception, dans leur langue et leur
          région.
        </p>
      </header>
      {erreur && <p className="alerte erreur">{erreur}</p>}
      {retourFacebook === "ok" && <p className="alerte succes">Facebook est connecté. Merci !</p>}
      {retourFacebook === "annule" && <p className="alerte erreur">Connexion Facebook annulée : rien n'a été partagé.</p>}

      {espace.statut === "invitee" ? (
        <section className="carte">
          <TexteConsentement />
          <label className="case">
            <input type="checkbox" checked={accord} onChange={(e) => setAccord(e.target.checked)} />
            J'ai lu ces informations et j'accepte de participer (version {espace.version_consentement}).
          </label>
          <button className="principal" disabled={!accord} onClick={consentir}>
            Je donne mon accord
          </button>
        </section>
      ) : (
        <>
          <p className="alerte succes">
            Consentement donné le {formaterDate(espace.consentement_le)} · {nombre(espace.messages_total)} élément(s) partagé(s) à ce
            jour.
          </p>

          <section className="carte">
            <h3>Connecter ma page Facebook</h3>
            <p className="discret">
              Vous vous connectez sur le site de Facebook : <strong>le hub ne voit jamais votre mot de passe</strong>. Vous choisissez
              les pages à partager et pouvez retirer l'accès à tout moment, ici ou dans vos paramètres Facebook.
            </p>
            {espace.pages.length > 0 && (
              <ul>
                {espace.pages.map((p) => (
                  <li key={p.id}>
                    {p.nom} {p.derniere_synchro ? `· lue le ${formaterDate(p.derniere_synchro)}` : "· première lecture en attente"}
                  </li>
                ))}
              </ul>
            )}
            {espace.facebook_disponible ? (
              <button className="principal" onClick={connecterFacebook}>
                {espace.pages.length ? "Connecter d'autres pages" : "Connecter avec Facebook"}
              </button>
            ) : (
              <p className="alerte erreur">La connexion Facebook n'est pas encore activée par l'équipe du projet.</p>
            )}
          </section>

          <Don jeton={jeton} onEnvoye={charger} />

          <section className="carte zone-danger">
            <h3>Retirer ma participation</h3>
            <p className="discret">Supprime définitivement tout ce que vous avez partagé et déconnecte vos pages.</p>
            <button className="danger" onClick={retirer}>
              Tout retirer et supprimer
            </button>
          </section>
        </>
      )}
    </div>
  );
}
