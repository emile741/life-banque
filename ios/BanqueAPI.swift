import Foundation

enum ErreurAPI: LocalizedError {
    case message(String)

    var errorDescription: String? {
        switch self {
        case .message(let texte):
            return texte
        }
    }
}

/// Client du serveur mobile (`serveur_mobile.py`).
/// Toutes les règles bancaires restent vérifiées côté serveur :
/// l'application iOS ne fait que présenter et envoyer les demandes.
@MainActor
final class BanqueAPI: ObservableObject {
    @Published var utilisateur: Utilisateur?
    @Published var comptes: [Compte] = []
    @Published var token: String? {
        didSet {
            if let token {
                UserDefaults.standard.set(token, forKey: "miniBanqueToken")
            } else {
                UserDefaults.standard.removeObject(forKey: "miniBanqueToken")
            }
        }
    }

    init() {
        self.token = UserDefaults.standard.string(forKey: "miniBanqueToken")
    }

    var nomAffiche: String {
        utilisateur?.nomAffiche ?? "Session"
    }

    // MARK: - Requête générique

    private func requete<T: Decodable>(
        _ chemin: String,
        methode: String = "GET",
        corps: [String: Any]? = nil
    ) async throws -> T {
        guard let url = URL(string: Config.adresseServeur + chemin) else {
            throw ErreurAPI.message("Adresse du serveur invalide : \(Config.adresseServeur)")
        }
        var demande = URLRequest(url: url)
        demande.httpMethod = methode
        demande.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let token {
            demande.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        if let corps {
            demande.httpBody = try JSONSerialization.data(withJSONObject: corps)
        }

        let (donnees, reponse) = try await URLSession.shared.data(for: demande)
        guard let reponseHTTP = reponse as? HTTPURLResponse else {
            throw ErreurAPI.message("Le serveur n'a pas répondu.")
        }
        guard (200...299).contains(reponseHTTP.statusCode) else {
            if let erreur = try? JSONDecoder().decode(ReponseErreur.self, from: donnees) {
                throw ErreurAPI.message(erreur.error)
            }
            throw ErreurAPI.message("Erreur \(reponseHTTP.statusCode) du serveur.")
        }
        return try JSONDecoder().decode(T.self, from: donnees)
    }

    // MARK: - Session

    func restaurerSession() async {
        guard token != nil else { return }
        do {
            let reponse: ReponseComptes = try await requete("/api/accounts")
            comptes = reponse.comptes
        } catch {
            // Jeton expiré : on revient à l'écran de connexion.
            token = nil
            utilisateur = nil
            comptes = []
        }
    }

    func connecter(nomUtilisateur: String, motDePasse: String) async throws {
        let reponse: ReponseConnexion = try await requete(
            "/api/login",
            methode: "POST",
            corps: ["username": nomUtilisateur, "password": motDePasse]
        )
        appliquerConnexion(reponse)
    }

    /// Connexion de la première page d'une vraie app bancaire :
    /// numéro de carte bancaire + mot de passe.
    func connecterParCarte(numeroCarte: String, motDePasse: String) async throws {
        let reponse: ReponseConnexion = try await requete(
            "/api/login",
            methode: "POST",
            corps: ["cardNumber": numeroCarte, "password": motDePasse]
        )
        appliquerConnexion(reponse)
    }

    private func appliquerConnexion(_ reponse: ReponseConnexion) {
        token = reponse.token
        utilisateur = reponse.utilisateur
        comptes = reponse.comptes
    }

    func deconnecter() {
        // Le jeton est simplement oublié sur l'appareil.
        // (Le serveur de démonstration fermera la session à l'expiration.)
        token = nil
        utilisateur = nil
        comptes = []
    }

    func creerProfil(
        nomAffiche: String,
        nomUtilisateur: String,
        motDePasse: String,
        question: String,
        reponse: String
    ) async throws -> Utilisateur {
        let reponse: ReponseUtilisateur = try await requete(
            "/api/create-profile",
            methode: "POST",
            corps: [
                "displayName": nomAffiche,
                "username": nomUtilisateur,
                "password": motDePasse,
                "question": question,
                "answer": reponse,
            ]
        )
        return reponse.utilisateur
    }

    func questionDeRecuperation(nomUtilisateur: String) async throws -> String {
        let reponse: ReponseQuestion = try await requete(
            "/api/recover/question",
            methode: "POST",
            corps: ["username": nomUtilisateur]
        )
        return reponse.question
    }

    func reinitialiserMotDePasse(
        nomUtilisateur: String,
        reponse: String,
        nouveauMotDePasse: String
    ) async throws {
        let _: ReponseOperation = try await requete(
            "/api/recover/reset",
            methode: "POST",
            corps: [
                "username": nomUtilisateur,
                "answer": reponse,
                "newPassword": nouveauMotDePasse,
            ]
        )
    }

    // MARK: - Comptes et opérations

    func rafraichir() async throws {
        let reponse: ReponseComptes = try await requete("/api/accounts")
        comptes = reponse.comptes
    }

    func historique(compteId: Int) async throws -> [Operation] {
        let reponse: ReponseHistorique = try await requete(
            "/api/accounts/\(compteId)/history?limit=50"
        )
        return reponse.operations
    }

    @discardableResult
    private func operation(_ chemin: String, corps: [String: Any]) async throws -> String {
        let reponse: ReponseOperation = try await requete(chemin, methode: "POST", corps: corps)
        if let comptes = reponse.comptes {
            self.comptes = comptes
        }
        return reponse.message ?? "Opération réussie."
    }

    func deposer(compteId: Int, montant: String) async throws -> String {
        try await operation("/api/deposit", corps: ["accountId": compteId, "amount": montant])
    }

    func retirer(compteId: Int, montant: String) async throws -> String {
        try await operation("/api/withdraw", corps: ["accountId": compteId, "amount": montant])
    }

    func payerFacture(
        compteId: Int,
        montant: String,
        beneficiaire: String,
        reference: String
    ) async throws -> String {
        try await operation(
            "/api/pay-bill",
            corps: [
                "accountId": compteId,
                "amount": montant,
                "payee": beneficiaire,
                "reference": reference,
            ]
        )
    }

    func transferer(sourceId: Int, destinationId: Int, montant: String) async throws -> String {
        try await operation(
            "/api/transfer",
            corps: ["sourceId": sourceId, "destinationId": destinationId, "amount": montant]
        )
    }

    func ouvrirCompte(
        nom: String,
        typeCompte: String,
        devise: String,
        depotInitial: String
    ) async throws -> String {
        try await operation(
            "/api/accounts",
            corps: [
                "name": nom,
                "typeCompte": typeCompte,
                "devise": devise,
                "initialDeposit": depotInitial.isEmpty ? "0" : depotInitial,
            ]
        )
    }

    // MARK: - Prêt et conversion

    func calculerPret(principal: String, taux: String, mois: Int) async throws -> SimulationPret {
        let reponse: ReponsePret = try await requete(
            "/api/loan/calculate",
            methode: "POST",
            corps: ["principal": principal, "annualRatePercent": taux, "months": mois]
        )
        return reponse.simulation
    }

    func enregistrerPret(principal: String, taux: String, mois: Int) async throws {
        let _: ReponsePret = try await requete(
            "/api/loan/save",
            methode: "POST",
            corps: ["principal": principal, "annualRatePercent": taux, "months": mois]
        )
    }

    func convertir(montant: String, de: String, vers: String) async throws -> ReponseConversion {
        try await requete(
            "/api/convert",
            methode: "POST",
            corps: ["amount": montant, "from": de, "to": vers]
        )
    }
}
