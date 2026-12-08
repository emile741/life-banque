# Mini-Banque — version iOS native (SwiftUI)

Code source complet d'une application iPhone en **SwiftUI**, qui utilise
le même serveur et la même base que le programme Python du projet.

> Important : une application iOS native se compile et s'installe avec
> **Xcode sur un Mac** (Apple ne permet pas de la créer depuis Linux).
> Sur l'ordinateur du projet (Linux), seule la version web mobile
> (`serveur_mobile.py`, dossier `mobile/`) peut être lancée directement
> depuis Safari sur l'iPhone. Ce dossier contient tout le code natif,
> prêt à ouvrir dans Xcode.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `MiniBanqueApp.swift` | Point d'entrée de l'app (`@main`) |
| `ContentView.swift` | Tous les écrans : connexion, comptes, opérations, prêt, conversion |
| `BanqueAPI.swift` | Client réseau vers `serveur_mobile.py` (session, opérations) |
| `Models.swift` | Structures des données reçues du serveur |
| `Config.swift` | Adresse du serveur — **à modifier si l'IP change** |
| `Info-ajout-reseau-local.txt` | Réglage Xcode pour le réseau local |

L'écran d'accueil est celui d'une vraie application bancaire :
logo **Life Banque** (fleur verte dessinée en natif), puis
**numéro de carte bancaire + mot de passe** (carte de démo :
`4556 1234 5678 9010` / `demo1234`). Après la connexion, le tableau de
bord montre la carte bancaire Life Banque (numéro masqué), les soldes,
l'historique des transactions (retraits, dépôts, virements…) et les
onglets d'opérations : dépôt, retrait, paiement de facture, virement
avec conversion automatique, ouverture de compte, simulateur de prêt
et convertisseur CAD/USD. Chaque erreur du serveur (montant invalide,
fonds insuffisants, compte bloqué…) s'affiche dans une alerte, sans
fermer l'application.

## Lancer sur un Mac avec Xcode (environ 5 minutes)

1. **Démarrer le serveur** sur l'ordinateur du projet, sur le même
   Wi-Fi que le Mac et l'iPhone :

   ```bash
   python3 serveur_mobile.py --host 0.0.0.0 --port 8000
   ```

   Le serveur affiche l'adresse à utiliser, par exemple
   `http://172.30.115.243:8000`.

2. **Mettre la bonne adresse dans l'app** : ouvrir `Config.swift` et
   écrire l'adresse affichée à l'étape 1 dans `adresseServeur`.

3. **Créer le projet Xcode** : ouvrir Xcode → *Create New Project* →
   iOS → *App* → nommer le produit `MiniBanque`, interface *SwiftUI*,
   langage *Swift*, identifiant d'organisation au choix
   (ex. `com.exemple.minibanque`). iOS Deployment Target : **16.0** ou plus.

4. **Remplacer les fichiers générés** par ceux de ce dossier :
   supprimer le `ContentView.swift` et le fichier d'app générés, puis
   glisser `MiniBanqueApp.swift`, `ContentView.swift`, `BanqueAPI.swift`,
   `Models.swift` et `Config.swift` dans le navigateur de projet Xcode
   (cocher « Copy items if needed »).

5. **Autoriser le réseau local** : suivre les instructions de
   `Info-ajout-reseau-local.txt` (clé
   `NSAppTransportSecurity` → `NSAllowsLocalNetworking` = YES),
   sinon iOS bloquera les requêtes HTTP vers l'ordinateur.

6. **Signer et lancer** : onglet *Signing & Capabilities* de la cible →
   cocher *Automatically manage signing* et choisir ton *Personal Team*
   (compte Apple gratuit suffit pour un test sur ton propre iPhone).
   Choisir un simulateur iPhone **ou** brancher ton iPhone, le débloquer
   et faire confiance à l'ordinateur, puis cliquer sur ▶ *Run*.

7. Sur l'iPhone, si on demande l'autorisation pour le réseau local,
   accepter. Se connecter avec la carte de démo
   `4556 1234 5678 9010` et le mot de passe `demo1234`.

## Dépannage

- **« Le serveur n'a pas répondu »** : le serveur Python n'est pas
  démarré, ou l'iPhone n'est pas sur le même Wi-Fi, ou l'adresse dans
  `Config.swift` n'est plus la bonne (l'IP a changé). Vérifier dans
  Safari sur l'iPhone : l'adresse du serveur doit afficher la page
  de connexion de la version web.
- **L'app ne se lance pas sur l'iPhone réel** : vérifier l'étape 6
  (équipe personnelle sélectionnée, iPhone débloqué et approuvé).
- **Rien ne charge après la connexion** : s'assurer que la clé
  `NSAllowsLocalNetworking` de l'étape 5 est bien ajoutée.

## Version web mobile (sans Mac)

Si aucun Mac n'est disponible, la version du dossier `mobile/` fait la
même chose dans Safari sur iPhone et peut être ajoutée à l'écran
d'accueil (**Partager → « Sur l'écran d'accueil »**) : c'est ce que
`serveur_mobile.py` sert déjà. La version native SwiftUI ci-dessus
sert si l'équipe veut livrer une vraie app iOS compilée par Xcode.
