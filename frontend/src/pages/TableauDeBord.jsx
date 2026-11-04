import { useCallback, useEffect, useState } from "react";
import { appeler, construireRequete } from "../api.js";
import { CANAUX, CATEGORIES, LANGUES, METHODES_LIBELLES, TYPES_SOURCE, formaterDate, libelle, nombre } from "../libelles.js";
import { Barres, CarteChaleur, Evolution } from "../tableau/Graphiques.jsx";
import { couleurCategorie, useTheme } from "../tableau/couleurs.js";

const PERIODES = [
  { id: "7", titre: "7 jours", jours: 7 },
  { id: "30", titre: "30 jours", jours: 30 },
  { id: "90", titre: "90 jours", jours: 90 },
  { id: "365", titre: "12 mois", jours: 365 },
  { id: "1825", titre: "5 ans", jours: 1825 },
];

const NIVEAUX = {
  critique: { titre: "Critique", icone: "▲▲" },
  eleve: { titre: "Élevé", icone: "▲" },
  surveiller: { titre: "À surveiller", icone: "●" },
};

const DIMENSIONS = {
  zone: { titre: "Zone", libelles: {} },
  methode: { titre: "Méthode", libelles: METHODES_LIBELLES },
  langue: { titre: "Langue", libelles: LANGUES },
};

function Tuile({ titre, valeur, detail, accent }) {
  return (
    <div className={`carte tuile ${accent ? `tuile-${accent}` : ""}`}>
      <span className="tuile-titre">{titre}</span>
      <span className="tuile-valeur">{valeur}</span>
      {detail && <span className="discret">{detail}</span>}
    </div>
  );
}

function Variation({ pct }) {
  if (pct === null || pct === undefined) return <span className="discret">pas de période de comparaison</span>;
  const sens = pct > 0 ? "hausse" : pct < 0 ? "baisse" : "stable";
  return (
    <span className={`variation ${sens}`}>
      {pct > 0 ? "▲" : pct < 0 ? "▼" : "="} {pct > 0 ? "+" : ""}
      {pct.toLocaleString("fr-FR")} % <span className="discret">vs période précédente</span>
    </span>
  );
}

function Signal({ signal, theme }) {
  const niveau = NIVEAUX[signal.niveau];
  const dim = DIMENSIONS[signal.dimension];
  return (
    <li className={`signal niveau-${signal.niveau}`}>
      <span className="signal-niveau">
        <span aria-hidden="true">{niveau.icone}</span> {niveau.titre}
      </span>
      <div className="signal-corps">
        <div className="signal-titre">
          <span className="cle-carre" style={{ background: couleurCategorie(theme, signal.categorie) }} />
          {CATEGORIES[signal.categorie]} · {dim.titre.toLowerCase()} <strong>{dim.libelles[signal.valeur] || signal.valeur}</strong>
        </div>
        <div className="discret">
          <strong className="texte-normal">{signal.recent} cas</strong> en 14 jours, contre {signal.attendu.toLocaleString("fr-FR")} attendus
          {signal.hausse_pct !== null && ` (+${signal.hausse_pct} %)`}.
          {signal.nb_sources > 1 && (
            <>
              {" "}
              Vu par <strong className="texte-normal">{signal.nb_sources} sources</strong> : aucune n'en voit plus de {signal.max_par_source}.
            </>
          )}
        </div>
      </div>
    </li>
  );
}

