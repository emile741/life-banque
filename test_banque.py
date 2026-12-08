# -*- coding: utf-8 -*-
"""Tests automatiques du mini-service bancaire (données fictives)."""

import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import mini_service_bancaire as banque_module
from mini_service_bancaire import (
    Banque,
    ErreurBancaire,
    InterfaceBancaire,
    calculer_pret,
    convertir_cents,
    format_money,
    parse_amount_cents,
)


class EntreesSequence:
    """input_fn de test : fournit les réponses dans l'ordre, puis EOF."""

    def __init__(self, valeurs):
        self._iter = iter(valeurs)

    def __call__(self, prompt=""):
        try:
            return next(self._iter)
        except StopIteration:
            raise EOFError from None


class TestUtilitaires(unittest.TestCase):
    def test_format_et_analyse_montants(self):
        self.assertEqual(format_money(123456, "CAD"), "1 234,56 CAD")
        self.assertEqual(parse_amount_cents("25,50"), 2550)
        self.assertEqual(parse_amount_cents(" 1 234,56 $ "), 123456)
        self.assertEqual(parse_amount_cents("100 CAD"), 10000)
        self.assertEqual(parse_amount_cents("0", autoriser_zero=True), 0)

    def test_montants_invalides(self):
        for texte in ["", "   ", "abc", "-5", "0", "12,345", "1.2.3"]:
            with self.subTest(texte=texte):
                with self.assertRaises(ValueError):
                    parse_amount_cents(texte)

    def test_conversion_taux_fixe(self):
        # 100,00 USD -> 136,00 CAD ; 100,00 CAD -> 73,53 USD
        self.assertEqual(convertir_cents(10_000, "USD", "CAD"), 13_600)
        self.assertEqual(convertir_cents(10_000, "CAD", "USD"), 7_353)
        with self.assertRaises(ErreurBancaire):
            convertir_cents(1_000, "EUR", "CAD")

    def test_pret(self):
        simulation = calculer_pret(1_200_000, Decimal("12"), 12)
        self.assertEqual(simulation.mensualite_cents, 106_619)
        self.assertEqual(simulation.interet_total_cents, 79_423)
        self.assertEqual(simulation.total_cents, 12_794_23)
        self.assertEqual(simulation.echeancier[-1].solde_apres_cents, 0)

        sans_interet = calculer_pret(120_000, Decimal("0"), 12)
        self.assertEqual(sans_interet.mensualite_cents, 10_000)
        self.assertEqual(sans_interet.interet_total_cents, 0)

    def test_pret_invalide(self):
        with self.assertRaises(ErreurBancaire):
            calculer_pret(0, Decimal("5"), 12)
        with self.assertRaises(ErreurBancaire):
            calculer_pret(100_000, Decimal("31"), 12)
        with self.assertRaises(ErreurBancaire):
            calculer_pret(100_000, Decimal("5"), 3)


