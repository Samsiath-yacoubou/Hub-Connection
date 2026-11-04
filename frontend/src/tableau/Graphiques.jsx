import { useState } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CATEGORIES, nombre } from "../libelles.js";
import { ORDRE_CATEGORIES, couleurCategorie, couleurIntensite } from "./couleurs.js";

function formaterPeriode(iso, pas) {
  const d = new Date(`${iso}T00:00:00`);
  if (pas === "mois") return d.toLocaleDateString("fr-FR", { month: "short", year: "2-digit" });
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
}

// ---------- Évolution des préoccupations (courbes) ----------

function InfoBulleEvolution({ active, payload, label, pas }) {
  if (!active || !payload?.length) return null;
  const titre = pas === "semaine" ? `Semaine du ${formaterPeriode(label, "jour")}` : formaterPeriode(label, pas);
  return (
    <div className="infobulle">
      <strong>{titre}</strong>
      {payload[0].payload.partielle && <div className="discret infobulle-note">Période incomplète</div>}
      {[...payload]
        .sort((a, b) => b.value - a.value)
        .map((p) => (
          <div key={p.dataKey} className="infobulle-ligne">
            <span className="pastille-serie" style={{ background: p.color }} />
            <span>{CATEGORIES[p.dataKey]}</span>
            <span className="infobulle-valeur">{nombre(p.value)}</span>
          </div>
        ))}
      <div className="infobulle-total">Total : {nombre(payload[0].payload.total)}</div>
    </div>
  );
}

