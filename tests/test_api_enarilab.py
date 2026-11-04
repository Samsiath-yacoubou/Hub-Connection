"""Branchement sur l'API langue d'EnariLab : contrat de la requête (en-tête, champs, adresses) et lecture de la réponse."""
import httpx

from app.models import Message
from app.pipeline import api_enarilab
from app.pipeline.classification import EtapeClassification
from app.pipeline.executeur import traiter_message
from app.pipeline.langue import EtapeLangue

URL = "https://langue.test"


def reponse(traduction="je veux éviter une grossesse", texte="un jló ná nyi alɔ nú xo ɖiɖe", langue="fon", **extra):
    corps = {
        "id": "a1", "langue": {"code": langue}, "texte_source": texte,
        "transcription": {"texte": "TEXTE BRUT AVEC 97123456", "confiance": 0.98},
        "traduction": {"texte": traduction, "sens": "fon->fra"} if traduction else None,
        "classification": {"taxonomie": {"version": "2026-11-03-brouillon"}, "classes": [{"code": "C1.1", "score": 0.7}], "principale": {"code": "C1.1"}},
        "urgence": {"detectee": False}, "a_relire": {"requis": True, "motifs": ["aucune_classe"]},
    }
    corps.update(extra)
    return corps


def etape(handler, **kw):
    return EtapeLangue(URL, "enl_cle", client=httpx.Client(transport=httpx.MockTransport(handler)), type_api="enarilab", **kw)


def test_texte_en_fon_requete_et_reponse():
    vus = {}

    def api(requete: httpx.Request):
        vus["url"], vus["cle"] = str(requete.url), requete.headers.get("x-api-key")
        vus["auth"] = requete.headers.get("authorization")
        vus["corps"] = requete.read()
        return httpx.Response(200, json=reponse())

    message = Message(id=7, canal="texte", contenu="un jló ná nyi alɔ nú xo ɖiɖe", langue="fon", zone="Zou")
    traiter_message(message, [etape(api), EtapeClassification(None)])
    assert vus["url"] == "https://langue.test/v2/analyser/texte"
    assert vus["cle"] == "enl_cle" and vus["auth"] is None
    assert b'"consentement":true' in vus["corps"].replace(b" ", b"") and b'"langue":"fon"' in vus["corps"].replace(b" ", b"")
    assert message.statut == "traite"
    assert message.texte_fr == "je veux éviter une grossesse"
    # le hub garde le texte anonymisé, jamais la transcription brute
    assert message.transcription == "un jló ná nyi alɔ nú xo ɖiɖe" and "97123456" not in (message.transcription or "")
    assert message.extra["enarilab"]["principale"] == {"code": "C1.1"}
    assert message.extra["enarilab"]["a_relire"]["requis"] is True


def test_code_langue_du_hub_converti():
    codes = []

    def api(requete: httpx.Request):
        codes.append(requete.read().decode())
        return httpx.Response(200, json=reponse(langue="yor"))

    message = Message(id=1, canal="texte", contenu="x", langue="yo")
    traiter_message(message, [etape(api)])
    assert '"langue":"yor"' in codes[0].replace(" ", "")
    assert message.langue == "yo"  # le code d'origine du hub est conservé


def test_langue_inconnue_reste_en_attente_sans_appel():
    def api(requete):
        raise AssertionError("aucun appel attendu : l'API ne devine pas la langue")

    message = Message(id=1, canal="texte", contenu="x", langue=None)
    traiter_message(message, [etape(api)])
    assert message.statut == "en_attente"


def test_serveur_eteint_ou_sature_message_en_attente():
    for reponse_http in (httpx.Response(503), httpx.Response(502), httpx.Response(429, json={"erreur": {"code": "trop_de_requetes", "message": "x"}})):
        message = Message(id=1, canal="texte", contenu="x", langue="fon")
        traiter_message(message, [etape(lambda r, rep=reponse_http: rep)])
        assert message.statut == "en_attente", reponse_http.status_code

    def injoignable(requete):
        raise httpx.ConnectError("hors ligne")

    message = Message(id=1, canal="texte", contenu="x", langue="fon")
    traiter_message(message, [etape(injoignable)])
    assert message.statut == "en_attente"


def test_cle_refusee_est_une_erreur_explicite():
    message = Message(id=1, canal="texte", contenu="x", langue="fon")
    traiter_message(message, [etape(lambda r: httpx.Response(401, json={"erreur": {"code": "non_autorise", "message": "Clé d'API absente ou invalide."}}))])
    assert message.statut == "erreur" and "clé refusée" in message.erreur


def test_langue_sans_traduction_demande_une_personne():
    message = Message(id=1, canal="texte", contenu="x", langue="bba")
    traiter_message(message, [etape(lambda r: httpx.Response(200, json=reponse(traduction=None, langue="bba", a_relire={"requis": True, "motifs": ["langue_sans_traduction"]})))])
    assert message.statut == "erreur" and "langue_sans_traduction" in message.erreur
    assert message.transcription  # la transcription est gardée


def test_adresses_et_langues():
    assert api_enarilab.adresse("https://h/", True) == "https://h/v2/analyser"
    assert api_enarilab.adresse("https://h/v2/analyser/texte", False) == "https://h/v2/analyser/texte"
    assert [api_enarilab.code_langue(c) for c in ("fr", "yo", "FON", "baatonum", "xx", "", None)] == ["fra", "yor", "fon", "bba", None, None, None]


def test_mode_generique_inchange():
    def ancien(requete: httpx.Request):
        assert requete.headers.get("authorization") == "Bearer k" and not requete.headers.get("x-api-key")
        return httpx.Response(200, json={"langue": "fon", "transcription": "...", "traduction": "Bonjour"})

    e = EtapeLangue("https://langue.test/traiter", "k", client=httpx.Client(transport=httpx.MockTransport(ancien)))
    message = Message(id=1, canal="texte", contenu="x", langue="fon")
    traiter_message(message, [e])
    assert message.texte_fr == "Bonjour"


def test_texte_francais_passe_par_l_api_et_garde_le_texte_anonymise():
    def api(requete: httpx.Request):
        return httpx.Response(200, json=reponse(traduction=None, texte="Je veux arrêter la pilule, appelez-moi au [TELEPHONE]", langue="fra"))

    message = Message(id=1, canal="texte", contenu="Je veux arrêter la pilule, appelez-moi au 97 12 34 56", langue="fr")
    traiter_message(message, [etape(api)])
    assert message.statut == "traite" and message.langue == "fr"
    assert message.texte_fr == "Je veux arrêter la pilule, appelez-moi au [TELEPHONE]"
    assert "97 12" not in message.texte_fr
    assert message.extra["enarilab"]["classes"]
