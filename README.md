# Mon mini-service bancaire — Défi Python en équipe (projet 11)

Programme interactif en console, entièrement en français, qui simule une
petite banque fictive permettant à des étudiants de gérer leur argent.

## Lancer le programme

```bash
python3 mini_service_bancaire.py
```

Au premier lancement, une base SQLite `banque.db` est créée à côté du
programme, avec un profil de démonstration :

| Champ | Valeur fictive |
| --- | --- |
| Nom d'utilisateur | `demo` |
| Numéro de carte (connexion mobile/iOS) | `4556 1234 5678 9010` |
| Mot de passe | `demo1234` |
| Question de récupération | « Quelle est ta couleur préférée ? » |
| Réponse | `bleu` |

Le profil de démonstration contient déjà quatre comptes (courant CAD,
épargne CAD, courant USD et un ancien compte étudiant **bloqué**, utile
pour tester les refus d'opération).

## Ce que peut faire la personne utilisatrice

1. Créer un profil, se connecter, ou récupérer son accès en répondant à
   une question de récupération inventée (3 tentatives).
2. Ouvrir un compte **courant**, **épargne** ou **étudiant**, en dollars
   canadiens (CAD) ou américains (USD), avec ou sans dépôt initial.
3. Consulter ses soldes et l'historique de chaque compte.
4. Déposer de l'argent, retirer de l'argent, payer une facture (avec
   date d'échéance facultative) et transférer des fonds entre ses
   comptes. Chaque paiement de facture ou virement coûte 1,00 de frais
   d'opération.
5. Simuler un prêt : mensualité, intérêts totaux, total des
   remboursements et échéancier (aucun montant n'est déposé au compte).
6. Convertir des CAD/USD, en simulation seulement ou entre deux comptes.
7. **Avant chaque opération**, le programme affiche son effet sur le
   solde et demande une confirmation (`o` / `n`).

## Choix de conception de l'équipe

- **Stockage : SQLite.** Une seule base `banque.db`, interrogée en SQL.
  Les opérations sont enregistrées dans des transactions : si une
  règle échoue, rien n'est modifié (aucune opération incomplète).
- **Montants en cents entiers** dans la base, pour éviter les erreurs
  d'arrondi des nombres flottants.
- **Taux de conversion fixe : 1 USD = 1,36 CAD**, sans frais ajouté.
- **Virements entre les comptes du même profil.** Si les devises
  diffèrent, le montant de destination est converti automatiquement.
- **Classes principales :** `Utilisateur`, `Compte`, `Operation`,
  `SimulationPret` (données) ; `Banque` (règles bancaires et accès à
  SQLite) ; `InterfaceBancaire` (parcours et saisies de la personne).

### Règles propres à chaque type de compte

| Type | Limite par opération | Solde minimal | Pénalité |
| --- | --- | --- | --- |
| Courant | 1 000,00 | 0,00 | aucune |
| Épargne | 2 000,00 | 100,00 | 5,00 si le solde passe sous le minimum |
| Étudiant | 500,00 | 0,00 | aucune |

Aucun compte ne peut passer sous zéro : un retrait, une facture ou un
virement supérieur au solde est refusé.

## Saisies fiables : ce qui est validé

À chaque étape, une entrée invalide ne fait pas planter le programme :
le problème est expliqué, un exemple ou la règle attendue est rappelé,
puis l'information est redemandée. Taper `annuler` (ou `q`) fait
revenir au menu sans rien enregistrer.

Validations prévues, entre autres :

- champs obligatoires vides ou remplis seulement d'espaces ;
- montants vides, textuels, négatifs, nuls ou à plus de deux décimales
  (les formats `25,50`, `25.50 $` et `1 234,56 CAD` sont acceptés) ;
- date d'échéance impossible (ex. `2026-02-30`), mal formatée ou déjà
  passée ;
- nom d'utilisateur déjà pris (sans tenir compte de la casse) ou avec
  des caractères interdits ;
- mot de passe trop court ou différent de sa confirmation ;
- mauvais code/réponse de récupération (maximum 3 tentatives) ;
- identifiant inconnu à la connexion (maximum 3 tentatives) ;
- compte introuvable, compte d'un autre profil ou compte bloqué ;
- retrait, facture ou virement qui dépasse la limite du compte ou le
  solde disponible (compte tenu de la pénalité éventuelle) ;
- virement vers le même compte ;
- devise autre que CAD ou USD ;
- prêt hors limites (montant, taux de 0 à 30 %, durée de 6 à 120 mois) ;
- choix de menu ou numéro de compte inexistant.

## Tests automatiques

```bash
python3 -m unittest -v
```

La suite (`test_banque.py`, 20 tests) couvre les montants invalides, les
cas limites, la pénalité du compte épargne, le compte bloqué, les fonds
insuffisants, le virement avec conversion et ses frais, la validation de
la date d'échéance, l'annulation et le calcul de prêt.

## Démonstration suggérée

1. Connectez-vous avec `demo` / `demo1234`, consultez les comptes.
2. Essayez un retrait plus grand que le solde : le programme explique,
   puis redemande un montant plus petit (ou `annuler`).
3. Déposez `10,00` dans le compte principal : le résumé du solde
   s'affiche avant la confirmation.
4. Transférez `100,00` du compte USD vers le compte CAD : le montant
   reçu est de `136,00` CAD au taux fixe.
5. Essayez un dépôt dans l'ancien compte bloqué : il est refusé et
   l'historique ne change pas.
6. Déconnectez-vous, puis récupérez l'accès du profil `demo`
   (réponse : `bleu`).

## Version téléphone (iPhone / iOS)

Une version mobile utilisable sur iPhone est fournie : c'est une
**application web installable** (aucun Mac ni compte Apple requis).

Sur l'ordinateur (qui doit rester allumé, sur le même Wi-Fi que le
téléphone) :

```bash
python3 serveur_mobile.py --host 0.0.0.0 --port 8000
```

Sur l'iPhone, dans Safari, ouvrir l'adresse affichée par le serveur
(ex. `http://172.30.x.x:8000`), se connecter avec `demo / demo1234` ou
la carte `4556 1234 5678 9010`,
puis : **Partager → « Sur l'écran d'accueil »**. L'icône « MiniBanque »
apparaît alors comme une appli.

Fichiers : `serveur_mobile.py` (petit serveur Python + API) et le
dossier `mobile/` (`index.html`, `style.css`, `app.js`, manifeste et
icônes). Le téléphone utilise la même base `banque.db` et les mêmes
règles que la version console : un dépôt fait sur le téléphone est
visible dans le programme en console, et inversement.

Une **version iOS native en SwiftUI** (code complet : connexion,
comptes, opérations, prêt, conversion) se trouve dans le dossier
`ios/`, avec un guide Xcode dans `ios/README.md`. Elle se compile avec
Xcode sur un Mac et parle au même serveur mobile.

Limites à connaître : ce n'est pas une application native publiée sur
l'App Store (il faudrait un Mac avec Xcode et un compte Apple pour
cela). C'est une démo accessible en HTTP sur le réseau local seulement
— ne jamais l'exposer sur Internet ni y saisir de vraies données.

## Avertissement

Projet scolaire avec données **entièrement fictives** : n'inscrivez
aucun vrai mot de passe, numéro de carte, renseignement personnel ou
compte réel. Les mots de passe sont malgré tout conservés sous forme
hachée dans la base, et les soldes ne représentent aucun argent réel.
