#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mini-service bancaire fictif — projet Python en équipe.

Choix de conception de l'équipe
-------------------------------
* Interface interactive en console, entièrement en français.
* Stockage SQLite (une seule base, consultable avec SQL).
* Les montants sont conservés en cents entiers dans la base afin
  d'éviter les erreurs d'arrondi des nombres flottants.
* Un taux de conversion fixe est utilisé : 1 USD = 1,36 CAD.
* Les virements se font entre les comptes du même profil. Si les
  devises sont différentes, le montant de destination est converti.
* Le prêt est une simulation : aucun montant n'est déposé au compte.
* Toute saisie invalide est expliquée et redemandée ; l'utilisateur
  peut taper « annuler » pour revenir au menu sans rien enregistrer.

Ce programme n'est destiné qu'à une démonstration avec des données
fictives. N'y inscrivez aucun vrai mot de passe ni renseignement
personnel.
"""

from __future__ import annotations

import getpass
import hashlib
import re
import secrets
import sqlite3
import sys
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


# ---------------------------------------------------------------------------
# Constantes choisies par l'équipe
# ---------------------------------------------------------------------------

TAUX_CAD_POUR_USD = Decimal("1.36")  # 1 USD = 1,36 CAD
DEMO_NUMERO_CARTE = "4556123456789010"  # carte fictive de démonstration
MONTANT_MAX_CENTS = 100_000_000      # 1 000 000,00 par opération
PRET_MAX_CENTS = 5_000_000           # 50 000,00
TAUX_PRET_MAX = Decimal("30")        # 30 % par année

# Règles propres à chaque type de compte.
# Les montants sont en cents de la devise du compte.
REGLES_COMPTES = {
    "courant": {
        "etiquette": "Compte courant",
        "limite_debit_cents": 100_000,     # 1 000,00 par opération
        "solde_minimum_cents": 0,
        "penalite_cents": 0,
        "frais_operation_cents": 100,      # 1,00 par paiement ou virement
    },
    "epargne": {
        "etiquette": "Compte épargne",
        "limite_debit_cents": 200_000,     # 2 000,00 par opération
        "solde_minimum_cents": 10_000,     # solde minimal recommandé : 100,00
        "penalite_cents": 500,             # pénalité de 5,00
        "frais_operation_cents": 100,      # 1,00 par paiement ou virement
    },
    "etudiant": {
        "etiquette": "Compte étudiant",
        "limite_debit_cents": 50_000,      # 500,00 par opération
        "solde_minimum_cents": 0,
        "penalite_cents": 0,
        "frais_operation_cents": 50,       # 0,50 par paiement ou virement
    },
}

DEVISES = {"CAD", "USD"}
STATUTS_COMPTES = {"actif", "bloque"}

ETIQUETTES_OPERATIONS = {
    "depot": "Dépôt",
    "retrait": "Retrait",
    "paiement_facture": "Paiement de facture",
    "virement_sortant": "Virement envoyé",
    "virement_entrant": "Virement reçu",
    "conversion_sortante": "Conversion envoyée",
    "conversion_entrante": "Conversion reçue",
}

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,20}$")
ANNULER_MOTS = {"annuler", "q", "quitter"}


class AnnulationUtilisateur(Exception):
    """L'utilisateur a annulé l'étape en cours : rien n'est enregistré."""


class FinEntrees(Exception):
    """La source d'entrée est épuisée (fin du fichier, Ctrl+D, etc.)."""


class ErreurBancaire(ValueError):
    """Règle bancaire non respectée : l'opération ne doit pas être enregistrée."""


# ---------------------------------------------------------------------------
# Modèles (classes choisies par l'équipe)
# ---------------------------------------------------------------------------

@dataclass
class Utilisateur:
    id: int
    nom_utilisateur: str
    nom_affiche: str
    numero_carte: str | None = None


@dataclass
class Compte:
    id: int
    utilisateur_id: int
    nom: str
    type_compte: str
    devise: str
    solde_cents: int
    limite_debit_cents: int
    solde_minimum_cents: int
    penalite_cents: int
    statut: str = "actif"

    @property
    def etiquette_type(self) -> str:
        return REGLES_COMPTES[self.type_compte]["etiquette"]

    @property
    def frais_operation_cents(self) -> int:
        return REGLES_COMPTES[self.type_compte]["frais_operation_cents"]


@dataclass
class Operation:
    id: int
    compte_id: int
    type_operation: str
    montant_cents: int
    solde_avant_cents: int
    solde_apres_cents: int
    description: str
    devise: str
    date_operation: str
    groupe_operation: str | None = None
    contrepartie_nom: str | None = None
    taux_conversion: str | None = None
    date_echeance: str | None = None


@dataclass
class EcheancePret:
    mois: int
    interet_cents: int
    capital_cents: int
    paiement_cents: int
    solde_apres_cents: int


@dataclass
class SimulationPret:
    principal_cents: int
    taux_annuel_pourcent: Decimal
    duree_mois: int
    mensualite_cents: int
    interet_total_cents: int
    total_cents: int
    echeancier: list[EcheancePret]


# ---------------------------------------------------------------------------
# Utilitaires d'argent, de hachage et de normalisation
# ---------------------------------------------------------------------------

def format_money(cents: int, devise: str = "CAD") -> str:
    """Formate des cents en texte, par ex. 123456 -> '1 234,56 CAD'."""
    signe = "-" if cents < 0 else ""
    valeur = abs(int(cents))
    dollars, reste = divmod(valeur, 100)
    dollars_texte = f"{dollars:,}".replace(",", " ")
    return f"{signe}{dollars_texte},{reste:02d} {devise}"


def parse_amount_cents(texte: str, *, autoriser_zero: bool = False) -> int:
    """
    Convertit une saisie comme « 25,50 », « 25.50 $ » ou « 100 CAD »
    en cents. Lève ValueError avec un message clair en cas d'erreur.
    """
    if texte is None:
        raise ValueError("Le montant est vide. Exemple : 25,50")
    brut = str(texte).strip()
    if not brut:
        raise ValueError("Le montant est vide. Exemple : 25,50")

    # On accepte les espaces de milliers et un symbole de devise.
    nettoye = brut.replace("\u202f", "").replace("\u00a0", "").replace(" ", "")
    nettoye = nettoye.replace("$", "")
    nettoye = re.sub(r"(?i)(cad|usd)$", "", nettoye)
    nettoye = re.sub(r"(?i)^(cad|usd)", "", nettoye)
    nettoye = nettoye.replace(",", ".")

    try:
        valeur = Decimal(nettoye)
    except (InvalidOperation, ValueError):
        raise ValueError(
            f"« {brut} » n'est pas un montant valide. "
            "Entre un nombre seulement, par exemple 25,50."
        ) from None

    if not valeur.is_finite():
        raise ValueError("Le montant doit être un nombre fini. Exemple : 25,50.")

    arrondi = valeur.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if valeur != arrondi:
        raise ValueError(
            "Le montant doit avoir au plus deux décimales. Exemple : 25,50."
        )

    cents = int(arrondi * 100)
    if cents < 0 or (cents == 0 and not autoriser_zero):
        raise ValueError("Le montant doit être supérieur à zéro. Exemple : 25,50.")
    if cents > MONTANT_MAX_CENTS:
        raise ValueError(
            "Le montant dépasse la limite permise de "
            f"{format_money(MONTANT_MAX_CENTS)}. Réessaie avec un montant plus petit."
        )
    return cents


def analyser_date(texte: str) -> str:
    """
    Valide une date réelle au format AAAA-MM-JJ (une date impossible comme
    2026-02-30 est refusée) et la retourne sous forme ISO.
    """
    brut = str(texte or "").strip()
    if not brut:
        raise ValueError(
            "La date est vide. Format attendu : AAAA-MM-JJ, par exemple 2026-03-15."
        )
    try:
        valeur = date.fromisoformat(brut)
    except ValueError:
        raise ValueError(
            f"« {brut} » n'est pas une date valide. Format attendu : AAAA-MM-JJ, "
            "par exemple 2026-03-15 (et le jour doit exister dans le mois)."
        ) from None
    if valeur < date.today():
        raise ValueError("La date d'échéance ne peut pas être dans le passé.")
    if valeur > date.today() + timedelta(days=365 * 5):
        raise ValueError("La date d'échéance est trop éloignée (5 ans maximum).")
    return valeur.isoformat()


def convertir_cents(montant_cents: int, devise_source: str, devise_destination: str) -> int:
    """Convertit des cents avec le taux fixe 1 USD = 1,36 CAD."""
    if devise_source not in DEVISES or devise_destination not in DEVISES:
        raise ErreurBancaire(
            "Devise non prise en charge. Choisis CAD ou USD."
        )
    if montant_cents < 0:
        raise ErreurBancaire("Le montant à convertir ne peut pas être négatif.")
    if devise_source == devise_destination:
        return int(montant_cents)

    montant = Decimal(montant_cents)
    if devise_source == "USD" and devise_destination == "CAD":
        converti = montant * TAUX_CAD_POUR_USD
    else:  # CAD -> USD
        converti = montant / TAUX_CAD_POUR_USD
    return int(converti.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _hacher_secret(secret: str) -> str:
    """Hache un mot de passe ou une réponse avec un sel aléatoire."""
    sel = secrets.token_bytes(16)
    derivation = hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), sel, 200_000
    )
    return f"{sel.hex()}${derivation.hex()}"


