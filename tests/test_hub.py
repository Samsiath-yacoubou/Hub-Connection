import json

import httpx

from app.connecteurs import registre
from app.connecteurs.rest import ConnecteurRest
from app.models import Message
from app.pipeline.classification import EtapeClassification, classer_par_mots_cles
from app.pipeline.executeur import traiter_message
from app.pipeline.langue import EtapeLangue
from tests.conftest import ADMIN


def msg(id_externe="1", **champs):
    base = {
        "id_externe": id_externe,
        "contenu": "J'ai des saignements depuis que j'ai mis l'implant",
        "langue": "fr",
        "survenu_le": "2026-10-01T10:00:00",
        "zone": "Cotonou",
        "consentement": True,
    }
    return {**base, **champs}


def test_acces_refuse_sans_cle_valide(client):
    assert client.post("/v1/messages", json={"messages": [msg()]}, headers={"X-API-Key": "faux"}).status_code == 401
    assert client.get("/admin/sources", headers={"Authorization": "Bearer faux"}).status_code == 401


def test_push_puis_traitement(client, creer_source):
    source = creer_source()
    cle = {"X-API-Key": source["cle_api"]}
    assert client.get("/v1/connexion", headers=cle).json()["connecte"] is True

    r = client.post("/v1/messages", headers=cle, json={"messages": [msg("1"), msg("1"), msg("2", consentement=False)]})
    assert r.json() | {"erreurs": []} == {"recus": 3, "crees": 1, "doublons": 1, "refuses_consentement": 1, "erreurs": []}

    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["statut"] == "traite"
    assert m["categorie"] == "cycle_effets_physiques"
    assert m["methode"] == "implant"
    assert m["classe_par"] == "mots_cles"


def test_message_en_fon_attend_l_api_de_langue(client, creer_source):
    cle = {"X-API-Key": creer_source()["cle_api"]}
    client.post("/v1/messages", headers=cle, json={"messages": [msg("1", langue="fon", contenu="Un ko mɔ ...")]})
    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["statut"] == "en_attente"
    assert m["erreur"].startswith("langue")
    assert client.get("/admin/etat", headers=ADMIN).json()["api_langue_branchee"] is False


def test_donnees_personnelles_masquees(client, creer_source):
    cle = {"X-API-Key": creer_source()["cle_api"]}
    contenu = "Rappelez-moi au +229 97 12 34 56 ou awa@mail.bj"
    client.post("/v1/messages", headers=cle, json={"messages": [msg(contenu=contenu, id_personne="22997123456")]})
    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["contenu"] == "Rappelez-moi au [telephone] ou [email]"
    assert "22997123456" not in json.dumps(m)


def test_erreurs_de_validation_sans_fuite_de_donnees(client, creer_source):
    cle = {"X-API-Key": creer_source()["cle_api"]}
    r = client.post("/v1/messages", headers=cle, json={"messages": [{"id_externe": "x", "contenu": "secret 97123456"}]})
    rapport = r.json()
    assert rapport["crees"] == 0 and len(rapport["erreurs"]) == 1
    assert "97123456" not in json.dumps(rapport)


def test_mapping_format_propre_a_la_source(client, creer_source):
    config = {
        "mapping": {"id_externe": "uuid", "contenu": "message.texte", "survenu_le": "horodatage", "zone": "user.commune"},
        "valeurs_par_defaut": {"consentement": True, "langue": "fr"},
    }
    cle = {"X-API-Key": creer_source("Chatbot", type="chatbot", config=config)["cle_api"]}
    brut = {"uuid": "abc", "message": {"texte": "On dit que la pilule rend stérile à vie"}, "horodatage": "2026-10-02T08:00:00", "user": {"commune": "Abomey"}}
    assert client.post("/v1/messages", headers=cle, json={"messages": [brut]}).json()["crees"] == 1
    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert (m["zone"], m["categorie"], m["methode"]) == ("Abomey", "idees_recues_rumeurs", "pilule")


def test_import_csv(client, creer_source):
    cle = {"X-API-Key": creer_source("Plateforme info", mode="fichier", type="plateforme_info")["cle_api"]}
    csv_texte = (
        "id_externe;contenu;langue;survenu_le;zone;consentement\n"
        "10;Quelle méthode choisir après mon accouchement ?;fr;2026-10-03T09:00:00;Parakou;oui\n"
        "11;Je veux arrêter la piqûre;fr;2026-10-03T09:05:00;;non\n"
    )
    r = client.post("/v1/fichier", headers=cle, files={"fichier": ("export.csv", csv_texte.encode(), "text/csv")})
    assert r.json()["crees"] == 1 and r.json()["refuses_consentement"] == 1
    export = client.get("/admin/export.csv", headers=ADMIN)
    assert export.status_code == 200 and "choix_changement_arret" in export.text


