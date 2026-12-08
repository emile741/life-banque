import Foundation

/// Configuration de l'application iOS.
///
/// `adresseServeur` doit pointer vers l'ordinateur qui exécute
/// `serveur_mobile.py`, sur le même réseau Wi-Fi que le téléphone.
/// Si l'adresse IP de l'ordinateur change, modifie cette seule ligne :
/// le serveur affiche l'adresse à utiliser quand on le démarre.
enum Config {
    static let adresseServeur = "http://172.30.115.243:8000"
}
