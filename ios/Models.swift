import Foundation

// MARK: - Modèles correspondant aux réponses JSON du serveur mobile

struct Utilisateur: Codable, Identifiable {
    let id: Int
    let nomUtilisateur: String
    let nomAffiche: String
    let numeroCarte: String?
    let numeroCarteMasque: String?

    /// Numéro masqué affiché sur la carte bancaire de l'app (•••• … 9010).
    var numeroCarteMasqueTexte: String {
        if let numeroCarteMasque { return numeroCarteMasque }
        guard let numeroCarte else { return "••••" }
        let chiffres = numeroCarte.filter { $0.isNumber }
        guard chiffres.count > 4 else { return "••••" }
        return "•••• •••• •••• \(chiffres.suffix(4))"
    }
}

struct Compte: Codable, Identifiable, Hashable {
    let id: Int
    let nom: String
    let typeCompte: String
    let etiquetteType: String
    let devise: String
    let soldeCents: Int
    let limiteDebitCents: Int
    let soldeMinimumCents: Int
    let penaliteCents: Int
    let statut: String

    var estBloque: Bool { statut == "bloque" }

    func soldeTexte() -> String {
        return formateArgent(soldeCents, devise: devise)
    }
}

struct Operation: Codable, Identifiable {
    let id: Int
    let compteId: Int
    let type: String
    let montantCents: Int
    let soldeApresCents: Int
    let description: String
    let devise: String
    let date: String

    var estEntree: Bool {
        type == "depot" || type == "virement_entrant" || type == "conversion_entrante"
    }
}

struct Echeance: Codable {
    let mois: Int
    let interetCents: Int
    let capitalCents: Int
    let paiementCents: Int
    let soldeApresCents: Int
}

struct SimulationPret: Codable {
    let principalCents: Int
    let tauxAnnuelPourcent: String
    let dureeMois: Int
    let mensualiteCents: Int
    let interetTotalCents: Int
    let totalCents: Int
    let echeancier: [Echeance]
}

// MARK: - Réponses complètes du serveur

struct ReponseConnexion: Decodable {
    let token: String
    let utilisateur: Utilisateur
    let comptes: [Compte]
}

struct ReponseComptes: Decodable {
    let comptes: [Compte]
}

struct ReponseHistorique: Decodable {
    let operations: [Operation]
}

struct ReponseOperation: Decodable {
    let ok: Bool?
    let message: String?
    let comptes: [Compte]?
    let compte: Compte?
}

struct ReponseUtilisateur: Decodable {
    let utilisateur: Utilisateur
}

struct ReponseQuestion: Decodable {
    let question: String
}

struct ReponsePret: Decodable {
    let simulation: SimulationPret
}

struct ReponseConversion: Decodable {
    let montantCents: Int
    let convertiCents: Int
    let from: String
    let to: String
    let taux: String
}

struct ReponseErreur: Decodable {
    let error: String
}

// MARK: - Formatage d'argent (les montants arrivent en cents)

func formateArgent(_ cents: Int, devise: String) -> String {
    let formateur = NumberFormatter()
    formateur.numberStyle = .currency
    formateur.currencyCode = devise
    formateur.locale = Locale(identifier: "fr_CA")
    let valeur = Double(cents) / 100.0
    return formateur.string(from: NSNumber(value: valeur)) ?? "\(valeur) \(devise)"
}