def test_synchro_pull(client, creer_source, monkeypatch):
    appels = []

    def api_partenaire(requete: httpx.Request):
        appels.append(dict(requete.url.params))
        donnees = [] if "depuis" in requete.url.params else [
            {"id": 1, "texte": "J'ai pris du poids avec l'injectable", "date": "2026-10-04T10:00:00"},
            {"id": 2, "texte": "Où trouver un centre de santé ?", "date": "2026-10-04T11:00:00"},
        ]
        return httpx.Response(200, json={"data": donnees})

    client_mock = httpx.Client(transport=httpx.MockTransport(api_partenaire))
    monkeypatch.setitem(registre.CONNECTEURS, "rest", lambda source: ConnecteurRest(source, client=client_mock))

    config = {
        "url": "https://partenaire.test/api", "chemin_liste": "data", "parametre_curseur": "depuis", "champ_curseur": "date",
        "mapping": {"id_externe": "id", "contenu": "texte", "survenu_le": "date"},
        "valeurs_par_defaut": {"consentement": True, "langue": "fr"},
    }
    source = creer_source("Appli", mode="pull", type="application", config=config)
    assert source["cle_api"] is None

    r = client.post(f"/admin/sources/{source['id']}/synchroniser", headers=ADMIN)
    assert r.json()["crees"] == 2
    client.post(f"/admin/sources/{source['id']}/synchroniser", headers=ADMIN)
    assert appels[1] == {"depuis": "2026-10-04T11:00:00"}  # ne redemande que les nouveautés
    stats = client.get("/admin/statistiques", headers=ADMIN).json()
    assert stats["par_source"] == {"Appli": 2}


def test_prise_api_de_langue():
    def api_langue(requete: httpx.Request):
        corps = json.loads(requete.content)
        assert corps["langue"] == "fon" and corps["langue_cible"] == "fr"
        return httpx.Response(200, json={"langue": "fon", "transcription": "...", "traduction": "Mes règles ne viennent plus"})

    etape = EtapeLangue("https://langue.test", client=httpx.Client(transport=httpx.MockTransport(api_langue)))
    message = Message(id=1, canal="audio", audio_url="https://x/appel.mp3", langue="fon")
    traiter_message(message, [etape, EtapeClassification(None)])
    assert message.statut == "traite"
    assert message.texte_fr == "Mes règles ne viennent plus"
    assert message.categorie == "cycle_effets_physiques"


def test_erreur_api_de_langue():
    etape = EtapeLangue("https://langue.test", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    message = Message(id=1, canal="texte", contenu="...", langue="fon")
    traiter_message(message, [etape])
    assert message.statut == "erreur" and message.erreur.startswith("langue")


def test_classement_mots_cles():
    assert classer_par_mots_cles("Est-ce que je pourrai avoir un enfant après le stérilet ?") == ("corps_humeur_fertilite", "diu")
    assert classer_par_mots_cles("Bonjour") == ("autre", None)


def test_tableau_de_bord_et_signal_dilue(client, creer_source):
    from datetime import datetime, timedelta

    cles = [{"X-API-Key": creer_source(f"Source {i}")["cle_api"]} for i in range(3)]
    maintenant = datetime.now()
    # 9 cas récents dans le Borgou, répartis sur 3 sources (3 chacune) : aucune ne voit seule une tendance
    for i, cle in enumerate(cles):
        lot = [msg(f"r{i}-{k}", zone="Borgou", survenu_le=(maintenant - timedelta(days=k + 1)).isoformat()) for k in range(3)]
        client.post("/v1/messages", headers=cle, json={"messages": lot})
    # Un seul cas sur les 8 semaines précédentes
    client.post("/v1/messages", headers=cles[0], json={"messages": [msg("ancien", zone="Borgou", survenu_le=(maintenant - timedelta(days=40)).isoformat())]})

    r = client.get("/admin/tableau-de-bord", headers=ADMIN)
    assert r.status_code == 200, r.text
    donnees = r.json()
    assert donnees["indicateurs"]["total"] == 10
    assert donnees["periode"]["pas"] == "semaine"
    assert sum(t["total"] for t in donnees["evolution"]) == 10
    signal = next(s for s in donnees["signaux"] if s["dimension"] == "zone" and s["valeur"] == "Borgou")
    assert (signal["categorie"], signal["recent"], signal["nb_sources"], signal["max_par_source"]) == ("cycle_effets_physiques", 9, 3, 3)
    assert donnees["croisements"]["zone"]["colonnes"] == ["Borgou"]

    filtre = client.get("/admin/tableau-de-bord", headers=ADMIN, params={"zone": "Cotonou"}).json()
    assert filtre["indicateurs"]["total"] == 0 and filtre["signaux"] == []