export function Evolution({ donnees, pas, theme, hauteur = 320 }) {
  const n = donnees.length;
  // Zones grisées sur les tranches incomplètes (début coupé par le filtre, tranche en cours)
  const zonesPartielles = [];
  if (n > 1 && donnees[0].partielle) zonesPartielles.push({ x1: donnees[0].periode, x2: donnees[1].periode, texte: "partielle" });
  if (n > 1 && donnees[n - 1].partielle) zonesPartielles.push({ x1: donnees[n - 2].periode, x2: donnees[n - 1].periode, texte: "en cours" });
  const [masquees, setMasquees] = useState(new Set());
  const basculer = (c) =>
    setMasquees((m) => {
      const n = new Set(m);
      n.has(c) ? n.delete(c) : n.add(c);
      return n;
    });

  return (
    <>
      <div className="legende" role="group" aria-label="Préoccupations affichées">
        {ORDRE_CATEGORIES.map((c) => (
          <button key={c} className={`legende-item ${masquees.has(c) ? "masquee" : ""}`} onClick={() => basculer(c)} aria-pressed={!masquees.has(c)}>
            <span className="cle-ligne" style={{ background: couleurCategorie(theme, c) }} />
            {CATEGORIES[c]}
          </button>
        ))}
      </div>
      <div className="graphique" style={{ height: hauteur }}>
        <ResponsiveContainer>
          <LineChart data={donnees} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
            <CartesianGrid vertical={false} stroke={theme.grille} />
            <XAxis
              dataKey="periode"
              tickFormatter={(v) => formaterPeriode(v, pas)}
              tick={{ fill: theme.texteDiscret, fontSize: 12 }}
              axisLine={{ stroke: theme.axe }}
              tickLine={false}
              minTickGap={24}
            />
            <YAxis tick={{ fill: theme.texteDiscret, fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
            {zonesPartielles.map((z) => (
              <ReferenceArea
                key={z.texte}
                x1={z.x1}
                x2={z.x2}
                fill={theme.grille}
                fillOpacity={0.45}
                strokeOpacity={0}
                label={{ value: z.texte, position: "insideTop", fill: theme.texteDiscret, fontSize: 11 }}
              />
            ))}
            <Tooltip content={<InfoBulleEvolution pas={pas} />} cursor={{ stroke: theme.axe, strokeWidth: 1 }} />
            {ORDRE_CATEGORIES.filter((c) => !masquees.has(c)).map((c) => (
              <Line
                key={c}
                type="monotone"
                dataKey={c}
                stroke={couleurCategorie(theme, c)}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 5, stroke: theme.surface, strokeWidth: 2 }}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

// ---------- Barres horizontales (une seule série) ----------

function InfoBulleSimple({ active, payload, total }) {
  if (!active || !payload?.length) return null;
  const { libelle, valeur } = payload[0].payload;
  return (
    <div className="infobulle">
      <strong>{libelle}</strong>
      <div>
        {nombre(valeur)} message{valeur > 1 ? "s" : ""} · {total ? Math.round((100 * valeur) / total) : 0} %
      </div>
    </div>
  );
}

export function Barres({ donnees, libelles = {}, theme, couleur, max = 10 }) {
  const lignes = donnees
    .filter((d) => d.valeur > 0)
    .slice(0, max)
    .map((d) => ({ ...d, libelle: libelles[d.cle] || d.cle || "Non renseigné" }));
  const total = donnees.reduce((s, d) => s + d.valeur, 0);
  if (!lignes.length) return <p className="discret">Aucune donnée sur la période.</p>;

  return (
    <div className="graphique" style={{ height: Math.max(120, lignes.length * 34 + 16) }}>
      <ResponsiveContainer>
        <BarChart data={lignes} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }} barCategoryGap={6}>
          <XAxis type="number" hide />
          <YAxis
            type="category"
            dataKey="libelle"
            width={130}
            tick={{ fill: theme.texteDiscret, fontSize: 12 }}
            axisLine={{ stroke: theme.axe }}
            tickLine={false}
          />
          <Tooltip content={<InfoBulleSimple total={total} />} cursor={{ fill: theme.grille, opacity: 0.5 }} />
          <Bar dataKey="valeur" fill={couleur || theme.series[0]} radius={[0, 4, 4, 0]} maxBarSize={20} isAnimationActive={false}>
            <LabelList dataKey="valeur" position="right" formatter={nombre} style={{ fill: "var(--texte)", fontSize: 12 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// ---------- Carte de chaleur préoccupation × dimension ----------

export function CarteChaleur({ croisement, libellesColonnes = {}, theme }) {
  const [survol, setSurvol] = useState(null);
  const { lignes, colonnes, valeurs } = croisement;
  if (!colonnes.length) return <p className="discret">Aucune donnée classée sur la période.</p>;
  const max = Math.max(1, ...valeurs.flat());
  const totauxColonnes = colonnes.map((_, j) => valeurs.reduce((s, ligne) => s + ligne[j], 0));

  return (
    <div className="chaleur-conteneur">
      <table className="chaleur">
        <thead>
          <tr>
            <th />
            {colonnes.map((c, j) => (
              <th key={c} className={survol?.j === j ? "survol" : ""} scope="col">
                {libellesColonnes[c] || c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {lignes.map((ligne, i) => (
            <tr key={ligne}>
              <th scope="row" className={survol?.i === i ? "survol" : ""}>
                <span className="cle-carre" style={{ background: couleurCategorie(theme, ligne) }} />
                {CATEGORIES[ligne]}
              </th>
              {colonnes.map((c, j) => {
                const v = valeurs[i][j];
                const { fond, encre } = couleurIntensite(theme, v, max);
                const part = totauxColonnes[j] ? Math.round((100 * v) / totauxColonnes[j]) : 0;
                return (
                  <td
                    key={c}
                    style={{ background: fond, color: encre }}
                    onMouseEnter={() => setSurvol({ i, j })}
                    onMouseLeave={() => setSurvol(null)}
                    title={`${CATEGORIES[ligne]} · ${libellesColonnes[c] || c} : ${v} message(s), ${part} % de la colonne`}
                  >
                    {v || ""}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="echelle">
        <span className="discret">Moins</span>
        <span className="echelle-degrade" style={{ background: `linear-gradient(to right, ${theme.sequentiel.join(",")})` }} />
        <span className="discret">Plus ({nombre(max)})</span>
      </div>
    </div>
  );
}
