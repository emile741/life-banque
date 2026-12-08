#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Serveur de la version mobile / iOS du mini-service bancaire fictif.

La version téléphone est une application web (compatible iPhone via
Safari) servie par ce petit serveur Python, sans dépendance externe.
Elle réutilise le même moteur bancaire et la même base SQLite que le
programme en console : une seule source de vérité pour les règles.

Lancement (sur l'ordinateur, sur le même réseau Wi-Fi que le téléphone) :

    python3 serveur_mobile.py --host 0.0.0.0 --port 8000

Puis, sur l'iPhone : ouvrir l'adresse affichée dans Safari, puis
Partager → « Sur l'écran d'accueil » pour l'installer comme une appli.

Attention : démonstration fictive en HTTP local. Ne pas exposer ce
serveur sur Internet et n'y saisir aucune donnée réelle.
"""

from __future__ import annotations

import argparse
import json
import secrets
import socket
import threading
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mini_service_bancaire import (
    TAUX_CAD_POUR_USD,
    Banque,
    ErreurBancaire,
    analyser_date,
    calculer_pret,
    convertir_cents,
    formater_numero_carte,
    masquer_numero_carte,
    parse_amount_cents,
)

BASE_DIR = Path(__file__).resolve().parent
DOSSIER_MOBILE = BASE_DIR / "mobile"

# Un seul accès à la base à la fois : suffisant et sûr pour une démo.
VERROU = threading.RLock()
SESSIONS: dict[str, int] = {}  # jeton -> id d'utilisateur

FICHIERS_STATIQUES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/logo.png": ("logo.png", "image/png"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}


class ErreurAPI(Exception):
    def __init__(self, statut: int, message: str):
        super().__init__(message)
        self.statut = statut
        self.message = message


def compte_en_dict(compte) -> dict:
    return {
        "id": compte.id,
        "nom": compte.nom,
        "typeCompte": compte.type_compte,
        "etiquetteType": compte.etiquette_type,
        "devise": compte.devise,
        "soldeCents": compte.solde_cents,
        "limiteDebitCents": compte.limite_debit_cents,
        "soldeMinimumCents": compte.solde_minimum_cents,
        "penaliteCents": compte.penalite_cents,
        "fraisOperationCents": compte.frais_operation_cents,
        "statut": compte.statut,
    }


def utilisateur_en_dict(utilisateur) -> dict:
    donnees = {
        "id": utilisateur.id,
        "nomUtilisateur": utilisateur.nom_utilisateur,
        "nomAffiche": utilisateur.nom_affiche,
    }
    if getattr(utilisateur, "numero_carte", None):
        donnees["numeroCarte"] = formater_numero_carte(utilisateur.numero_carte)
        donnees["numeroCarteMasque"] = masquer_numero_carte(utilisateur.numero_carte)
    return donnees


def operation_en_dict(operation) -> dict:
    return {
        "id": operation.id,
        "compteId": operation.compte_id,
        "type": operation.type_operation,
        "montantCents": operation.montant_cents,
        "soldeApresCents": operation.solde_apres_cents,
        "description": operation.description,
        "devise": operation.devise,
        "date": operation.date_operation,
    }


class Gestionnaire(BaseHTTPRequestHandler):
    # --------------------------------------------------------------
    # Utilitaires
    # --------------------------------------------------------------

    def log_message(self, format, *args):  # silence pendant la démo
        pass

    def envoyer_json(self, statut: int, donnees: dict) -> None:
        contenu = json.dumps(donnees, ensure_ascii=False).encode("utf-8")
        self.send_response(statut)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(contenu)

    def lire_corps_json(self) -> dict:
        longueur = int(self.headers.get("Content-Length") or 0)
        if longueur <= 0:
            return {}
        brut = self.rfile.read(longueur)
        try:
            donnees = json.loads(brut.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ErreurAPI(400, "Message invalide : le format envoyé n'est pas compris.")
        if not isinstance(donnees, dict):
            raise ErreurAPI(400, "Message invalide : un objet JSON est attendu.")
        return donnees

    def jeton(self) -> str | None:
        entete = self.headers.get("Authorization") or ""
        if entete.lower().startswith("bearer "):
            return entete[7:].strip()
        return None

    def utilisateur_id_connecte(self) -> int:
        jeton = self.jeton()
        if not jeton or jeton not in SESSIONS:
            raise ErreurAPI(401, "Session expirée ou non connectée. Reconnecte-toi.")
        return SESSIONS[jeton]

    @staticmethod
    def champ_requis(corps: dict, nom: str) -> str:
        valeur = corps.get(nom)
        if valeur is None or str(valeur).strip() == "":
            raise ErreurAPI(400, f"Champ manquant : « {nom} » est requis.")
        return str(valeur).strip()

    @staticmethod
    def montant_depuis(corps: dict, champ: str = "amount", autoriser_zero: bool = False) -> int:
        if champ not in corps or str(corps.get(champ, "")).strip() == "":
            raise ErreurAPI(400, "Le montant est vide. Exemple : 25,50")
        try:
            return parse_amount_cents(str(corps[champ]), autoriser_zero=autoriser_zero)
        except ValueError as erreur:
            raise ErreurAPI(400, str(erreur)) from None

    @staticmethod
    def entier_depuis(corps: dict, champ: str) -> int:
        valeur = corps.get(champ)
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            raise ErreurAPI(400, f"Le champ « {champ} » doit être un nombre entier.")
        return valeur

    def avec_banque(self, fonction):
        """Ouvre la base, exécute l'opération, puis la referme."""
        with VERROU:
            banque = Banque(self.server.db_path)
            try:
                return fonction(banque)
            finally:
                banque.fermer()

    # --------------------------------------------------------------
    # Requêtes GET
    # --------------------------------------------------------------

    def do_GET(self):
        chemin = urlparse(self.path).path
        try:
            if chemin == "/api/health":
                self.envoyer_json(200, {"ok": True})
                return
            if chemin == "/api/accounts":
                self.envoyer_json(200, self._lister_comptes())
                return
            if chemin.startswith("/api/accounts/") and chemin.endswith("/history"):
                self.envoyer_json(200, self._historique(chemin))
                return
            if chemin in FICHIERS_STATIQUES:
                self._servir_statique(chemin)
                return
            self.envoyer_json(404, {"error": "Page ou adresse introuvable."})
        except ErreurAPI as erreur:
            self.envoyer_json(erreur.statut, {"error": erreur.message})
        except ErreurBancaire as erreur:
            self.envoyer_json(400, {"error": str(erreur)})
        except Exception as erreur:  # ne jamais planter l'écran du téléphone
            self.envoyer_json(500, {"error": f"Erreur interne : {erreur}"})

    def _servir_statique(self, chemin: str) -> None:
        nom, type_contenu = FICHIERS_STATIQUES[chemin]
        fichier = DOSSIER_MOBILE / nom
        if not fichier.is_file():
            self.envoyer_json(404, {"error": "Fichier de l'application introuvable."})
            return
        contenu = fichier.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(contenu)

    def _lister_comptes(self) -> dict:
        utilisateur_id = self.utilisateur_id_connecte()

        def action(banque: Banque):
            comptes = banque.lister_comptes(utilisateur_id)
            utilisateur = banque.utilisateur_par_id(utilisateur_id)
            donnees = {"comptes": [compte_en_dict(c) for c in comptes]}
            if utilisateur is not None:
                donnees["utilisateur"] = utilisateur_en_dict(utilisateur)
            return donnees

        return self.avec_banque(action)

    def _historique(self, chemin: str) -> dict:
        utilisateur_id = self.utilisateur_id_connecte()
        morceaux = chemin.split("/")
        # /api/accounts/{id}/history
        try:
            compte_id = int(morceaux[3])
        except (IndexError, ValueError):
            raise ErreurAPI(400, "Numéro de compte invalide dans l'adresse.")
        requete = parse_qs(urlparse(self.path).query)
        try:
            limite = int(requete.get("limit", ["50"])[0])
        except ValueError:
            limite = 50
        limite = max(1, min(limite, 200))

        def action(banque: Banque):
            comptes = banque.lister_comptes(utilisateur_id)
            if compte_id not in {c.id for c in comptes}:
                raise ErreurAPI(404, "Compte introuvable dans ton profil.")
            operations = banque.historique(compte_id, limite=limite)
            return {"operations": [operation_en_dict(o) for o in operations]}

        return self.avec_banque(action)

    # --------------------------------------------------------------
    # Requêtes POST
    # --------------------------------------------------------------

    def do_POST(self):
        chemin = urlparse(self.path).path
        try:
            routes = {
                "/api/login": self._connecter,
                "/api/logout": self._deconnecter,
                "/api/create-profile": self._creer_profil,
                "/api/recover/question": self._question_recuperation,
                "/api/recover/reset": self._reinitialiser,
                "/api/accounts": self._ouvrir_compte,
                "/api/deposit": self._deposer,
                "/api/withdraw": self._retirer,
                "/api/pay-bill": self._payer_facture,
                "/api/transfer": self._transferer,
                "/api/loan/calculate": self._calculer_pret,
                "/api/loan/save": self._enregistrer_pret,
                "/api/convert": self._convertir,
            }
            if chemin not in routes:
                self.envoyer_json(404, {"error": "Adresse introuvable."})
                return
            statut, donnees = routes[chemin]()
            self.envoyer_json(statut, donnees)
        except ErreurAPI as erreur:
            self.envoyer_json(erreur.statut, {"error": erreur.message})
        except ErreurBancaire as erreur:
            self.envoyer_json(400, {"error": str(erreur)})
        except Exception as erreur:
            self.envoyer_json(500, {"error": f"Erreur interne : {erreur}"})

    # -- session ---------------------------------------------------

    def _connecter(self):
        corps = self.lire_corps_json()
        # Première page d'une vraie app bancaire : numéro de carte + mot
        # de passe. Le nom d'utilisateur reste accepté en dépannage.
        numero_carte = str(corps.get("cardNumber") or "").strip()
        nom = str(corps.get("username") or "").strip()
        if not numero_carte and not nom:
            raise ErreurAPI(400, "Entre ton numéro de carte bancaire pour te connecter.")
        mot_de_passe = str(corps.get("password") or "")
        if len(mot_de_passe) < 8:
            raise ErreurAPI(400, "Le mot de passe doit avoir au moins 8 caractères.")

        def action(banque: Banque):
            if numero_carte:
                utilisateur = banque.authentifier_par_carte(numero_carte, mot_de_passe)
            else:
                utilisateur = banque.authentifier(nom, mot_de_passe)
            if utilisateur is None:
                raise ErreurAPI(
                    401,
                    "Numéro de carte ou mot de passe invalide. "
                    "Vérifie la saisie ou utilise la récupération d'accès.",
                )
            jeton = secrets.token_urlsafe(32)
            with VERROU:
                SESSIONS[jeton] = utilisateur.id
            comptes = banque.lister_comptes(utilisateur.id)
            return 200, {
                "token": jeton,
                "utilisateur": utilisateur_en_dict(utilisateur),
                "comptes": [compte_en_dict(c) for c in comptes],
            }

        return self.avec_banque(action)

    def _deconnecter(self):
        jeton = self.jeton()
        if jeton:
            with VERROU:
                SESSIONS.pop(jeton, None)
        return 200, {"ok": True}

    def _creer_profil(self):
        corps = self.lire_corps_json()
        donnees = {
            "nom_affiche": self.champ_requis(corps, "displayName"),
            "nom_utilisateur": self.champ_requis(corps, "username"),
            "mot_de_passe": str(corps.get("password") or ""),
            "question": self.champ_requis(corps, "question"),
            "reponse": self.champ_requis(corps, "answer"),
        }

        def action(banque: Banque):
            utilisateur = banque.creer_utilisateur(**donnees)
            return 201, {"utilisateur": utilisateur_en_dict(utilisateur)}

        return self.avec_banque(action)

    def _question_recuperation(self):
        corps = self.lire_corps_json()
        nom = self.champ_requis(corps, "username")

        def action(banque: Banque):
            question = banque.question_recuperation_pour(nom)
            if question is None:
                raise ErreurAPI(404, "Aucun profil ne porte ce nom d'utilisateur.")
            return 200, {"question": question}

        return self.avec_banque(action)

    def _reinitialiser(self):
        corps = self.lire_corps_json()
        nom = self.champ_requis(corps, "username")
        reponse = self.champ_requis(corps, "answer")
        nouveau = str(corps.get("newPassword") or "")
        if len(nouveau) < 8:
            raise ErreurAPI(400, "Le nouveau mot de passe doit avoir au moins 8 caractères.")

        def action(banque: Banque):
            if not banque.verifier_reponse_recuperation(nom, reponse):
                raise ErreurAPI(400, "Réponse de récupération incorrecte. Réessaie.")
            banque.changer_mot_de_passe(nom, nouveau)
            return 200, {"ok": True}

        return self.avec_banque(action)

    # -- comptes et opérations --------------------------------------

    def _reponse_avec_comptes(self, banque: Banque, utilisateur_id: int, message: str, extra=None):
        donnees = {
            "ok": True,
            "message": message,
            "comptes": [
                compte_en_dict(c) for c in banque.lister_comptes(utilisateur_id)
            ],
        }
        if extra:
            donnees.update(extra)
        return 200, donnees

    def _ouvrir_compte(self):
        utilisateur_id = self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        type_compte = self.champ_requis(corps, "typeCompte")
        devise = self.champ_requis(corps, "devise").upper()
        nom = str(corps.get("name") or "").strip()
        depot = 0
        if str(corps.get("initialDeposit") or "").strip() != "":
            depot = self.montant_depuis(corps, "initialDeposit", autoriser_zero=True)

        def action(banque: Banque):
            if not nom:
                etiquette = {
                    "courant": "Compte courant",
                    "epargne": "Compte épargne",
                    "etudiant": "Compte étudiant",
                }.get(type_compte, "Compte")
                nom_effectif = f"{etiquette} {devise}"
            else:
                nom_effectif = nom
            compte = banque.ouvrir_compte(
                utilisateur_id, nom_effectif, type_compte, devise, depot
            )
            return self._reponse_avec_comptes(
                banque,
                utilisateur_id,
                f"Compte « {compte.nom} » ouvert avec succès.",
                {"compte": compte_en_dict(compte)},
            )

        return self.avec_banque(action)

    def _deposer(self):
        utilisateur_id = self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        compte_id = self.entier_depuis(corps, "accountId")
        montant = self.montant_depuis(corps)

        def action(banque: Banque):
            operation = banque.deposer(compte_id, montant, utilisateur_id)
            return self._reponse_avec_comptes(
                banque, utilisateur_id, "Dépôt réussi.",
                {"operation": operation_en_dict(operation)},
            )

        return self.avec_banque(action)

    def _retirer(self):
        utilisateur_id = self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        compte_id = self.entier_depuis(corps, "accountId")
        montant = self.montant_depuis(corps)

        def action(banque: Banque):
            operation = banque.retirer(compte_id, montant, utilisateur_id)
            return self._reponse_avec_comptes(
                banque, utilisateur_id, "Retrait réussi.",
                {"operation": operation_en_dict(operation)},
            )

        return self.avec_banque(action)

    def _payer_facture(self):
        utilisateur_id = self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        compte_id = self.entier_depuis(corps, "accountId")
        montant = self.montant_depuis(corps)
        beneficiaire = self.champ_requis(corps, "payee")
        reference = str(corps.get("reference") or "").strip()
        date_echeance = str(corps.get("dueDate") or "").strip() or None
        if date_echeance:
            try:
                date_echeance = analyser_date(date_echeance)
            except ValueError as erreur:
                raise ErreurAPI(400, str(erreur)) from None

        def action(banque: Banque):
            operation = banque.payer_facture(
                compte_id, montant, beneficiaire, reference, utilisateur_id,
                date_echeance,
            )
            return self._reponse_avec_comptes(
                banque, utilisateur_id, "Facture payée avec succès.",
                {"operation": operation_en_dict(operation)},
            )

        return self.avec_banque(action)

    def _transferer(self):
        utilisateur_id = self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        source_id = self.entier_depuis(corps, "sourceId")
        destination_id = self.entier_depuis(corps, "destinationId")
        montant = self.montant_depuis(corps)

        def action(banque: Banque):
            op_source, op_destination = banque.transferer(
                source_id, destination_id, montant, utilisateur_id
            )
            return self._reponse_avec_comptes(
                banque, utilisateur_id, "Transfert réussi.",
                {
                    "operationSource": operation_en_dict(op_source),
                    "operationDestination": operation_en_dict(op_destination),
                },
            )

        return self.avec_banque(action)

    # -- prêt et conversion -------------------------------------------

    def _lire_parametres_pret(self, corps: dict):
        principal = self.montant_depuis(corps, "principal")
        taux_texte = self.champ_requis(corps, "annualRatePercent")
        try:
            taux = Decimal(taux_texte.replace(" ", "").replace(",", "."))
            if not taux.is_finite():
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            raise ErreurAPI(
                400, "Taux annuel invalide. Entre un pourcentage, par exemple 6,5."
            )
        duree = self.entier_depuis(corps, "months")
        return principal, taux, duree

    @staticmethod
    def _simulation_en_dict(simulation) -> dict:
        return {
            "principalCents": simulation.principal_cents,
            "tauxAnnuelPourcent": str(simulation.taux_annuel_pourcent),
            "dureeMois": simulation.duree_mois,
            "mensualiteCents": simulation.mensualite_cents,
            "interetTotalCents": simulation.interet_total_cents,
            "totalCents": simulation.total_cents,
            "echeancier": [
                {
                    "mois": e.mois,
                    "interetCents": e.interet_cents,
                    "capitalCents": e.capital_cents,
                    "paiementCents": e.paiement_cents,
                    "soldeApresCents": e.solde_apres_cents,
                }
                for e in simulation.echeancier
            ],
        }

    def _calculer_pret(self):
        self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        principal, taux, duree = self._lire_parametres_pret(corps)
        simulation = calculer_pret(principal, taux, duree)
        return 200, {"simulation": self._simulation_en_dict(simulation)}

    def _enregistrer_pret(self):
        utilisateur_id = self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        principal, taux, duree = self._lire_parametres_pret(corps)
        simulation = calculer_pret(principal, taux, duree)

        def action(banque: Banque):
            identifiant = banque.enregistrer_simulation_pret(
                utilisateur_id, simulation
            )
            return 200, {
                "ok": True,
                "id": identifiant,
                "simulation": self._simulation_en_dict(simulation),
            }

        return self.avec_banque(action)

    def _convertir(self):
        self.utilisateur_id_connecte()
        corps = self.lire_corps_json()
        montant = self.montant_depuis(corps)
        devise_source = self.champ_requis(corps, "from").upper()
        devise_destination = self.champ_requis(corps, "to").upper()
        converti = convertir_cents(montant, devise_source, devise_destination)
        return 200, {
            "montantCents": montant,
            "convertiCents": converti,
            "from": devise_source,
            "to": devise_destination,
            "taux": f"1 USD = {TAUX_CAD_POUR_USD} CAD",
        }


def adresse_lan(port: int) -> str | None:
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for info in infos:
            ip = info[4][0]
            if ip and not ip.startswith("127."):
                return f"http://{ip}:{port}"
    except OSError:
        pass
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Version mobile (iPhone/navigateur) du mini-service bancaire fictif."
    )
    parser.add_argument("--host", default="0.0.0.0", help="Adresse d'écoute (défaut : 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Port (défaut : 8000)")
    parser.add_argument(
        "--db",
        default=str(BASE_DIR / "banque.db"),
        help="Chemin de la base SQLite (défaut : banque.db du projet)",
    )
    arguments = parser.parse_args(argv)

    # Crée la base de démonstration au premier lancement, puis la referme :
    # chaque requête en ouvre sa propre ensuite.
    base = Banque(arguments.db)
    base.fermer()

    serveur = ThreadingHTTPServer((arguments.host, arguments.port), Gestionnaire)
    serveur.db_path = arguments.db

    print("Mini-service bancaire — version mobile")
    print(f"  Sur cet ordinateur : http://127.0.0.1:{arguments.port}")
    lan = adresse_lan(arguments.port)
    if lan:
        print(f"  Sur un téléphone iPhone (même Wi-Fi) : {lan}")
    print("  Démo : demo / demo1234 — récupération : bleu")
    print("  Sur iPhone : Safari → adresse ci-dessus → Partager → « Sur l'écran d'accueil »")
    print("  Ctrl+C pour arrêter le serveur.")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.")
    finally:
        serveur.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
