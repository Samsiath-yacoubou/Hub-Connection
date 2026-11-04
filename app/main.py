import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import parametres
from app.db import init_db
from app.appels import audiosocket
from app.routes import admin, ambassadrices, appels, donnees, ingestion, tableau
from app.synchro import boucle_synchro

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
log = logging.getLogger("hub")


@asynccontextmanager
async def cycle_de_vie(_app: FastAPI):
    init_db()
    if parametres.admin_token == "changez-moi":
        log.warning("HUB_ADMIN_TOKEN n'est pas défini : jeton de développement 'changez-moi' utilisé.")
    tache = asyncio.create_task(boucle_synchro()) if parametres.synchro_auto else None
    serveur_audio = await audiosocket.demarrer(parametres.audiosocket_port) if parametres.audiosocket_port else None
    yield
    if serveur_audio:
        serveur_audio.close()
    if tache:
        tache.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tache


app = FastAPI(
    title="Hub de connexion des solutions de planification familiale",
    description=(
        "Connecte les lignes vertes, chatbots, applications et plateformes d'information, "
        "harmonise leurs données et les transmet aux API de langue et de classification."
    ),
    version="0.1.0",
    lifespan=cycle_de_vie,
)
app.include_router(ingestion.router)
app.include_router(admin.router)
app.include_router(tableau.router)
app.include_router(ambassadrices.admin)
app.include_router(ambassadrices.public)
app.include_router(appels.router)
app.include_router(donnees.router)
app.include_router(donnees.admin)


@app.get("/sante", tags=["Supervision"])
def sante():
    return {"statut": "ok"}
