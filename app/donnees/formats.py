"""Mise en forme des jeux de données : CSV (standard), Excel (avec dictionnaire et notice), JSON."""
import csv
import io
import json
from datetime import datetime
from typing import Iterable, Iterator

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.donnees.jeux import LICENCE, Jeu

FORMATS = {
    "csv": ("text/csv; charset=utf-8", "csv"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "json": ("application/json", "json"),
}


class Compteur:
    """Compte les lignes au passage, pour le journal des téléchargements."""

    def __init__(self, lignes: Iterable[list]):
        self.lignes, self.n = lignes, 0

    def __iter__(self):
        for ligne in self.lignes:
            self.n += 1
            yield ligne


def en_csv(jeu: Jeu, lignes: Iterable[list]) -> Iterator[str]:
    """CSV standard (virgule, UTF-8) : s'ouvre directement dans R, Python, Stata, SPSS."""
    tampon = io.StringIO()
    ecrivain = csv.writer(tampon)
    ecrivain.writerow([c.nom for c in jeu.colonnes])
    for i, ligne in enumerate(lignes, 1):
        ecrivain.writerow(["" if v is None else ("true" if v is True else "false" if v is False else v) for v in ligne])
        if i % 500 == 0:
            yield tampon.getvalue()
            tampon.seek(0)
            tampon.truncate()
    yield tampon.getvalue()


def en_json(jeu: Jeu, lignes: Iterable[list], metadonnees: dict) -> Iterator[str]:
    noms = [c.nom for c in jeu.colonnes]
    entete = {**metadonnees, "colonnes": [c.__dict__ for c in jeu.colonnes]}
    yield json.dumps(entete, ensure_ascii=False)[:-1] + ', "donnees": ['
    for i, ligne in enumerate(lignes):
        yield ("," if i else "") + json.dumps(dict(zip(noms, ligne)), ensure_ascii=False)
    yield "]}"


def en_xlsx(jeu: Jeu, lignes: Iterable[list], metadonnees: dict) -> bytes:
    classeur = Workbook()
    gras, entete_fond = Font(bold=True), PatternFill("solid", fgColor="DDEBF7")

    donnees = classeur.active
    donnees.title = "Données"
    donnees.append([c.nom for c in jeu.colonnes])
    for cellule in donnees[1]:
        cellule.font, cellule.fill = gras, entete_fond
    for ligne in lignes:
        donnees.append(["oui" if v is True else "non" if v is False else v for v in ligne])
    donnees.freeze_panes = "A2"
    donnees.auto_filter.ref = donnees.dimensions
    for i, colonne in enumerate(jeu.colonnes, 1):
        donnees.column_dimensions[get_column_letter(i)].width = 60 if colonne.nom == "texte_fr" else max(12, len(colonne.nom) + 4)

    dictionnaire = classeur.create_sheet("Dictionnaire")
    dictionnaire.append(["Variable", "Type", "Description"])
    for cellule in dictionnaire[1]:
        cellule.font, cellule.fill = gras, entete_fond
    for c in jeu.colonnes:
        dictionnaire.append([c.nom, c.type, c.description])
    for lettre, largeur in (("A", 26), ("B", 12), ("C", 100)):
        dictionnaire.column_dimensions[lettre].width = largeur

    notice = classeur.create_sheet("À propos")
    lignes_notice = [
        ("Jeu de données", jeu.titre), ("Description", jeu.description), ("Niveau d'accès", jeu.niveau),
        ("Extrait le", metadonnees["genere_le"]), ("Extrait par", metadonnees["demande_par"]),
        ("Filtres", json.dumps(metadonnees["filtres"], ensure_ascii=False) or "aucun"),
        ("Secret statistique", metadonnees["secret_statistique"]), ("Conditions d'utilisation", LICENCE),
    ]
    for titre, valeur in lignes_notice:
        notice.append([titre, valeur])
        notice.cell(notice.max_row, 1).font = gras
        notice.cell(notice.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")
    notice.column_dimensions["A"].width, notice.column_dimensions["B"].width = 24, 110

    sortie = io.BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


def nom_fichier(jeu: Jeu, extension: str) -> str:
    return f"{jeu.id}_{datetime.now().strftime('%Y%m%d-%H%M')}.{extension}"