export default function TableauDeBord({ jeton, profil, onSessionExpiree }) {
  const admin = profil?.role === "admin";
  const theme = useTheme();
  const [periode, setPeriode] = useState("90");
  const [filtres, setFiltres] = useState({ source_id: "", zone: "", langue: "", pas: "" });
  const [croisement, setCroisement] = useState("zone");
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState("");
  const [info, setInfo] = useState("");
  const [chargement, setChargement] = useState(false);

  const charger = useCallback(async () => {
    setChargement(true);
    const jours = PERIODES.find((p) => p.id === periode).jours;
    const depuis = new Date(Date.now() - jours * 86400000).toISOString();
    try {
      setDonnees(await appeler(`/donnees/tableau-de-bord${construireRequete({ ...filtres, depuis })}`, { jeton }));
      setErreur("");
    } catch (err) {
      if (err.statut === 401) onSessionExpiree();
      setErreur(err.message);
    } finally {
      setChargement(false);
    }
  }, [jeton, periode, filtres, onSessionExpiree]);

  useEffect(() => {
    charger();
    const minuteur = setInterval(charger, 30000);
    return () => clearInterval(minuteur);
  }, [charger]);

  async function retraiter() {
    try {
      const r = await appeler("/admin/messages/retraiter", { methode: "POST", jeton });
      setInfo(`${r.messages_relances} message(s) relancé(s).`);
      setTimeout(charger, 1500);
    } catch (err) {
      setErreur(err.message);
    }
  }

  const changer = (nom, valeur) => setFiltres((f) => ({ ...f, [nom]: valeur }));

  if (erreur && !donnees) return <p className="alerte erreur">{erreur}</p>;
  if (!donnees) return <p className="discret">Chargement du tableau de bord…</p>;

  const ind = donnees.indicateurs;
  const r = donnees.repartitions;

  return (
    <div className={`page tableau ${chargement ? "en-chargement" : ""}`}>
      {/* Filtres : une seule ligne au-dessus de tout */}
      <section className="barre-filtres">
        <div className="segments" role="group" aria-label="Période">
          {PERIODES.map((p) => (
            <button key={p.id} className={periode === p.id ? "segment actif" : "segment"} onClick={() => setPeriode(p.id)}>
              {p.titre}
            </button>
          ))}
        </div>
        {admin && (
          <select value={filtres.source_id} onChange={(e) => changer("source_id", e.target.value)} aria-label="Source">
            <option value="">Toutes les sources</option>
            {donnees.filtres_disponibles.sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.nom}
              </option>
            ))}
          </select>
        )}
        <select value={filtres.zone} onChange={(e) => changer("zone", e.target.value)} aria-label="Zone">
          <option value="">Toutes les zones</option>
          {donnees.filtres_disponibles.zones.map((z) => (
            <option key={z} value={z}>
              {z}
            </option>
          ))}
        </select>
        <select value={filtres.langue} onChange={(e) => changer("langue", e.target.value)} aria-label="Langue">
          <option value="">Toutes les langues</option>
          {donnees.filtres_disponibles.langues.map((l) => (
            <option key={l} value={l}>
              {LANGUES[l] || l}
            </option>
          ))}
        </select>
        <select value={filtres.pas} onChange={(e) => changer("pas", e.target.value)} aria-label="Granularité">
          <option value="">Granularité auto</option>
          <option value="jour">Par jour</option>
          <option value="semaine">Par semaine</option>
          <option value="mois">Par mois</option>
        </select>
        <button onClick={charger} disabled={chargement}>
          {chargement ? "…" : "Actualiser"}
        </button>
      </section>

      {erreur && <p className="alerte erreur">{erreur}</p>}
      {info && <p className="alerte succes">{info}</p>}

      {/* Chiffre principal + tuiles */}
      <section className="bandeau">
        <div className="carte heros">
          <span className="tuile-titre">Messages reçus sur la période</span>
          <span className="heros-valeur">{nombre(ind.total)}</span>
          <Variation pct={ind.variation_pct} />
          <span className="discret">
            {formaterDate(donnees.periode.depuis)} → {formaterDate(donnees.periode.jusqua)}
          </span>
        </div>
        <div className="tuiles">
          <Tuile titre="En langues locales" valeur={`${ind.part_langues_locales.toLocaleString("fr-FR")} %`} detail={`${ind.langues} langues`} />
          <Tuile titre="Effets secondaires" valeur={`${ind.part_effets_secondaires.toLocaleString("fr-FR")} %`} detail="des préoccupations classées" />
          <Tuile titre="Idées reçues et rumeurs" valeur={nombre(ind.rumeurs)} detail="messages" />
          <Tuile titre="Personnes distinctes" valeur={nombre(ind.personnes)} detail="pseudonymisées" />
          <Tuile
            titre="Solutions contributrices"
            valeur={admin ? `${ind.sources_actives} / ${ind.sources_total}` : nombre(ind.sources_actives)}
            detail={`${ind.zones} zones couvertes`}
          />
          <Tuile
            titre="Accord IA / conseillères"
            valeur={ind.validation_accord_pct === null ? "—" : `${ind.validation_accord_pct.toLocaleString("fr-FR")} %`}
            detail={ind.validation_total ? `sur ${nombre(ind.validation_total)} fiches d'appel` : "aucune fiche d'appel sur la période"}
          />
          <Tuile
            titre="En attente de traitement"
            valeur={nombre(ind.en_attente)}
            detail={`${ind.part_audio.toLocaleString("fr-FR")} % d'appels audio`}
            accent={admin && ind.en_attente ? "attente" : null}
          />
        </div>
      </section>

      <div className="grille-tableau">
        {/* Signaux émergents */}
        <section className="carte zone-signaux">
          <div className="titre-page">
            <h3>Signaux émergents</h3>
            <span className="discret">14 derniers jours vs 8 semaines précédentes</span>
          </div>
          {donnees.signaux.length === 0 ? (
            <p className="discret">Aucune hausse inhabituelle détectée.</p>
          ) : (
            <ul className="signaux">
              {donnees.signaux.map((s) => (
                <Signal key={`${s.categorie}-${s.dimension}-${s.valeur}`} signal={s} theme={theme} />
              ))}
            </ul>
          )}
        </section>

        {/* Évolution */}
        <section className="carte zone-evolution">
          <div className="titre-page">
            <h3>Évolution des préoccupations</h3>
            <span className="discret">par {donnees.periode.pas} · cliquez la légende pour masquer une courbe</span>
          </div>
          <Evolution donnees={donnees.evolution} pas={donnees.periode.pas} theme={theme} hauteur={Math.max(320, 120 + donnees.signaux.length * 44)} />
        </section>
      </div>

      {/* Croisements */}
      <section className="carte">
        <div className="titre-page entete-carte">
          <h3>Préoccupations par {DIMENSIONS[croisement].titre.toLowerCase()}</h3>
          <div className="segments" role="group" aria-label="Croiser avec">
            {Object.entries(DIMENSIONS).map(([id, d]) => (
              <button key={id} className={croisement === id ? "segment actif" : "segment"} onClick={() => setCroisement(id)}>
                {d.titre}
              </button>
            ))}
          </div>
        </div>
        <CarteChaleur croisement={donnees.croisements[croisement]} libellesColonnes={DIMENSIONS[croisement].libelles} theme={theme} />
      </section>

      {/* Répartitions */}
      <div className="grille-repartitions">
        <section className="carte">
          <h3>Préoccupations</h3>
          <Barres donnees={r.categorie} libelles={CATEGORIES} theme={theme} />
        </section>
        <section className="carte">
          <h3>Langues</h3>
          <Barres donnees={r.langue} libelles={LANGUES} theme={theme} />
        </section>
        <section className="carte">
          <h3>Zones</h3>
          <Barres donnees={r.zone} theme={theme} max={12} />
        </section>
        <section className="carte">
          <h3>Méthodes citées</h3>
          <Barres donnees={r.methode} libelles={METHODES_LIBELLES} theme={theme} />
        </section>
        <section className="carte">
          <h3>Tranches d'âge</h3>
          <Barres donnees={[...r.tranche_age].sort((a, b) => (a.cle > b.cle ? 1 : -1))} theme={theme} />
        </section>
        <section className="carte">
          <h3>Canaux et types de solution</h3>
          <Barres donnees={r.canal} libelles={CANAUX} theme={theme} />
          <Barres donnees={r.type_source} libelles={TYPES_SOURCE} theme={theme} />
        </section>
      </div>

      <div className="grille-tableau">
        {/* Santé des connecteurs : équipe du projet seulement */}
        {admin && (
        <section className="carte tableau-conteneur zone-connecteurs">
          <div className="titre-page entete-carte">
            <h3>Santé des connecteurs</h3>
            <button onClick={retraiter} disabled={!ind.en_attente}>
              Relancer les messages en attente
            </button>
          </div>
          <div className="prises compactes">
            <span className={`prise-mini ${donnees.prises.langue ? "ok" : "attente"}`}>
              <span className="pastille" /> API de langue : {donnees.prises.langue ? "branchée" : "non branchée"}
            </span>
            <span className={`prise-mini ${donnees.prises.classification ? "ok" : "attente"}`}>
              <span className="pastille" /> API de classification : {donnees.prises.classification ? "branchée" : "mots-clés provisoires"}
            </span>
          </div>
          <table>
            <thead>
              <tr>
                <th>Solution</th>
                <th>Mode</th>
                <th className="nombre">Période</th>
                <th className="nombre">7 jours</th>
                <th>Dernier message</th>
              </tr>
            </thead>
            <tbody>
              {donnees.sources.map((s) => (
                <tr key={s.id} className={s.actif ? "" : "inactive"}>
                  <td>
                    <strong>{s.nom}</strong>
                    <div className="discret">{libelle(TYPES_SOURCE, s.type)}</div>
                  </td>
                  <td>
                    <span className="badge">{s.mode}</span>
                    {!s.actif && <span className="badge gris">désactivée</span>}
                  </td>
                  <td className="nombre">{nombre(s.messages_periode)}</td>
                  <td className="nombre">{nombre(s.messages_7j)}</td>
                  <td>{formaterDate(s.dernier_message)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        )}

        {/* Derniers messages : accès détaillé seulement (le hub n'en envoie pas sinon) */}
        {donnees.derniers_messages.length > 0 && (
        <section className="carte zone-flux">
          <h3>Derniers messages traités</h3>
          <ul className="flux">
            {donnees.derniers_messages.map((m) => (
              <li key={m.id}>
                <div className="flux-texte">« {m.texte_fr} »</div>
                <div className="discret">
                  <span className="cle-carre" style={{ background: couleurCategorie(theme, m.categorie) }} />
                  {CATEGORIES[m.categorie] || "—"} · {LANGUES[m.langue] || m.langue} · {m.zone || "zone inconnue"} · {m.source} ·{" "}
                  {formaterDate(m.survenu_le)}
                </div>
              </li>
            ))}
          </ul>
        </section>
        )}
      </div>
    </div>
  );
}