class TestBanque(unittest.TestCase):
    def setUp(self):
        self.repertoire = tempfile.TemporaryDirectory()
        self.db_path = Path(self.repertoire.name) / "test.db"
        self.banque = Banque(self.db_path)
        self.utilisateur = self.banque.authentifier("demo", "demo1234")
        self.assertIsNotNone(self.utilisateur)

    def tearDown(self):
        self.banque.fermer()
        self.repertoire.cleanup()

    def compte(self, nom):
        return next(
            c for c in self.banque.lister_comptes(self.utilisateur.id) if c.nom == nom
        )

    def test_connexion_et_doublon(self):
        self.assertIsNone(self.banque.authentifier("demo", "mauvais-mot-de-passe"))
        self.assertIsNone(self.banque.authentifier("inconnu", "demo1234"))
        with self.assertRaises(ErreurBancaire):
            self.banque.creer_utilisateur(
                "DEMO", "Autre", "autre12345", "Quelle est ta couleur ?", "rouge"
            )

    def test_connexion_par_numero_de_carte(self):
        # Même connexion que la première page d'une application bancaire.
        utilisateur = self.banque.authentifier_par_carte(
            "4556 1234 5678 9010", "demo1234"
        )
        self.assertIsNotNone(utilisateur)
        self.assertEqual(utilisateur.numero_carte, "4556123456789010")
        self.assertIsNone(
            self.banque.authentifier_par_carte("4556 1234 5678 9010", "mauvais12345")
        )
        self.assertIsNone(
            self.banque.authentifier_par_carte("1234", "demo1234")
        )
        self.assertEqual(
            banque_module.formater_numero_carte("4556123456789010"),
            "4556 1234 5678 9010",
        )
        self.assertEqual(
            banque_module.masquer_numero_carte("4556123456789010"),
            "•••• •••• •••• 9010",
        )

    def test_recuperation_acces(self):
        self.assertFalse(
            self.banque.verifier_reponse_recuperation("demo", "rouge")
        )
        self.assertTrue(
            self.banque.verifier_reponse_recuperation("demo", "  BLEU ")
        )
        self.banque.changer_mot_de_passe("demo", "nouveau12345")
        self.assertIsNone(self.banque.authentifier("demo", "demo1234"))
        self.assertIsNotNone(self.banque.authentifier("demo", "nouveau12345"))

    def test_depot_compte_bloque_refuse_sans_enregistrer(self):
        bloque = self.compte("Ancien compte étudiant")
        avant = len(self.banque.historique(bloque.id))
        with self.assertRaises(ErreurBancaire):
            self.banque.deposer(bloque.id, 1_000, self.utilisateur.id)
        apres = self.compte("Ancien compte étudiant")
        self.assertEqual(apres.solde_cents, bloque.solde_cents)
        self.assertEqual(len(self.banque.historique(bloque.id)), avant)

    def test_retrait_sans_fonds_refuse_sans_enregistrer(self):
        compte = self.banque.ouvrir_compte(
            self.utilisateur.id, "Petit compte", "etudiant", "CAD", 1_000
        )
        avant = len(self.banque.historique(compte.id))
        with self.assertRaises(ErreurBancaire):
            self.banque.retirer(compte.id, 2_000, self.utilisateur.id)
        self.assertEqual(
            self.compte("Petit compte").solde_cents, 1_000
        )
        self.assertEqual(len(self.banque.historique(compte.id)), avant)

    def test_penalite_solde_minimal_epargne(self):
        compte = self.banque.ouvrir_compte(
            self.utilisateur.id, "Épargne test", "epargne", "CAD", 15_000
        )
        operation = self.banque.retirer(
            compte.id, 10_000, self.utilisateur.id
        )
        # Retrait de 100,00 + pénalité de 5,00 : solde final de 45,00.
        self.assertEqual(operation.montant_cents, 10_500)
        self.assertEqual(operation.solde_apres_cents, 4_500)
        self.assertEqual(self.compte("Épargne test").solde_cents, 4_500)

    def test_virement_convertit_et_lie_les_operations(self):
        source = self.compte("Compte USD")
        destination = self.compte("Compte principal")
        op_source, op_destination = self.banque.transferer(
            source.id, destination.id, 10_000, self.utilisateur.id
        )
        self.assertEqual(op_source.montant_cents, 10_100)  # 100,00 + 1,00 de frais
        self.assertEqual(op_destination.montant_cents, 13_600)
        self.assertEqual(op_source.groupe_operation, op_destination.groupe_operation)
        self.assertEqual(self.compte("Compte USD").solde_cents, 31_900)
        self.assertEqual(self.compte("Compte principal").solde_cents, 138_600)

    def test_virement_vers_compte_bloque_est_atomique(self):
        source = self.compte("Compte USD")
        bloque = self.compte("Ancien compte étudiant")
        solde_source_avant = source.solde_cents
        solde_bloque_avant = bloque.solde_cents
        with self.assertRaises(ErreurBancaire):
            self.banque.transferer(
                source.id, bloque.id, 1_000, self.utilisateur.id
            )
        self.assertEqual(self.compte("Compte USD").solde_cents, solde_source_avant)
        self.assertEqual(
            self.compte("Ancien compte étudiant").solde_cents, solde_bloque_avant
        )

    def test_facture_sans_fonds_refusee(self):
        compte = self.banque.ouvrir_compte(
            self.utilisateur.id, "Petit compte 2", "courant", "CAD", 500
        )
        with self.assertRaises(ErreurBancaire):
            self.banque.payer_facture(
                compte.id, 600, "Fournisseur fictif", "", self.utilisateur.id
            )
        self.assertEqual(self.compte("Petit compte 2").solde_cents, 500)

    def test_frais_operation_facture_et_virement(self):
        compte = self.compte("Compte principal")
        avant = compte.solde_cents
        operation = self.banque.payer_facture(
            compte.id, 2_000, "Fournisseur fictif", "", self.utilisateur.id
        )
        # 20,00 de facture + 1,00 de frais d'opération.
        self.assertEqual(operation.montant_cents, 2_100)
        self.assertEqual(
            self.compte("Compte principal").solde_cents, avant - 2_100
        )

    def test_date_echeance_validee_et_enregistree(self):
        for invalide in ["2026-02-30", "15/03/2026", "2020-01-01", ""]:
            with self.subTest(date=invalide):
                with self.assertRaises(ValueError):
                    banque_module.analyser_date(invalide)
        futur = (date.today() + timedelta(days=30)).isoformat()
        self.assertEqual(banque_module.analyser_date(futur), futur)
        compte = self.compte("Compte principal")
        operation = self.banque.payer_facture(
            compte.id, 1_000, "Fournisseur fictif", "F-1", self.utilisateur.id, futur
        )
        self.assertEqual(operation.date_echeance, futur)
        with self.assertRaises(ValueError):
            self.banque.payer_facture(
                compte.id, 1_000, "Fournisseur", "", self.utilisateur.id, "2026-02-30"
            )


