from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import parametres

_sqlite = parametres.database_url.startswith("sqlite")
engine = create_engine(
    parametres.database_url,
    connect_args={"check_same_thread": False} if _sqlite else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_session():
    with SessionLocal() as session:
        yield session


def init_db() -> None:
    from app import models  # noqa: F401  (enregistre les tables)

    Base.metadata.create_all(engine)
    _ajouter_colonnes_manquantes()


def _ajouter_colonnes_manquantes() -> None:
    """Mise à jour légère du schéma : ajoute les nouvelles colonnes (toutes facultatives) aux tables existantes.

    Suffisant pour le pilote ; pour des changements plus lourds, passer à Alembic.
    """
    inspecteur = inspect(engine)
    with engine.begin() as connexion:
        for table in Base.metadata.sorted_tables:
            if not inspecteur.has_table(table.name):
                continue
            existantes = {c["name"] for c in inspecteur.get_columns(table.name)}
            for colonne in table.columns:
                if colonne.name not in existantes and colonne.nullable:
                    type_sql = colonne.type.compile(dialect=engine.dialect)
                    connexion.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{colonne.name}" {type_sql}'))
