"""Espace données : accès des institutions, jeux téléchargeables, secret statistique, journal."""
import csv
import io
import json

from openpyxl import load_workbook

from tests.conftest import ADMIN


def remplir(client, creer_source):
    cle = {"X-API-Key": creer_source("Ligne verte données")["cle_api"]}
    lot = [{"id_externe": f"b{i}", "contenu": "J'ai des saignements avec l'implant", "langue": "fr", "zone": "Borgou",
            "survenu_le": "2026-10-05T10:00:00", "consentement": True} for i in range(6)]
    lot += [{"id_externe": f"z{i}", "contenu": "On dit que la pilule rend stérile", "langue": "fr", "zone": "Zou",
             "survenu_le": "2026-10-06T10:00:00", "consentement": True} for i in range(2)]
    client.post("/v1/messages", headers=cle, json={"messages": lot})


def institution(client, niveau="agrege", nom="Ministère de la Santé"):
    r = client.post("/admin/institutions", headers=ADMIN, json={"nom": nom, "niveau": niveau, "contact": "dsme@sante.bj"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['cle']}"}, r.json()["id"]


def test_acces_et_catalogue(client):
    acces, _ = institution(client)
    assert client.get("/donnees/moi", headers=acces).json() == {"role": "institution", "nom": "Ministère de la Santé", "niveau": "agrege"}
    assert client.get("/donnees/moi", headers=ADMIN).json()["role"] == "admin"
    assert client.get("/donnees/moi", headers={"Authorization": "Bearer faux"}).status_code == 401
    assert client.get("/admin/sources", headers=acces).status_code == 401  # pas d'accès à l'administration

    jeux = {j["id"]: j for j in client.get("/donnees/catalogue", headers=acces).json()["jeux"]}
    assert jeux["agregats_hebdomadaires"]["accessible"] and not jeux["messages_anonymises"]["accessible"]
    assert all(j["colonnes"] for j in jeux.values())


def test_secret_statistique_et_formats(client, creer_source):
    remplir(client, creer_source)
    acces, _ = institution(client)

    r = client.get("/donnees/jeux/agregats_hebdomadaires", headers=acces, params={"format": "csv"})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    lignes = list(csv.DictReader(io.StringIO(r.text)))
    borgou = next(l for l in lignes if l["zone"] == "Borgou")
    zou = next(l for l in lignes if l["zone"] == "Zou")
    assert (borgou["nb_messages"], borgou["secret_statistique"]) == ("6", "false")
    assert (zou["nb_messages"], zou["secret_statistique"]) == ("", "true")  # 2 < 5 : masqué
    assert borgou["type_solution"] == "ligne_verte" and "Ligne verte données" not in r.text  # nom du partenaire jamais exposé

    donnees = client.get("/donnees/jeux/synthese_mensuelle_zones", headers=acces, params={"format": "json", "zone": "Borgou"}).json()
    assert donnees["filtres"] == {"zone": "Borgou"} and donnees["donnees"][0]["part_pct"] == 100.0
    assert donnees["colonnes"][0]["nom"] == "mois"

    classeur = load_workbook(io.BytesIO(client.get("/donnees/jeux/agregats_hebdomadaires", headers=acces, params={"format": "xlsx"}).content))
    assert classeur.sheetnames == ["Données", "Dictionnaire", "À propos"]
    assert classeur["Données"]["A1"].value == "semaine" and classeur["Données"].max_row == 3
    assert any("ré-identification" in str(c.value) for ligne in classeur["À propos"].iter_rows() for c in ligne)


def test_jeu_detaille_reserve(client, creer_source):
    remplir(client, creer_source)
    agrege, id_ = institution(client)
    assert client.get("/donnees/jeux/messages_anonymises", headers=agrege).status_code == 403

    client.patch(f"/admin/institutions/{id_}", headers=ADMIN, json={"niveau": "detaille"})
    r = client.get("/donnees/jeux/messages_anonymises", headers=agrege, params={"format": "json"}).json()
    assert len(r["donnees"]) == 8
    ligne = r["donnees"][0]
    assert ligne["date"] in ("2026-10-05", "2026-10-06") and "T" not in ligne["date"]  # arrondi au jour
    assert set(ligne) == {c["nom"] for c in r["colonnes"]} and "personne" not in json.dumps(ligne)


def test_journal_et_desactivation(client, creer_source):
    remplir(client, creer_source)
    acces, id_ = institution(client, nom="Partenariat de Ouagadougou")
    client.get("/donnees/jeux/signaux_emergents", headers=acces, params={"format": "csv"})
    [entree] = client.get("/admin/institutions/journal", headers=ADMIN).json()
    assert (entree["qui"], entree["jeu"], entree["format"]) == ("Partenariat de Ouagadougou", "signaux_emergents", "csv")
    [inst] = client.get("/admin/institutions", headers=ADMIN).json()
    assert inst["telechargements"] == 1 and inst["dernier_acces"]

    client.patch(f"/admin/institutions/{id_}", headers=ADMIN, json={"actif": False})
    assert client.get("/donnees/catalogue", headers=acces).status_code == 401


def test_tableau_de_bord_masque_pour_les_institutions(client, creer_source):
    remplir(client, creer_source)
    acces, _ = institution(client)
    vue = client.get("/donnees/tableau-de-bord", headers=acces).json()
    assert vue["indicateurs"]["total"] == 8
    assert vue["sources"] == [] and vue["derniers_messages"] == [] and vue["filtres_disponibles"]["sources"] == []
    assert client.get("/donnees/tableau-de-bord", headers=acces, params={"source_id": 1}).status_code == 403
    admin = client.get("/admin/tableau-de-bord", headers=ADMIN).json()
    assert admin["sources"] and admin["derniers_messages"] and admin["lecteur"]["role"] == "admin"
