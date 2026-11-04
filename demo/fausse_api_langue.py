"""SIMULATION de l'API de langue, pour les démonstrations tant que la vraie API n'est pas branchée.

Elle ne comprend RIEN au son : elle renvoie des phrases préparées, dans l'ordre, comme si un appel en fon
avait été transcrit et traduit. À ne jamais utiliser avec de vrais appels.

    uvicorn demo.fausse_api_langue:app --port 8100
puis lancer le hub avec HUB_LANGUE_API_URL=http://127.0.0.1:8100/traiter
"""
from collections import defaultdict

from fastapi import FastAPI, Request

app = FastAPI(title="API de langue (SIMULATION)")

REPLIQUES = {
    "appelante": [
        ("[fon] question sur l'implant", "Bonjour, j'ai une question sur l'implant."),
        ("[fon] saignements depuis trois semaines", "Depuis trois semaines je saigne sans arrêt, ce n'est pas normal ?"),
        ("[fon] peur de devenir stérile", "Mon mari dit que l'implant va me rendre stérile, j'ai peur."),
        ("[fon] retrait au centre de santé", "Est-ce que je peux le faire enlever au centre de santé ?"),
    ],
    "conseillere": [
        ("Bonjour madame, je vous écoute.", "Bonjour madame, je vous écoute."),
        ("Les saignements sont un effet possible…", "Les saignements sont un effet possible, mais il faut consulter."),
        ("Non, l'implant ne rend pas stérile…", "Non, l'implant ne rend pas stérile : la fertilité revient après le retrait."),
    ],
}
compteurs: dict[tuple[str, str], int] = defaultdict(int)


@app.post("/traiter")
async def traiter(requete: Request):
    formulaire = await requete.form() if "multipart" in requete.headers.get("content-type", "") else {}
    appel, piste = str(formulaire.get("appel_id", "fichier")), str(formulaire.get("piste", "appelante"))
    if appel == "fichier":  # appel complet envoyé d'un coup
        return {"langue": "fon", "transcription": " ".join(o for o, _ in REPLIQUES["appelante"]),
                "traduction": " ".join(t for _, t in REPLIQUES["appelante"])}
    repliques = REPLIQUES["conseillere" if piste == "conseillere" else "appelante"]
    n = compteurs[(appel, piste)]
    compteurs[(appel, piste)] += 1
    originale, traduction = repliques[n % len(repliques)]
    return {"langue": "fr" if piste == "conseillere" else "fon", "transcription": originale, "traduction": traduction}
