# Estimation du temps de travail par étape — projet individuel

> **Contexte :** j'étais le seul membre de l'équipe pour ce projet.
> Toutes les étapes ci-dessous ont donc été réalisées par une seule
> personne, réparties sur plusieurs séances de travail.
>
> Les durées sont une estimation indicative, construite à partir de la
> taille et de la complexité de chaque partie (on ne code pas
> 2 000 lignes en quelques minutes). Il faut remplacer ces chiffres
> par le temps **réellement** passé si l'enseignant demande un relevé
> exact.

## Répartition estimée (une seule personne)

| # | Étape | Ce qui a été fait | Temps estimé |
| --- | --- | --- | --- |
| 1 | Lecture de la consigne et remue-méninges | Parcours de la personne utilisatrice, liste des opérations, questions ouvertes (taux CAD/USD, types de comptes) | 45 min |
| 2 | Conception | Choix des classes (`Utilisateur`, `Compte`, `Operation`, `Banque`, interface), schéma SQLite, règles par type de compte (limites, solde minimal, pénalité) | 1 h 15 |
| 3 | Moteur bancaire | Création de profils, hachage des mots de passe, connexion, comptes, dépôts/retraits/factures/virements en transactions SQLite, calcul de prêt et conversion de devises | 2 h 30 |
| 4 | Interface console | Menus de connexion et de session, ouverture de compte, consultation des soldes et de l'historique, confirmation avant chaque opération | 2 h 00 |
| 5 | Saisies fiables | Validation des champs vides, montants textuels/négatifs, fonds insuffisants, limites par opération, compte bloqué, carte invalide ; messages d'erreur et nouvelle tentative ; option « annuler » | 2 h 00 |
| 6 | Tests et corrections | Tests unitaires (18 tests), cas limites, vérification qu'une opération refusée ne change ni le solde ni l'historique, ajustements | 1 h 30 |
| 7 | Version mobile téléphone | Petit serveur Python + API, page mobile (connexion, comptes, opérations, historique, prêt, conversion), manifeste installable sur l'écran d'accueil | 2 h 30 |
| 8 | Image Life Banque | Nom de la banque, logo de fleur verte (web et icônes), écran d'accueil avec numéro de carte + mot de passe, carte bancaire du tableau de bord | 1 h 00 |
| 9 | Version iOS native (SwiftUI) | Écrans iPhone : connexion par carte, comptes et historique, opérations, prêt, conversion ; client réseau ; guide Xcode | 2 h 30 |
| 10 | Documentation et livraison | README, guide de démonstration, vérification de l'archive ZIP finale | 45 min |
| | **Total estimé** | | **16 h 45** |

## Travail individuel

| Personne | Rôles dans le projet | Temps réel |
| --- | --- | --- |
| Moi seul | Analyse, conception, moteur bancaire, interfaces (console, mobile, iOS), validations, tests, logo, documentation | ___ h ___ min |

## Remarques

- Seul dans l'équipe, j'ai dû faire toutes les parties : conception,
  code, tests, interface téléphone, logo et documentation.
- Les étapes les plus longues sont celles où le code est le plus gros
  et le plus testé : le moteur bancaire, la version mobile et l'écran
  iOS.
- Les validations et les tests prennent volontairement une place
  importante : la consigne demande que le programme ne plante jamais
  sur une saisie incorrecte.
- Le temps total correspond à un travail individuel réparti sur
  plusieurs séances, pas à une seule séance de quelques minutes.