def _verifier_secret(secret: str, empreinte: str) -> bool:
    try:
        sel_hex, derivation_hex = empreinte.split("$", 1)
        sel = bytes.fromhex(sel_hex)
    except (ValueError, AttributeError):
        return False
    derivation = hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), sel, 200_000
    )
    return secrets.compare_digest(derivation.hex(), derivation_hex)


def _normaliser_reponse(reponse: str) -> str:
    """Normalise une réponse de récupération : minuscules, sans accents."""
    texte = unicodedata.normalize("NFKD", str(reponse).strip().lower())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = re.sub(r"\s+", " ", texte)
    return texte.strip(" .!?")


def normaliser_numero_carte(numero_carte: str) -> str:
    """Ne garde que les chiffres d'un numéro de carte saisi."""
    return re.sub(r"\D", "", str(numero_carte or ""))


def formater_numero_carte(numero_carte: str) -> str:
    """Met un numéro de carte en groupes de quatre : 4556 1234 5678 9010."""
    chiffres = normaliser_numero_carte(numero_carte)
    return " ".join(chiffres[i:i + 4] for i in range(0, len(chiffres), 4))


def masquer_numero_carte(numero_carte: str) -> str:
    """Masque tout sauf les quatre derniers chiffres : •••• •••• •••• 9010."""
    chiffres = normaliser_numero_carte(numero_carte)
    if len(chiffres) <= 4:
        return "••••"
    derniers = chiffres[-4:]
    groupes_masques = ["••••"] * ((len(chiffres) - 4 + 3) // 4)
    return " ".join(groupes_masques + [derniers])


# ---------------------------------------------------------------------------
# Simulation de prêt (calcul pur, aucun argent ne bouge)
# ---------------------------------------------------------------------------

def calculer_pret(
    principal_cents: int,
    taux_annuel_pourcent: Decimal,
    duree_mois: int,
) -> SimulationPret:
    if principal_cents <= 0:
        raise ErreurBancaire("Le montant du prêt doit être supérieur à zéro.")
    if principal_cents > PRET_MAX_CENTS:
        raise ErreurBancaire(
            "Le prêt simulé dépasse la limite permise de "
            f"{format_money(PRET_MAX_CENTS)}."
        )
    if taux_annuel_pourcent < 0 or taux_annuel_pourcent > TAUX_PRET_MAX:
        raise ErreurBancaire(
            "Le taux annuel doit être entre 0 et "
            f"{TAUX_PRET_MAX} %. Exemple : 6,5."
        )
    if duree_mois < 6 or duree_mois > 120:
        raise ErreurBancaire("La durée du prêt doit être entre 6 et 120 mois.")

    taux_mensuel = (taux_annuel_pourcent / Decimal("100")) / Decimal("12")
    principal = Decimal(principal_cents)

    if taux_mensuel == 0:
        mensualite = int(
            (principal / duree_mois).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
    else:
        facteur = (Decimal("1") + taux_mensuel) ** duree_mois
        paiement = principal * taux_mensuel * facteur / (facteur - Decimal("1"))
        mensualite = int(paiement.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    solde = principal_cents
    echeancier: list[EcheancePret] = []
    interet_total = 0
    total = 0
    for mois in range(1, duree_mois + 1):
        interet = int(
            (Decimal(solde) * taux_mensuel).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        if mois == duree_mois:
            capital = solde
        else:
            capital = mensualite - interet
            if capital <= 0:
                raise ErreurBancaire(
                    "La mensualité calculée ne couvre pas les intérêts. "
                    "Réessaie avec une durée plus longue."
                )
            if capital > solde:
                capital = solde
        paiement = interet + capital
        solde -= capital
        interet_total += interet
        total += paiement
        echeancier.append(EcheancePret(mois, interet, capital, paiement, solde))

    return SimulationPret(
        principal_cents=principal_cents,
        taux_annuel_pourcent=taux_annuel_pourcent,
        duree_mois=duree_mois,
        mensualite_cents=mensualite,
        interet_total_cents=interet_total,
        total_cents=total,
        echeancier=echeancier,
    )


# ---------------------------------------------------------------------------
# Couche de service : règles bancaires + accès à SQLite
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS utilisateurs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_utilisateur TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nom_affiche TEXT NOT NULL,
    numero_carte TEXT,
    mot_de_passe_hash TEXT NOT NULL,
    question_recuperation TEXT NOT NULL,
    reponse_recuperation_hash TEXT NOT NULL,
    cree_le TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS comptes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    nom TEXT NOT NULL,
    type_compte TEXT NOT NULL CHECK (type_compte IN ('courant', 'epargne', 'etudiant')),
    devise TEXT NOT NULL CHECK (devise IN ('CAD', 'USD')),
    solde_cents INTEGER NOT NULL CHECK (solde_cents >= 0),
    limite_debit_cents INTEGER NOT NULL CHECK (limite_debit_cents > 0),
    solde_minimum_cents INTEGER NOT NULL CHECK (solde_minimum_cents >= 0),
    penalite_cents INTEGER NOT NULL CHECK (penalite_cents >= 0),
    statut TEXT NOT NULL DEFAULT 'actif' CHECK (statut IN ('actif', 'bloque')),
    cree_le TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compte_id INTEGER NOT NULL REFERENCES comptes(id) ON DELETE CASCADE,
    type_operation TEXT NOT NULL,
    montant_cents INTEGER NOT NULL CHECK (montant_cents > 0),
    solde_avant_cents INTEGER NOT NULL CHECK (solde_avant_cents >= 0),
    solde_apres_cents INTEGER NOT NULL CHECK (solde_apres_cents >= 0),
    description TEXT NOT NULL,
    devise TEXT NOT NULL CHECK (devise IN ('CAD', 'USD')),
    date_operation TEXT NOT NULL,
    groupe_operation TEXT,
    contrepartie_nom TEXT,
    taux_conversion TEXT,
    date_echeance TEXT
);

CREATE TABLE IF NOT EXISTS demandes_pret (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    montant_cents INTEGER NOT NULL CHECK (montant_cents > 0),
    taux_annuel_pourcent TEXT NOT NULL,
    duree_mois INTEGER NOT NULL CHECK (duree_mois >= 6 AND duree_mois <= 120),
    mensualite_cents INTEGER NOT NULL CHECK (mensualite_cents >= 0),
    interet_total_cents INTEGER NOT NULL CHECK (interet_total_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    date_simulation TEXT NOT NULL
);
"""


class Banque:
    """Règles bancaires et persistance. Ne connaît pas l'interface."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        if self.db_path.parent != Path(""):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()
        self._assurer_colonne_carte()
        self._assurer_colonne_echeance()
        self._creer_donnees_demo_si_vide()

    def fermer(self) -> None:
        self.conn.close()

    def _assurer_colonne_carte(self) -> None:
        """Ajoute la colonne carte aux bases créées avant cette fonction."""
        colonnes = {
            ligne["name"]
            for ligne in self.conn.execute("PRAGMA table_info(utilisateurs)")
        }
        if "numero_carte" not in colonnes:
            with self.conn:
                self.conn.execute(
                    "ALTER TABLE utilisateurs ADD COLUMN numero_carte TEXT"
                )
        with self.conn:
            self.conn.execute(
                "UPDATE utilisateurs SET numero_carte = ? "
                "WHERE nom_utilisateur = 'demo' "
                "AND (numero_carte IS NULL OR numero_carte = '')",
                (DEMO_NUMERO_CARTE,),
            )

    def _assurer_colonne_echeance(self) -> None:
        """Ajoute la colonne d'échéance aux bases créées avant cette fonction."""
        colonnes = {
            ligne["name"]
            for ligne in self.conn.execute("PRAGMA table_info(operations)")
        }
        if "date_echeance" not in colonnes:
            with self.conn:
                self.conn.execute(
                    "ALTER TABLE operations ADD COLUMN date_echeance TEXT"
                )

    # -- fabrique d'objets ---------------------------------------------

    @staticmethod
    def _ligne_vers_compte(ligne: sqlite3.Row) -> Compte:
        return Compte(
            id=ligne["id"],
            utilisateur_id=ligne["utilisateur_id"],
            nom=ligne["nom"],
            type_compte=ligne["type_compte"],
            devise=ligne["devise"],
            solde_cents=ligne["solde_cents"],
            limite_debit_cents=ligne["limite_debit_cents"],
            solde_minimum_cents=ligne["solde_minimum_cents"],
            penalite_cents=ligne["penalite_cents"],
            statut=ligne["statut"],
        )

    @staticmethod
    def _ligne_vers_operation(ligne: sqlite3.Row) -> Operation:
        return Operation(
            id=ligne["id"],
            compte_id=ligne["compte_id"],
            type_operation=ligne["type_operation"],
            montant_cents=ligne["montant_cents"],
            solde_avant_cents=ligne["solde_avant_cents"],
            solde_apres_cents=ligne["solde_apres_cents"],
            description=ligne["description"],
            devise=ligne["devise"],
            date_operation=ligne["date_operation"],
            groupe_operation=ligne["groupe_operation"],
            contrepartie_nom=ligne["contrepartie_nom"],
            taux_conversion=ligne["taux_conversion"],
            date_echeance=ligne["date_echeance"],
        )

    def _compte_ou_erreur(
        self, compte_id: int, utilisateur_id: int | None = None
    ) -> Compte:
        ligne = self.conn.execute(
            "SELECT * FROM comptes WHERE id = ?", (compte_id,)
        ).fetchone()
        if ligne is None:
            raise ErreurBancaire(
                "Compte introuvable. Choisis un compte dans la liste affichée."
            )
        compte = self._ligne_vers_compte(ligne)
        if utilisateur_id is not None and compte.utilisateur_id != utilisateur_id:
            raise ErreurBancaire(
                "Ce compte n'appartient pas à ton profil. Choisis un de tes comptes."
            )
        return compte

    # -- données fictives de démonstration ------------------------------

    def _creer_donnees_demo_si_vide(self) -> None:
        nombre = self.conn.execute(
            "SELECT COUNT(*) AS n FROM utilisateurs"
        ).fetchone()["n"]
        if nombre:
            return

        with self.conn:
            curseur = self.conn.execute(
                """
                INSERT INTO utilisateurs
                    (nom_utilisateur, nom_affiche, numero_carte, mot_de_passe_hash,
                     question_recuperation, reponse_recuperation_hash, cree_le)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "demo",
                    "Marie Démo",
                    DEMO_NUMERO_CARTE,
                    _hacher_secret("demo1234"),
                    "Quelle est ta couleur préférée ?",
                    _hacher_secret(_normaliser_reponse("bleu")),
                    date.today().isoformat(),
                ),
            )
            utilisateur_id = curseur.lastrowid

            demos = [
                # (nom, type, devise, solde initial, statut)
                ("Compte principal", "courant", "CAD", 125_000, "actif"),
                ("Épargne projets", "epargne", "CAD", 300_000, "actif"),
                ("Compte USD", "courant", "USD", 42_000, "actif"),
                ("Ancien compte étudiant", "etudiant", "CAD", 7_500, "bloque"),
            ]
            for nom, type_compte, devise, solde, statut in demos:
                regles = REGLES_COMPTES[type_compte]
                curseur = self.conn.execute(
                    """
                    INSERT INTO comptes
                        (utilisateur_id, nom, type_compte, devise, solde_cents,
                         limite_debit_cents, solde_minimum_cents, penalite_cents,
                         statut, cree_le)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        utilisateur_id,
                        nom,
                        type_compte,
                        devise,
                        solde,
                        regles["limite_debit_cents"],
                        regles["solde_minimum_cents"],
                        regles["penalite_cents"],
                        statut,
                        date.today().isoformat(),
                    ),
                )
                compte_id = curseur.lastrowid
                self.conn.execute(
                    """
                    INSERT INTO operations
                        (compte_id, type_operation, montant_cents,
                         solde_avant_cents, solde_apres_cents, description,
                         devise, date_operation)
                    VALUES (?, 'depot', ?, 0, ?, ?, ?, ?)
                    """,
                    (
                        compte_id,
                        solde,
                        solde,
                        "Dépôt initial de démonstration",
                        devise,
                        date.today().isoformat(),
                    ),
                )

    # -- profils, connexion et récupération -----------------------------

    def nom_utilisateur_existe(self, nom_utilisateur: str) -> bool:
        ligne = self.conn.execute(
            "SELECT 1 FROM utilisateurs WHERE nom_utilisateur = ? COLLATE NOCASE",
            (nom_utilisateur.strip(),),
        ).fetchone()
        return ligne is not None

    def creer_utilisateur(
        self,
        nom_utilisateur: str,
        nom_affiche: str,
        mot_de_passe: str,
        question_recuperation: str,
        reponse_recuperation: str,
    ) -> Utilisateur:
        nom_utilisateur = nom_utilisateur.strip()
        nom_affiche = nom_affiche.strip()
        question_recuperation = question_recuperation.strip()

        if not USERNAME_RE.match(nom_utilisateur):
            raise ErreurBancaire(
                "Nom d'utilisateur invalide : 3 à 20 caractères parmi "
                "lettres, chiffres, point, trait d'union et souligné. "
                "Exemple : marie.tremblay"
            )
        if len(nom_affiche) < 2 or len(nom_affiche) > 50:
            raise ErreurBancaire("Le nom affiché doit avoir entre 2 et 50 caractères.")
        if len(mot_de_passe) < 8:
            raise ErreurBancaire("Le mot de passe doit avoir au moins 8 caractères.")
        if len(question_recuperation) < 8:
            raise ErreurBancaire(
                "La question de récupération doit avoir au moins 8 caractères. "
                "Exemple : Quelle est ta couleur préférée ?"
            )
        if len(_normaliser_reponse(reponse_recuperation)) < 2:
            raise ErreurBancaire("La réponse de récupération est trop courte.")

        # Carte fictive unique attribuée au nouveau profil (démo seulement).
        numero_carte = None
        for _ in range(20):
            candidat = "4556" + "".join(
                str(secrets.randbelow(10)) for _ in range(12)
            )
            existe = self.conn.execute(
                "SELECT 1 FROM utilisateurs WHERE numero_carte = ?",
                (candidat,),
            ).fetchone()
            if existe is None:
                numero_carte = candidat
                break
        if numero_carte is None:
            raise ErreurBancaire("Impossible de générer un numéro de carte unique. Réessaie.")

        try:
            with self.conn:
                curseur = self.conn.execute(
                    """
                    INSERT INTO utilisateurs
                        (nom_utilisateur, nom_affiche, numero_carte, mot_de_passe_hash,
                         question_recuperation, reponse_recuperation_hash, cree_le)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        nom_utilisateur,
                        nom_affiche,
                        numero_carte,
                        _hacher_secret(mot_de_passe),
                        question_recuperation,
                        _hacher_secret(_normaliser_reponse(reponse_recuperation)),
                        date.today().isoformat(),
                    ),
                )
        except sqlite3.IntegrityError:
            raise ErreurBancaire(
                f"Le nom d'utilisateur « {nom_utilisateur} » est déjà utilisé. "
                "Choisis-en un autre."
            ) from None

        return Utilisateur(
            curseur.lastrowid, nom_utilisateur, nom_affiche, numero_carte
        )

    def authentifier(self, nom_utilisateur: str, mot_de_passe: str) -> Utilisateur | None:
        ligne = self.conn.execute(
            "SELECT * FROM utilisateurs WHERE nom_utilisateur = ? COLLATE NOCASE",
            (nom_utilisateur.strip(),),
        ).fetchone()
        if ligne is None:
            return None
        if not _verifier_secret(mot_de_passe, ligne["mot_de_passe_hash"]):
            return None
        return Utilisateur(
            ligne["id"],
            ligne["nom_utilisateur"],
            ligne["nom_affiche"],
            ligne["numero_carte"],
        )

    def authentifier_par_carte(
        self, numero_carte: str, mot_de_passe: str
    ) -> Utilisateur | None:
        """
        Connexion comme dans une vraie application bancaire :
        numéro de carte (espaces et tirets ignorés) + mot de passe.
        """
        chiffres = normaliser_numero_carte(numero_carte)
        if not (13 <= len(chiffres) <= 19):
            return None
        ligne = self.conn.execute(
            "SELECT * FROM utilisateurs WHERE numero_carte = ?",
            (chiffres,),
        ).fetchone()
        if ligne is None:
            return None
        if not _verifier_secret(mot_de_passe, ligne["mot_de_passe_hash"]):
            return None
        return Utilisateur(
            ligne["id"],
            ligne["nom_utilisateur"],
            ligne["nom_affiche"],
            ligne["numero_carte"],
        )

    def utilisateur_par_id(self, utilisateur_id: int) -> Utilisateur | None:
        ligne = self.conn.execute(
            "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
        ).fetchone()
        if ligne is None:
            return None
        return Utilisateur(
            ligne["id"],
            ligne["nom_utilisateur"],
            ligne["nom_affiche"],
            ligne["numero_carte"],
        )

    def question_recuperation_pour(self, nom_utilisateur: str) -> str | None:
        ligne = self.conn.execute(
            "SELECT question_recuperation FROM utilisateurs "
            "WHERE nom_utilisateur = ? COLLATE NOCASE",
            (nom_utilisateur.strip(),),
        ).fetchone()
        return ligne["question_recuperation"] if ligne else None

    def verifier_reponse_recuperation(self, nom_utilisateur: str, reponse: str) -> bool:
        ligne = self.conn.execute(
            "SELECT reponse_recuperation_hash FROM utilisateurs "
            "WHERE nom_utilisateur = ? COLLATE NOCASE",
            (nom_utilisateur.strip(),),
        ).fetchone()
        if ligne is None:
            return False
        return _verifier_secret(
            _normaliser_reponse(reponse), ligne["reponse_recuperation_hash"]
        )

    def changer_mot_de_passe(self, nom_utilisateur: str, nouveau_mot_de_passe: str) -> None:
        if len(nouveau_mot_de_passe) < 8:
            raise ErreurBancaire("Le mot de passe doit avoir au moins 8 caractères.")
        with self.conn:
            curseur = self.conn.execute(
                "UPDATE utilisateurs SET mot_de_passe_hash = ? "
                "WHERE nom_utilisateur = ? COLLATE NOCASE",
                (_hacher_secret(nouveau_mot_de_passe), nom_utilisateur.strip()),
            )
        if curseur.rowcount == 0:
            raise ErreurBancaire("Profil introuvable : vérifie le nom d'utilisateur.")

    # -- comptes ---------------------------------------------------------

    def lister_comptes(self, utilisateur_id: int) -> list[Compte]:
        lignes = self.conn.execute(
            "SELECT * FROM comptes WHERE utilisateur_id = ? ORDER BY id",
            (utilisateur_id,),
        ).fetchall()
        return [self._ligne_vers_compte(ligne) for ligne in lignes]

    def ouvrir_compte(
        self,
        utilisateur_id: int,
        nom: str,
        type_compte: str,
        devise: str,
        depot_initial_cents: int = 0,
    ) -> Compte:
        nom = nom.strip()
        devise = devise.strip().upper()
        if type_compte not in REGLES_COMPTES:
            raise ErreurBancaire(
                "Type de compte inconnu. Choisis : courant, epargne ou etudiant."
            )
        if devise not in DEVISES:
            raise ErreurBancaire("Devise non prise en charge. Choisis CAD ou USD.")
        if not nom or len(nom) > 30:
            raise ErreurBancaire("Le nom du compte doit avoir de 1 à 30 caractères.")
        if depot_initial_cents < 0:
            raise ErreurBancaire("Le dépôt initial ne peut pas être négatif.")
        if depot_initial_cents > MONTANT_MAX_CENTS:
            raise ErreurBancaire("Le dépôt initial dépasse la limite permise.")

        regles = REGLES_COMPTES[type_compte]
        with self.conn:
            curseur = self.conn.execute(
                """
                INSERT INTO comptes
                    (utilisateur_id, nom, type_compte, devise, solde_cents,
                     limite_debit_cents, solde_minimum_cents, penalite_cents,
                     statut, cree_le)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'actif', ?)
                """,
                (
                    utilisateur_id,
                    nom,
                    type_compte,
                    devise,
                    depot_initial_cents,
                    regles["limite_debit_cents"],
                    regles["solde_minimum_cents"],
                    regles["penalite_cents"],
                    date.today().isoformat(),
                ),
            )
            compte_id = curseur.lastrowid
            if depot_initial_cents > 0:
                self.conn.execute(
                    """
                    INSERT INTO operations
                        (compte_id, type_operation, montant_cents,
                         solde_avant_cents, solde_apres_cents, description,
                         devise, date_operation)
                    VALUES (?, 'depot', ?, 0, ?, 'Dépôt initial', ?, ?)
                    """,
                    (
                        compte_id,
                        depot_initial_cents,
                        depot_initial_cents,
                        devise,
                        date.today().isoformat(),
                    ),
                )
        return self._compte_ou_erreur(compte_id, utilisateur_id)

    # -- règles de débit (fonds, limite, pénalité) ------------------------

    def calculer_debit(
        self, compte: Compte, montant_cents: int, frais_cents: int = 0
    ) -> tuple[int, int, int]:
        """
        Retourne (pénalité, débit total, solde après) pour un débit du
        montant demandé, frais éventuels inclus. Lève ErreurBancaire sans
        rien modifier si le retrait est impossible.
        """
        if montant_cents <= 0:
            raise ErreurBancaire("Le montant doit être supérieur à zéro.")
        if compte.statut != "actif":
            raise ErreurBancaire(
                f"Le compte « {compte.nom} » est bloqué. Tu peux consulter "
                "son solde et son historique, mais aucune opération n'est permise."
            )
        if montant_cents > compte.limite_debit_cents:
            raise ErreurBancaire(
                "Le montant dépasse la limite par opération de ce compte : "
                f"{format_money(compte.limite_debit_cents, compte.devise)}. "
                "Réessaie avec un montant plus petit ou tape « annuler »."
            )
        if montant_cents > compte.solde_cents:
            raise ErreurBancaire(
                "Solde insuffisant : ce compte contient "
                f"{format_money(compte.solde_cents, compte.devise)}. "
                "Réessaie avec un montant plus petit ou tape « annuler »."
            )

        apres_sans_penalite = compte.solde_cents - montant_cents
        penalite = 0
        if (
            compte.penalite_cents > 0
            and apres_sans_penalite < compte.solde_minimum_cents
        ):
            penalite = compte.penalite_cents
        if penalite and apres_sans_penalite - penalite < 0:
            raise ErreurBancaire(
                "Solde insuffisant pour couvrir le montant et la pénalité "
                f"de {format_money(penalite, compte.devise)} liée au solde "
                f"minimal de {format_money(compte.solde_minimum_cents, compte.devise)}. "
                "Réessaie avec un montant plus petit ou tape « annuler »."
            )
        total = montant_cents + penalite + frais_cents
        apres = apres_sans_penalite - penalite - frais_cents
        if apres < 0:
            raise ErreurBancaire(
                "Solde insuffisant pour couvrir les frais d'opération de "
                f"{format_money(frais_cents, compte.devise)} en plus du montant "
                "et de la pénalité éventuelle. "
                "Réessaie avec un montant plus petit ou tape « annuler »."
            )
        return penalite, total, apres

    def _enregistrer_operation(
        self,
        compte_id: int,
        type_operation: str,
        montant_cents: int,
        solde_avant: int,
        solde_apres: int,
        description: str,
        devise: str,
        groupe_operation: str | None = None,
        contrepartie_nom: str | None = None,
        taux_conversion: str | None = None,
        date_echeance: str | None = None,
    ) -> int:
        curseur = self.conn.execute(
            """
            INSERT INTO operations
                (compte_id, type_operation, montant_cents, solde_avant_cents,
                 solde_apres_cents, description, devise, date_operation,
                 groupe_operation, contrepartie_nom, taux_conversion,
                 date_echeance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                compte_id,
                type_operation,
                montant_cents,
                solde_avant,
                solde_apres,
                description,
                devise,
                date.today().isoformat(),
                groupe_operation,
                contrepartie_nom,
                taux_conversion,
                date_echeance,
            ),
        )
        return curseur.lastrowid

    def _operation_par_id(self, operation_id: int) -> Operation:
        ligne = self.conn.execute(
            "SELECT * FROM operations WHERE id = ?", (operation_id,)
        ).fetchone()
        if ligne is None:  # ne devrait jamais arriver dans la transaction
            raise ErreurBancaire("Opération introuvable après l'enregistrement.")
        return self._ligne_vers_operation(ligne)

    # -- opérations courantes ---------------------------------------------

    def deposer(
        self, compte_id: int, montant_cents: int, utilisateur_id: int | None = None
    ) -> Operation:
        if montant_cents <= 0:
            raise ErreurBancaire("Le montant du dépôt doit être supérieur à zéro.")
        with self.conn:
            compte = self._compte_ou_erreur(compte_id, utilisateur_id)
            if compte.statut != "actif":
                raise ErreurBancaire(
                    f"Le compte « {compte.nom} » est bloqué : aucun dépôt n'est permis."
                )
            apres = compte.solde_cents + montant_cents
            self.conn.execute(
                "UPDATE comptes SET solde_cents = ? WHERE id = ?",
                (apres, compte_id),
            )
            operation_id = self._enregistrer_operation(
                compte_id, "depot", montant_cents,
                compte.solde_cents, apres, "Dépôt en argent", compte.devise,
            )
        return self._operation_par_id(operation_id)

    def retirer(
        self, compte_id: int, montant_cents: int, utilisateur_id: int | None = None
    ) -> Operation:
        with self.conn:
            compte = self._compte_ou_erreur(compte_id, utilisateur_id)
            _penalite, total_debite, apres = self.calculer_debit(compte, montant_cents)
            self.conn.execute(
                "UPDATE comptes SET solde_cents = ? WHERE id = ?",
                (apres, compte_id),
            )
            operation_id = self._enregistrer_operation(
                compte_id, "retrait", total_debite,
                compte.solde_cents, apres, "Retrait au guichet", compte.devise,
            )
        return self._operation_par_id(operation_id)

    def payer_facture(
        self,
        compte_id: int,
        montant_cents: int,
        beneficiaire: str,
        reference: str = "",
        utilisateur_id: int | None = None,
        date_echeance: str | None = None,
    ) -> Operation:
        beneficiaire = beneficiaire.strip()
        reference = reference.strip()
        if not beneficiaire or len(beneficiaire) > 50:
            raise ErreurBancaire(
                "Le nom du bénéficiaire de la facture doit avoir de 1 à 50 caractères."
            )
        if len(reference) > 30:
            raise ErreurBancaire("La référence de la facture doit avoir au plus 30 caractères.")
        if date_echeance:
            date_echeance = analyser_date(date_echeance)
        description = f"Paiement de facture à {beneficiaire}"
        if reference:
            description += f" (réf. {reference})"
        if date_echeance:
            description += f" (échéance {date_echeance})"

        with self.conn:
            compte = self._compte_ou_erreur(compte_id, utilisateur_id)
            frais = compte.frais_operation_cents
            _penalite, total_debite, apres = self.calculer_debit(
                compte, montant_cents, frais
            )
            self.conn.execute(
                "UPDATE comptes SET solde_cents = ? WHERE id = ?",
                (apres, compte_id),
            )
            operation_id = self._enregistrer_operation(
                compte_id, "paiement_facture", total_debite,
                compte.solde_cents, apres,
                description
                + (f" (frais {format_money(frais, compte.devise)})" if frais else ""),
                compte.devise,
                contrepartie_nom=beneficiaire, date_echeance=date_echeance,
            )
        return self._operation_par_id(operation_id)

    def transferer(
        self,
        compte_source_id: int,
        compte_destination_id: int,
        montant_source_cents: int,
        utilisateur_id: int | None = None,
        *,
        type_sortant: str = "virement_sortant",
        type_entrant: str = "virement_entrant",
        etiquette_sortante: str = "Virement vers",
        etiquette_entrante: str = "Virement reçu de",
    ) -> tuple[Operation, Operation]:
        """
        Virement atomique entre deux comptes du même profil. Si les
        devises diffèrent, le montant de destination est converti
        avec le taux fixe de l'équipe.
        """
        if compte_source_id == compte_destination_id:
            raise ErreurBancaire(
                "Le compte de destination doit être différent du compte source."
            )
        if montant_source_cents <= 0:
            raise ErreurBancaire("Le montant du virement doit être supérieur à zéro.")

        with self.conn:
            source = self._compte_ou_erreur(compte_source_id, utilisateur_id)
            destination = self._compte_ou_erreur(
                compte_destination_id, utilisateur_id
            )
            frais = source.frais_operation_cents
            _penalite, total_source, apres_source = self.calculer_debit(
                source, montant_source_cents, frais
            )
            if destination.statut != "actif":
                raise ErreurBancaire(
                    f"Le compte de destination « {destination.nom} » est bloqué : "
                    "le virement est annulé et aucun solde n'a été modifié."
                )

            montant_destination = convertir_cents(
                montant_source_cents, source.devise, destination.devise
            )
            if montant_destination <= 0:
                raise ErreurBancaire(
                    "Le montant converti serait de zéro dans la devise de "
                    "destination. Augmente le montant ou tape « annuler »."
                )

            apres_destination = destination.solde_cents + montant_destination
            groupe = uuid.uuid4().hex
            taux = (
                str(TAUX_CAD_POUR_USD)
                if source.devise != destination.devise
                else None
            )

            self.conn.execute(
                "UPDATE comptes SET solde_cents = ? WHERE id = ?",
                (apres_source, source.id),
            )
            self.conn.execute(
                "UPDATE comptes SET solde_cents = ? WHERE id = ?",
                (apres_destination, destination.id),
            )
            operation_source = self._enregistrer_operation(
                source.id, type_sortant, total_source,
                source.solde_cents, apres_source,
                f"{etiquette_sortante} {destination.nom}"
                + (f" (frais {format_money(frais, source.devise)})" if frais else ""),
                source.devise, groupe_operation=groupe,
                contrepartie_nom=destination.nom, taux_conversion=taux,
            )
            operation_destination = self._enregistrer_operation(
                destination.id, type_entrant, montant_destination,
                destination.solde_cents, apres_destination,
                f"{etiquette_entrante} {source.nom}",
                destination.devise, groupe_operation=groupe,
                contrepartie_nom=source.nom, taux_conversion=taux,
            )
        return (
            self._operation_par_id(operation_source),
            self._operation_par_id(operation_destination),
        )

    def historique(self, compte_id: int, limite: int = 50) -> list[Operation]:
        lignes = self.conn.execute(
            """
            SELECT * FROM operations
            WHERE compte_id = ?
            ORDER BY date_operation DESC, id DESC
            LIMIT ?
            """,
            (compte_id, limite),
        ).fetchall()
        return [self._ligne_vers_operation(ligne) for ligne in lignes]

    def enregistrer_simulation_pret(
        self, utilisateur_id: int, simulation: SimulationPret
    ) -> int:
        with self.conn:
            curseur = self.conn.execute(
                """
                INSERT INTO demandes_pret
                    (utilisateur_id, montant_cents, taux_annuel_pourcent,
                     duree_mois, mensualite_cents, interet_total_cents,
                     total_cents, date_simulation)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    utilisateur_id,
                    simulation.principal_cents,
                    str(simulation.taux_annuel_pourcent),
                    simulation.duree_mois,
                    simulation.mensualite_cents,
                    simulation.interet_total_cents,
                    simulation.total_cents,
                    date.today().isoformat(),
                ),
            )
        return curseur.lastrowid


# ---------------------------------------------------------------------------
# Interface interactive
# ---------------------------------------------------------------------------

def _mot_de_passe_console(prompt: str) -> str:
    """Masque le mot de passe sur un vrai terminal, sinon lit une ligne."""
    if sys.stdin.isatty():
        try:
            return getpass.getpass(prompt)
        except (EOFError, KeyboardInterrupt):
            raise
        except Exception:
            return input(prompt)
    return input(prompt)


class InterfaceBancaire:
    """Parcours de la personne utilisatrice, étape par étape."""

    def __init__(self, banque: Banque, input_fn=input, output_fn=print, password_fn=None):
        self.banque = banque
        self.input_fn = input_fn
        self.output_fn = output_fn
        self.password_fn = password_fn or _mot_de_passe_console

    # -- primitives de saisie validée ------------------------------------

    def _lire(self, prompt: str) -> str:
        try:
            return self.input_fn(prompt)
        except EOFError:
            raise FinEntrees() from None

    def _verifier_annulation(self, texte: str) -> str:
        if texte.strip().lower() in ANNULER_MOTS:
            raise AnnulationUtilisateur()
        return texte

    def demander_texte(
        self,
        prompt: str,
        *,
        longueur_min: int = 1,
        longueur_max: int = 80,
        exemple: str = "",
        obligatoire: bool = True,
    ) -> str:
        while True:
            brut = self._lire(prompt)
            self._verifier_annulation(brut)
            texte = brut.strip()
            if not texte and not obligatoire:
                return ""
            if len(texte) < longueur_min or len(texte) > longueur_max:
                exemple_texte = f" Exemple : {exemple}" if exemple else ""
                self.output_fn(
                    f"Entrée invalide : entre de {longueur_min} à {longueur_max} "
                    f"caractères (un champ vide ou seulement des espaces ne convient pas)."
                    f"{exemple_texte} Tape « annuler » pour revenir au menu."
                )
                continue
            return texte

    def demander_mot_de_passe(self, prompt: str, *, confirmation: bool = False) -> str:
        while True:
            try:
                brut = self.password_fn(prompt)
            except EOFError:
                raise FinEntrees() from None
            self._verifier_annulation(str(brut))
            if len(str(brut)) < 8:
                self.output_fn(
                    "Mot de passe trop court : il doit avoir au moins 8 caractères. "
                    "Réessaie, ou tape « annuler » pour revenir au menu."
                )
                continue
            if not confirmation:
                return str(brut)
            second = self.password_fn("Confirme le mot de passe : ")
            self._verifier_annulation(str(second))
            if str(second) != str(brut):
                self.output_fn(
                    "Les deux mots de passe ne correspondent pas. "
                    "Écris-les de nouveau, ou tape « annuler »."
                )
                continue
            return str(brut)

    def demander_montant(
        self,
        prompt: str,
        *,
        autoriser_zero: bool = False,
        maximum_cents: int = MONTANT_MAX_CENTS,
    ) -> int:
        while True:
            brut = self._lire(prompt)
            self._verifier_annulation(brut)
            try:
                montant = parse_amount_cents(brut, autoriser_zero=autoriser_zero)
            except ValueError as erreur:
                self.output_fn(f"Montant invalide : {erreur}")
                continue
            if montant > maximum_cents:
                self.output_fn(
                    "Montant trop élevé : la limite pour cette étape est de "
                    f"{format_money(maximum_cents)}. Réessaie avec un montant "
                    "plus petit, ou tape « annuler »."
                )
                continue
            return montant

    def demander_entier(self, prompt: str, minimum: int, maximum: int) -> int:
        while True:
            brut = self._lire(prompt)
            self._verifier_annulation(brut)
            try:
                valeur = int(brut.strip())
            except ValueError:
                self.output_fn(
                    f"Entrée invalide : « {brut.strip()} » n'est pas un nombre entier. "
                    f"Entre un entier de {minimum} à {maximum}, par exemple {minimum}. "
                    "Tape « annuler » pour revenir au menu."
                )
                continue
            if valeur < minimum or valeur > maximum:
                self.output_fn(
                    f"Valeur hors limites : entre {minimum} et {maximum} inclus. "
                    "Tape « annuler » pour revenir au menu."
                )
                continue
            return valeur

    def demander_taux_pourcent(self, prompt: str) -> Decimal:
        while True:
            brut = self._lire(prompt)
            self._verifier_annulation(brut)
            nettoye = brut.strip().replace(" ", "").replace(",", ".")
            try:
                taux = Decimal(nettoye)
                if not taux.is_finite():
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                self.output_fn(
                    f"Taux invalide : « {brut.strip()} » n'est pas un nombre. "
                    "Entre un pourcentage annuel, par exemple 6,5."
                )
                continue
            if taux < 0 or taux > TAUX_PRET_MAX:
                self.output_fn(
                    f"Taux hors limites : il doit être entre 0 et {TAUX_PRET_MAX} %. "
                    "Exemple : 6,5. Tape « annuler » pour revenir au menu."
                )
                continue
            return taux

    def demander_date(self, prompt: str, *, obligatoire: bool = False) -> str | None:
        while True:
            brut = self._lire(prompt)
            self._verifier_annulation(brut)
            texte = brut.strip()
            if not texte and not obligatoire:
                return None
            try:
                return analyser_date(texte)
            except ValueError as erreur:
                self.output_fn(f"Date invalide : {erreur}")

    def demander_choix(self, prompt: str, options: dict[str, str]) -> str:
        for cle, libelle in options.items():
            self.output_fn(f"  {cle}. {libelle}")
        while True:
            brut = self._lire(prompt)
            self._verifier_annulation(brut)
            choix = brut.strip().lower()
            if choix in options:
                return choix
            cles = ", ".join(options)
            self.output_fn(
                f"Choix invalide : « {brut.strip()} ». Choisis parmi : {cles}. "
                "Tape « annuler » pour revenir au menu."
            )

    def confirmer(self, resume: str) -> bool:
        self.output_fn("")
        self.output_fn(resume)
        while True:
            brut = self._lire("Confirmer ? (o/n) : ")
            self._verifier_annulation(brut)
            reponse = brut.strip().lower()
            if reponse in {"o", "oui", "y", "yes"}:
                return True
            if reponse in {"n", "non"}:
                return False
            self.output_fn("Réponds « o » pour confirmer ou « n » pour annuler l'opération.")

    # -- connexion, création de profil et récupération --------------------

    def executer(self) -> None:
        while True:
            self.output_fn("")
            self.output_fn("=" * 52)
            self.output_fn("  MINI-SERVICE BANCAIRE FICTIF")
            self.output_fn("=" * 52)
            try:
                choix = self.demander_choix(
                    "Que veux-tu faire ? ",
                    {
                        "1": "Se connecter",
                        "2": "Créer un profil",
                        "3": "Récupérer mon accès (mot de passe oublié)",
                        "0": "Quitter",
                    },
                )
                if choix == "0":
                    self.output_fn("Au revoir ! Merci d'avoir utilisé la banque de démonstration.")
                    return
                if choix == "1":
                    utilisateur = self._connexion()
                elif choix == "2":
                    self._creer_profil()
                    utilisateur = None
                else:
                    self._recuperer_acces()
                    utilisateur = None
            except AnnulationUtilisateur:
                self.output_fn("Action annulée : retour au menu. Aucune donnée n'a été modifiée.")
                continue

            if utilisateur is not None:
                self._menu_session(utilisateur)

    def _connexion(self) -> Utilisateur | None:
        for tentative in range(1, 4):
            nom_utilisateur = self.demander_texte(
                "Nom d'utilisateur : ", longueur_min=1, longueur_max=20
            )
            mot_de_passe = self.demander_mot_de_passe("Mot de passe : ")
            utilisateur = self.banque.authentifier(nom_utilisateur, mot_de_passe)
            if utilisateur is not None:
                self.output_fn(f"Bienvenue, {utilisateur.nom_affiche} !")
                return utilisateur
            restantes = 3 - tentative
            self.output_fn(
                "Nom d'utilisateur ou mot de passe invalide. "
                + (
                    f"Il te reste {restantes} tentative(s)."
                    if restantes
                    else "Connexion refusée après 3 échecs. "
                    "Tu peux réessayer ou utiliser la récupération d'accès."
                )
            )
        return None

    def _creer_profil(self) -> None:
        self.output_fn("\n--- Création d'un profil fictif ---")
        nom_affiche = self.demander_texte(
            "Nom affiché : ", longueur_min=2, longueur_max=50, exemple="Marie Tremblay"
        )

        while True:
            nom_utilisateur = self.demander_texte(
                "Nom d'utilisateur (3 à 20 caractères) : ",
                longueur_min=3,
                longueur_max=20,
                exemple="marie.tremblay",
            )
            if not USERNAME_RE.match(nom_utilisateur):
                self.output_fn(
                    "Nom d'utilisateur invalide : utilise seulement des lettres, "
                    "chiffres, points, traits d'union et soulignés (pas d'espaces). "
                    "Exemple : marie.tremblay"
                )
                continue
            if self.banque.nom_utilisateur_existe(nom_utilisateur):
                self.output_fn(
                    f"Le nom d'utilisateur « {nom_utilisateur} » est déjà utilisé. "
                    "Choisis-en un autre, ou tape « annuler »."
                )
                continue
            break

        mot_de_passe = self.demander_mot_de_passe(
            "Mot de passe fictif (8 caractères minimum) : ", confirmation=True
        )
        question = self.demander_texte(
            "Question de récupération inventée : ",
            longueur_min=8,
            longueur_max=120,
            exemple="Quelle est ta couleur préférée ?",
        )
        reponse = self.demander_texte(
            "Réponse à la question de récupération : ",
            longueur_min=2,
            longueur_max=80,
        )

        resume = (
            "Résumé du profil à créer :\n"
            f"  Nom affiché : {nom_affiche}\n"
            f"  Nom d'utilisateur : {nom_utilisateur}\n"
            "  (le mot de passe ne sera jamais affiché)"
        )
        if not self.confirmer(resume):
            self.output_fn("Création annulée : aucun profil n'a été enregistré.")
            return

        try:
            self.banque.creer_utilisateur(
                nom_utilisateur, nom_affiche, mot_de_passe, question, reponse
            )
        except ErreurBancaire as erreur:
            self.output_fn(f"Profil non créé : {erreur}")
            return
        self.output_fn(
            f"Profil « {nom_utilisateur} » créé avec succès. Connecte-toi maintenant."
        )

    def _recuperer_acces(self) -> None:
        self.output_fn("\n--- Récupération d'accès fictive ---")
        question = None
        nom_utilisateur = ""
        for _ in range(3):
            nom_utilisateur = self.demander_texte(
                "Nom d'utilisateur du profil à récupérer : ",
                longueur_min=1,
                longueur_max=20,
            )
            question = self.banque.question_recuperation_pour(nom_utilisateur)
            if question is not None:
                break
            self.output_fn(
                "Aucun profil ne porte ce nom d'utilisateur. Vérifie l'orthographe "
                "et réessaie, ou tape « annuler » pour revenir au menu."
            )
        if question is None:
            self.output_fn("Récupération annulée après 3 noms inconnus.")
            return

        self.output_fn(f"Question de récupération : {question}")
        for tentative in range(1, 4):
            reponse = self.demander_texte(
                "Ta réponse : ", longueur_min=1, longueur_max=80
            )
            if self.banque.verifier_reponse_recuperation(nom_utilisateur, reponse):
                break
            restantes = 3 - tentative
            self.output_fn(
                "Réponse incorrecte. "
                + (
                    f"Il te reste {restantes} tentative(s)."
                    if restantes
                    else "Récupération refusée après 3 échecs."
                )
            )
        else:
            return

        nouveau = self.demander_mot_de_passe(
            "Nouveau mot de passe fictif (8 caractères minimum) : ",
            confirmation=True,
        )
        self.banque.changer_mot_de_passe(nom_utilisateur, nouveau)
        self.output_fn(
            "Mot de passe réinitialisé avec succès. Connecte-toi avec le nouveau."
        )

    # -- session connectée -------------------------------------------------

    def _menu_session(self, utilisateur: Utilisateur) -> None:
        while True:
            self.output_fn("")
            self.output_fn(f"--- Session de {utilisateur.nom_affiche} ---")
            try:
                choix = self.demander_choix(
                    "Que veux-tu faire ? ",
                    {
                        "1": "Voir mes comptes et mes soldes",
                        "2": "Ouvrir un compte",
                        "3": "Consulter l'historique d'un compte",
                        "4": "Déposer de l'argent",
                        "5": "Retirer de l'argent",
                        "6": "Payer une facture",
                        "7": "Transférer entre mes comptes",
                        "8": "Simuler un prêt",
                        "9": "Convertir des dollars CAD/USD",
                        "10": "Se déconnecter",
                    },
                )
                if choix == "10":
                    self.output_fn("Session fermée. À bientôt !")
                    return
                actions = {
                    "1": self._voir_comptes,
                    "2": self._ouvrir_compte,
                    "3": self._consulter_historique,
                    "4": self._deposer,
                    "5": self._retirer,
                    "6": self._payer_facture,
                    "7": self._transferer,
                    "8": self._simuler_pret,
                    "9": self._convertir,
                }
                actions[choix](utilisateur)
            except AnnulationUtilisateur:
                self.output_fn(
                    "Opération annulée : retour au menu. "
                    "Aucune donnée confirmée n'a été perdue."
                )
            except ErreurBancaire as erreur:
                self.output_fn(f"Action impossible : {erreur}")

    def _comptes_affichables(self, utilisateur: Utilisateur) -> list[Compte]:
        return self.banque.lister_comptes(utilisateur.id)

    def _afficher_ligne_compte(self, numero: int, compte: Compte) -> None:
        self.output_fn(
            f"  {numero}. {compte.nom} — {compte.etiquette_type} ({compte.devise}) : "
            f"{format_money(compte.solde_cents, compte.devise)}"
        )
        self.output_fn(
            f"     statut : {compte.statut} | limite par opération : "
            f"{format_money(compte.limite_debit_cents, compte.devise)} | "
            f"solde minimal : {format_money(compte.solde_minimum_cents, compte.devise)}"
        )

    def _voir_comptes(self, utilisateur: Utilisateur) -> None:
        comptes = self._comptes_affichables(utilisateur)
        self.output_fn("\nTes comptes :")
        if not comptes:
            self.output_fn("  Aucun compte pour le moment. Choisis « Ouvrir un compte ».")
            return
        for numero, compte in enumerate(comptes, start=1):
            self._afficher_ligne_compte(numero, compte)
        total_cad = sum(c.solde_cents for c in comptes if c.devise == "CAD")
        total_usd = sum(c.solde_cents for c in comptes if c.devise == "USD")
        self.output_fn(
            f"Total CAD : {format_money(total_cad, 'CAD')} | "
            f"Total USD : {format_money(total_usd, 'USD')}"
        )

    def _choisir_compte(
        self,
        utilisateur: Utilisateur,
        *,
        pour_operation: bool = False,
        devise: str | None = None,
        exclure_id: int | None = None,
        contexte: str = "ton compte",
    ) -> Compte | None:
        comptes = [
            c
            for c in self._comptes_affichables(utilisateur)
            if (devise is None or c.devise == devise) and c.id != exclure_id
        ]
        if not comptes:
            precisions = []
            if devise:
                precisions.append(f"en {devise}")
            self.output_fn(
                "Aucun compte disponible ici"
                + (f" ({' '.join(precisions)})" if precisions else "")
                + ". Ouvre d'abord un compte de ce type (menu 2), puis réessaie."
            )
            return None

        self.output_fn(f"\nChoisis {contexte} :")
        for numero, compte in enumerate(comptes, start=1):
            self._afficher_ligne_compte(numero, compte)

        while True:
            brut = self._lire(f"Numéro du compte (1 à {len(comptes)}) : ")
            self._verifier_annulation(brut)
            try:
                numero = int(brut.strip())
            except ValueError:
                self.output_fn(
                    f"Entrée invalide : « {brut.strip()} » n'est pas un numéro. "
                    f"Entre un nombre de 1 à {len(comptes)}, ou tape « annuler »."
                )
                continue
            if numero < 1 or numero > len(comptes):
                self.output_fn(
                    f"Numéro hors limites : choisis entre 1 et {len(comptes)}, "
                    "ou tape « annuler »."
                )
                continue
            compte = comptes[numero - 1]
            break

        if pour_operation and compte.statut != "actif":
            self.output_fn(
                f"Compte bloqué : « {compte.nom} » ne peut pas servir à cette "
                "opération. Son solde et son historique restent consultables."
            )
            return None
        return compte

    def _valider_debit_avec_saisie(
        self, compte: Compte, prompt_montant: str, frais_cents: int = 0
    ) -> tuple[int, int, int, int]:
        """Redemande le montant tant qu'il viole les règles du compte."""
        while True:
            montant = self.demander_montant(prompt_montant)
            try:
                penalite, total, apres = self.banque.calculer_debit(
                    compte, montant, frais_cents
                )
            except ErreurBancaire as erreur:
                self.output_fn(str(erreur))
                continue
            return montant, penalite, total, apres

    def _resume_debit(
        self,
        titre: str,
        compte: Compte,
        montant: int,
        penalite: int,
        apres: int,
        details: str = "",
        frais: int = 0,
    ) -> str:
        lignes = [
            f"{titre} :",
            f"  Compte : {compte.nom} ({compte.devise})",
            f"  Montant demandé : {format_money(montant, compte.devise)}",
        ]
        if penalite:
            lignes.append(
                f"  Pénalité (solde sous le minimum) : "
                f"{format_money(penalite, compte.devise)}"
            )
        if frais:
            lignes.append(
                f"  Frais d'opération : {format_money(frais, compte.devise)}"
            )
        if details:
            lignes.append(f"  {details}")
        lignes.append(f"  Solde actuel : {format_money(compte.solde_cents, compte.devise)}")
        lignes.append(f"  Solde après l'opération : {format_money(apres, compte.devise)}")
        return "\n".join(lignes)

    # -- ouverture et consultation -----------------------------------------

    def _ouvrir_compte(self, utilisateur: Utilisateur) -> None:
        self.output_fn("\n--- Ouverture d'un compte ---")
        type_choisi = self.demander_choix(
            "Type de compte : ",
            {
                "1": "Compte courant (limite 1 000,00 par opération, aucun frais)",
                "2": "Compte épargne (limite 2 000,00, solde minimal 100,00, pénalité 5,00)",
                "3": "Compte étudiant (limite 500,00, aucun frais)",
            },
        )
        type_compte = {"1": "courant", "2": "epargne", "3": "etudiant"}[type_choisi]
        regles = REGLES_COMPTES[type_compte]

        devise_choisie = self.demander_choix(
            "Devise du compte : ", {"1": "Dollars canadiens (CAD)", "2": "Dollars américains (USD)"}
        )
        devise = "CAD" if devise_choisie == "1" else "USD"

        nom_defaut = f"{regles['etiquette']} {devise}"
        while True:
            brut = self._lire(f"Nom du compte [{nom_defaut}] : ")
            self._verifier_annulation(brut)
            nom = brut.strip() or nom_defaut
            if len(nom) > 30:
                self.output_fn("Nom trop long : 30 caractères maximum. Réessaie ou tape « annuler ».")
                continue
            break

        depot = self.demander_montant(
            "Dépôt initial (0 pour ouvrir sans dépôt) : ", autoriser_zero=True
        )
        resume = (
            "Résumé de l'ouverture :\n"
            f"  Nom : {nom}\n"
            f"  Type : {regles['etiquette']}\n"
            f"  Devise : {devise}\n"
            f"  Dépôt initial : {format_money(depot, devise)}\n"
            f"  Limite par opération : {format_money(regles['limite_debit_cents'], devise)}\n"
            f"  Solde minimal : {format_money(regles['solde_minimum_cents'], devise)}"
            + (
                f" | pénalité : {format_money(regles['penalite_cents'], devise)}"
                if regles["penalite_cents"]
                else ""
            )
        )
        if not self.confirmer(resume):
            self.output_fn("Ouverture annulée : aucun compte n'a été créé.")
            return
        compte = self.banque.ouvrir_compte(
            utilisateur.id, nom, type_compte, devise, depot
        )
        self.output_fn(
            f"Compte « {compte.nom} » ouvert avec succès. Solde : "
            f"{format_money(compte.solde_cents, compte.devise)}."
        )

    def _consulter_historique(self, utilisateur: Utilisateur) -> None:
        compte = self._choisir_compte(
            utilisateur, pour_operation=False, contexte="le compte à consulter"
        )
        if compte is None:
            return
        operations = self.banque.historique(compte.id, limite=50)
        self.output_fn(
            f"\nHistorique de « {compte.nom} » (solde actuel : "
            f"{format_money(compte.solde_cents, compte.devise)}) :"
        )
        if not operations:
            self.output_fn("  Aucune opération enregistrée pour ce compte.")
            return
        for operation in reversed(operations):
            etiquette = ETIQUETTES_OPERATIONS.get(
                operation.type_operation, operation.type_operation
            )
            sens = "+" if operation.type_operation in {
                "depot", "virement_entrant", "conversion_entrante"
            } else "-"
            self.output_fn(
                f"  {operation.date_operation} | {etiquette} | "
                f"{operation.description} | "
                f"{sens}{format_money(operation.montant_cents, operation.devise)} | "
                f"solde après : {format_money(operation.solde_apres_cents, operation.devise)}"
            )

    # -- dépôts, retraits et factures ----------------------------------------

    def _deposer(self, utilisateur: Utilisateur) -> None:
        compte = self._choisir_compte(
            utilisateur, pour_operation=True, contexte="le compte à créditer"
        )
        if compte is None:
            return
        montant = self.demander_montant("Montant à déposer : ")
        apres = compte.solde_cents + montant
        resume = (
            "Résumé du dépôt :\n"
            f"  Compte : {compte.nom} ({compte.devise})\n"
            f"  Montant déposé : {format_money(montant, compte.devise)}\n"
            f"  Solde actuel : {format_money(compte.solde_cents, compte.devise)}\n"
            f"  Solde après le dépôt : {format_money(apres, compte.devise)}"
        )
        if not self.confirmer(resume):
            self.output_fn("Dépôt annulé : aucun montant n'a été ajouté.")
            return
        operation = self.banque.deposer(compte.id, montant, utilisateur.id)
        self.output_fn(
            f"Dépôt réussi. Nouveau solde : "
            f"{format_money(operation.solde_apres_cents, compte.devise)}."
        )

    def _retirer(self, utilisateur: Utilisateur) -> None:
        compte = self._choisir_compte(
            utilisateur, pour_operation=True, contexte="le compte à débiter"
        )
        if compte is None:
            return
        montant, penalite, _total, apres = self._valider_debit_avec_saisie(
            compte, "Montant à retirer : "
        )
        resume = self._resume_debit("Résumé du retrait", compte, montant, penalite, apres)
        if not self.confirmer(resume):
            self.output_fn("Retrait annulé : le solde est inchangé.")
            return
        operation = self.banque.retirer(compte.id, montant, utilisateur.id)
        self.output_fn(
            f"Retrait réussi. Nouveau solde : "
            f"{format_money(operation.solde_apres_cents, compte.devise)}."
        )

    def _payer_facture(self, utilisateur: Utilisateur) -> None:
        compte = self._choisir_compte(
            utilisateur, pour_operation=True, contexte="le compte à débiter"
        )
        if compte is None:
            return
        beneficiaire = self.demander_texte(
            "Bénéficiaire de la facture (ex. Hydro-Québec) : ",
            longueur_min=1,
            longueur_max=50,
        )
        while True:
            brut = self._lire("Référence de la facture (vide si aucune) : ")
            self._verifier_annulation(brut)
            reference = brut.strip()
            if len(reference) > 30:
                self.output_fn("Référence trop longue : 30 caractères maximum. Réessaie ou tape « annuler ».")
                continue
            break
        date_echeance = self.demander_date(
            "Date d'échéance de la facture (AAAA-MM-JJ, vide = aucune) : "
        )
        montant, penalite, _total, apres = self._valider_debit_avec_saisie(
            compte, "Montant de la facture : ", compte.frais_operation_cents
        )
        details = f"Bénéficiaire : {beneficiaire}"
        if reference:
            details += f" | Référence : {reference}"
        if date_echeance:
            details += f" | Échéance : {date_echeance}"
        resume = self._resume_debit(
            "Résumé du paiement de facture", compte, montant, penalite, apres,
            details, frais=compte.frais_operation_cents,
        )
        if not self.confirmer(resume):
            self.output_fn("Paiement annulé : le solde est inchangé.")
            return
        operation = self.banque.payer_facture(
            compte.id, montant, beneficiaire, reference, utilisateur.id,
            date_echeance,
        )
        self.output_fn(
            f"Facture payée avec succès. Nouveau solde : "
            f"{format_money(operation.solde_apres_cents, compte.devise)}."
        )

    # -- virements et conversions ---------------------------------------------

    def _transferer(self, utilisateur: Utilisateur) -> None:
        source = self._choisir_compte(
            utilisateur, pour_operation=True, contexte="le compte source"
        )
        if source is None:
            return
        destination = self._choisir_compte(
            utilisateur,
            pour_operation=True,
            exclure_id=source.id,
            contexte="le compte de destination",
        )
        if destination is None:
            return

        montant, penalite, _total, apres_source = self._valider_debit_avec_saisie(
            source, f"Montant à transférer (en {source.devise}) : ",
            source.frais_operation_cents,
        )
        montant_dest = convertir_cents(montant, source.devise, destination.devise)
        apres_dest = destination.solde_cents + montant_dest

        lignes = [
            "Résumé du virement :",
            f"  Source : {source.nom} ({source.devise}) — {format_money(montant, source.devise)}",
            f"  Destination : {destination.nom} ({destination.devise}) — "
            f"{format_money(montant_dest, destination.devise)} reçu",
        ]
        if source.devise != destination.devise:
            lignes.append(
                f"  Taux utilisé : 1 USD = {TAUX_CAD_POUR_USD} CAD "
                "(frais de conversion : aucun)"
            )
        if penalite:
            lignes.append(
                f"  Pénalité sur la source : {format_money(penalite, source.devise)}"
            )
        lignes.append(
            f"  Frais d'opération : {format_money(source.frais_operation_cents, source.devise)}"
        )
        lignes.append(
            f"  Solde source après : {format_money(apres_source, source.devise)}"
        )
        lignes.append(
            f"  Solde destination après : {format_money(apres_dest, destination.devise)}"
        )
        if not self.confirmer("\n".join(lignes)):
            self.output_fn("Virement annulé : aucun solde n'a été modifié.")
            return

        op_source, op_dest = self.banque.transferer(
            source.id, destination.id, montant, utilisateur.id
        )
        self.output_fn(
            "Virement réussi. "
            f"Source : {format_money(op_source.solde_apres_cents, source.devise)} | "
            f"Destination : {format_money(op_dest.solde_apres_cents, destination.devise)}."
        )

    def _convertir(self, utilisateur: Utilisateur) -> None:
        self.output_fn(
            f"\nTaux fixe de l'équipe : 1 USD = {TAUX_CAD_POUR_USD} CAD."
        )
        mode = self.demander_choix(
            "Que veux-tu faire ? ",
            {
                "1": "Simuler une conversion seulement",
                "2": "Effectuer une conversion entre deux de mes comptes",
            },
        )
        sens = self.demander_choix(
            "Sens de la conversion : ",
            {"1": "CAD → USD", "2": "USD → CAD"},
        )
        if sens == "1":
            devise_source, devise_dest = "CAD", "USD"
        else:
            devise_source, devise_dest = "USD", "CAD"

        montant = self.demander_montant(f"Montant à convertir (en {devise_source}) : ")
        converti = convertir_cents(montant, devise_source, devise_dest)
        self.output_fn(
            f"Résultat : {format_money(montant, devise_source)} = "
            f"{format_money(converti, devise_dest)} "
            f"(taux : 1 USD = {TAUX_CAD_POUR_USD} CAD)."
        )
        if mode == "1":
            self.output_fn("Simulation seulement : aucun solde n'a été modifié.")
            return

        source = self._choisir_compte(
            utilisateur,
            pour_operation=True,
            devise=devise_source,
            contexte=f"le compte source en {devise_source}",
        )
        if source is None:
            return
        destination = self._choisir_compte(
            utilisateur,
            pour_operation=True,
            devise=devise_dest,
            exclure_id=source.id,
            contexte=f"le compte de destination en {devise_dest}",
        )
        if destination is None:
            return

        _penalite, _total, apres_source = self.banque.calculer_debit(source, montant)
        apres_dest = destination.solde_cents + converti
        resume = (
            "Résumé de la conversion entre comptes :\n"
            f"  Source : {source.nom} — débite {format_money(montant, devise_source)}\n"
            f"  Destination : {destination.nom} — reçoit {format_money(converti, devise_dest)}\n"
            f"  Solde source après : {format_money(apres_source, devise_source)}\n"
            f"  Solde destination après : {format_money(apres_dest, devise_dest)}"
        )
        if not self.confirmer(resume):
            self.output_fn("Conversion annulée : aucun solde n'a été modifié.")
            return
        op_source, op_dest = self.banque.transferer(
            source.id,
            destination.id,
            montant,
            utilisateur.id,
            type_sortant="conversion_sortante",
            type_entrant="conversion_entrante",
            etiquette_sortante="Conversion vers",
            etiquette_entrante="Conversion reçue de",
        )
        self.output_fn(
            "Conversion effectuée. "
            f"Source : {format_money(op_source.solde_apres_cents, devise_source)} | "
            f"Destination : {format_money(op_dest.solde_apres_cents, devise_dest)}."
        )

    # -- prêt (simulation) -------------------------------------------------------

    def _simuler_pret(self, utilisateur: Utilisateur) -> None:
        self.output_fn("\n--- Simulateur de prêt (simulation seulement) ---")
        principal = self.demander_montant(
            "Montant du prêt à simuler (en CAD, maximum 50 000,00) : ",
            maximum_cents=PRET_MAX_CENTS,
        )
        taux = self.demander_taux_pourcent("Taux annuel en % (0 à 30) : ")
        duree = self.demander_entier("Durée en mois (6 à 120, ex. 24) : ", 6, 120)

        try:
            simulation = calculer_pret(principal, taux, duree)
        except ErreurBancaire as erreur:
            self.output_fn(f"Simulation impossible : {erreur}")
            return

        self.output_fn(
            f"Prêt simulé : {format_money(principal, 'CAD')} à {taux} % par année "
            f"sur {duree} mois."
        )
        self.output_fn(f"Mensualité prévue : {format_money(simulation.mensualite_cents, 'CAD')}")
        self.output_fn(f"Intérêts totaux prévus : {format_money(simulation.interet_total_cents, 'CAD')}")
        self.output_fn(f"Total des remboursements : {format_money(simulation.total_cents, 'CAD')}")
        self.output_fn("Premières échéances (mois | intérêts | capital | paiement | solde) :")
        for echeance in simulation.echeancier[:6]:
            self.output_fn(
                f"  {echeance.mois} | {format_money(echeance.interet_cents, 'CAD')} | "
                f"{format_money(echeance.capital_cents, 'CAD')} | "
                f"{format_money(echeance.paiement_cents, 'CAD')} | "
                f"{format_money(echeance.solde_apres_cents, 'CAD')}"
            )
        derniere = simulation.echeancier[-1]
        self.output_fn(
            f"Dernière échéance (mois {derniere.mois}) : paiement "
            f"{format_money(derniere.paiement_cents, 'CAD')}, solde final "
            f"{format_money(derniere.solde_apres_cents, 'CAD')}."
        )

        if self.confirmer("Enregistrer cette simulation dans ton profil ? (Aucun montant ne sera déposé au compte.)"):
            self.banque.enregistrer_simulation_pret(utilisateur.id, simulation)
            self.output_fn("Simulation enregistrée.")
        else:
            self.output_fn("Simulation non enregistrée.")


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Mini-service bancaire fictif et interactif (démonstration)."
    )
    parser.add_argument(
        "--db",
        default=str(Path(__file__).with_name("banque.db")),
        help="Chemin du fichier SQLite (défaut : banque.db à côté du programme).",
    )
    arguments = parser.parse_args(argv)

    base_existait = Path(arguments.db).exists()
    banque = Banque(arguments.db)
    if not base_existait:
        print("Nouvelle base créée avec le profil fictif de démonstration :")
        print("  utilisateur : demo    mot de passe : demo1234")
        print("  récupération : « Quelle est ta couleur préférée ? » -> bleu")
    interface = InterfaceBancaire(banque)
    try:
        interface.executer()
    except (KeyboardInterrupt, FinEntrees):
        print(
            "\nProgramme interrompu. Aucune opération en cours "
            "n'a été enregistrée."
        )
    finally:
        banque.fermer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())