class TestInterface(unittest.TestCase):
    def setUp(self):
        self.repertoire = tempfile.TemporaryDirectory()
        self.db_path = Path(self.repertoire.name) / "test.db"
        self.banque = Banque(self.db_path)

    def tearDown(self):
        self.banque.fermer()
        self.repertoire.cleanup()

    def _interface(self, entrees):
        sorties = []
        sequence = EntreesSequence(entrees)
        interface = InterfaceBancaire(
            self.banque,
            input_fn=sequence,
            output_fn=sorties.append,
            password_fn=sequence,
        )
        return interface, sorties

    def test_montants_invalides_puis_depot_valide(self):
        interface, sorties = self._interface(
            [
                "1",              # se connecter
                "demo",
                "demo1234",
                "4",              # déposer
                "1",              # compte principal
                "",               # vide -> redemandé
                "abc",            # texte -> redemandé
                "10,00",          # montant valide
                "o",              # confirme
                "10",             # se déconnecter
                "0",              # quitter
            ]
        )
        interface.executer()
        texte = "\n".join(sorties)
        self.assertIn("Montant invalide", texte)
        self.assertIn("Dépôt réussi", texte)
        compte = next(
            c
            for c in self.banque.lister_comptes(1)
            if c.nom == "Compte principal"
        )
        self.assertEqual(compte.solde_cents, 126_000)

    def test_annulation_d_un_retrait_ne_modifie_rien(self):
        interface, sorties = self._interface(
            [
                "1", "demo", "demo1234",
                "5",              # retirer
                "1",              # compte principal
                "annuler",        # annule à l'étape du montant
                "10",             # se déconnecter
                "0",
            ]
        )
        interface.executer()
        self.assertIn("Opération annulée", "\n".join(sorties))
        compte = next(
            c
            for c in self.banque.lister_comptes(1)
            if c.nom == "Compte principal"
        )
        self.assertEqual(compte.solde_cents, 125_000)

    def test_choix_de_menu_invalide_puis_quitter(self):
        interface, sorties = self._interface(["9", "0"])
        interface.executer()
        self.assertIn("Choix invalide", "\n".join(sorties))

    def test_demander_montant_redemande_apres_erreur(self):
        interface, _sorties = self._interface(["", "  ", "abc", "-4", "2,50"])
        self.assertEqual(interface.demander_montant("Montant : "), 250)


if __name__ == "__main__":
    unittest.main()
