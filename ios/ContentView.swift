import SwiftUI

// MARK: - Racine : connexion ou application principale

struct ContentView: View {
    @StateObject private var api = BanqueAPI()

    var body: some View {
        Group {
            if api.token != nil {
                VuePrincipale(api: api)
            } else {
                VueConnexion(api: api)
            }
        }
        .task {
            await api.restaurerSession()
        }
    }
}

// MARK: - Logo Life Banque (fleur verte dessinée en natif)

struct LogoLifeBanque: View {
    var taille: CGFloat = 96
    var clair: Bool = false

    private var couleurs: [Color] {
        if clair {
            return [.white, Color(red: 0.72, green: 1.0, blue: 0.82)]
        }
        return [
            Color(red: 0.13, green: 0.77, blue: 0.37),
            Color(red: 0.35, green: 0.95, blue: 0.55),
        ]
    }

    var body: some View {
        ZStack {
            // Tige
            Capsule()
                .fill(clair ? Color.white : Color(red: 0.08, green: 0.45, blue: 0.24))
                .frame(width: taille * 0.07, height: taille * 0.42)
                .offset(y: taille * 0.30)
                .rotationEffect(.degrees(6))
            // Feuille
            Ellipse()
                .fill(clair ? Color.white.opacity(0.85) : Color(red: 0.13, green: 0.77, blue: 0.37))
                .frame(width: taille * 0.30, height: taille * 0.14)
                .offset(x: taille * 0.16, y: taille * 0.22)
                .rotationEffect(.degrees(-28))
            // Pétales
            ForEach(0..<8) { index in
                Ellipse()
                    .fill(couleurs[index % 2])
                    .frame(width: taille * 0.20, height: taille * 0.38)
                    .offset(y: -taille * 0.24)
                    .rotationEffect(.degrees(Double(index) * 45))
            }
            // Cœur de la fleur
            Circle()
                .fill(Color(red: 0.98, green: 0.80, blue: 0.08))
                .frame(width: taille * 0.20, height: taille * 0.20)
                .overlay(
                    Circle().stroke(Color(red: 0.08, green: 0.45, blue: 0.24), lineWidth: max(1, taille * 0.02))
                )
        }
        .frame(width: taille, height: taille)
    }
}

// MARK: - Connexion, création de profil et récupération

struct VueConnexion: View {
    @ObservedObject var api: BanqueAPI

    @State private var nomUtilisateur = "demo"
    @State private var numeroCarte = "4556 1234 5678 9010"
    @State private var motDePasse = "demo1234"
    @State private var erreur: String?
    @State private var info: String?

    // Création de profil
    @State private var nouveauNom = ""
    @State private var nouveauUtilisateur = ""
    @State private var nouveauMotDePasse = ""
    @State private var nouveauMotDePasseConfirmation = ""
    @State private var nouvelleQuestion = ""
    @State private var nouvelleReponse = ""

    // Récupération
    @State private var utilisateurRecuperation = ""
    @State private var questionRecuperation = ""
    @State private var reponseRecuperation = ""
    @State private var motDePasseRecuperation = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(spacing: 6) {
                        LogoLifeBanque(taille: 104)
                        Text("Life Banque")
                            .font(.title2)
                            .fontWeight(.bold)
                        Text("Votre argent, en toute simplicité.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 8)
                    .listRowBackground(Color.clear)
                }

                Section("Connexion") {
                    TextField("Numéro de carte bancaire", text: $numeroCarte)
                        .keyboardType(.numberPad)
                        .textContentType(.creditCardNumber)
                    SecureField("Mot de passe", text: $motDePasse)
                        .textContentType(.password)
                    Button("Se connecter") {
                        Task { await seConnecter() }
                    }
                    .fontWeight(.semibold)
                    Text("Carte de démo : 4556 1234 5678 9010 · mot de passe demo1234")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Créer un profil fictif") {
                    TextField("Nom affiché", text: $nouveauNom)
                    TextField("Nom d'utilisateur", text: $nouveauUtilisateur)
                        .autocapitalization(.none)
                        .disableAutocorrection(true)
                    SecureField("Mot de passe (8+ caractères)", text: $nouveauMotDePasse)
                        .textContentType(.newPassword)
                    SecureField("Confirme le mot de passe", text: $nouveauMotDePasseConfirmation)
                        .textContentType(.newPassword)
                    TextField("Question de récupération", text: $nouvelleQuestion)
                    TextField("Réponse", text: $nouvelleReponse)
                    Button("Créer le profil") {
                        Task { await creerProfil() }
                    }
                }

                Section("Mot de passe oublié") {
                    TextField("Nom d'utilisateur", text: $utilisateurRecuperation)
                        .autocapitalization(.none)
                        .disableAutocorrection(true)
                    Button("Voir ma question") {
                        Task { await voirQuestion() }
                    }
                    if !questionRecuperation.isEmpty {
                        Text("Question : \(questionRecuperation)")
                            .fontWeight(.semibold)
                    }
                    TextField("Ta réponse", text: $reponseRecuperation)
                    SecureField("Nouveau mot de passe", text: $motDePasseRecuperation)
                        .textContentType(.newPassword)
                    Button("Réinitialiser le mot de passe") {
                        Task { await reinitialiser() }
                    }
                }

                Section {
                    Text("Serveur : \(Config.adresseServeur)")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("L'ordinateur et le téléphone doivent être sur le même Wi-Fi, et le serveur mobile doit fonctionner sur l'ordinateur.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    if let info {
                        Text(info)
                            .font(.footnote)
                            .foregroundStyle(.green)
                    }
                }
            }
            .navigationTitle("Life Banque")
        }
        .alert(
            "Problème",
            isPresented: Binding(
                get: { erreur != nil },
                set: { if !$0 { erreur = nil } }
            )
        ) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(erreur ?? "")
        }
    }

    private func seConnecter() async {
        let chiffres = numeroCarte.filter { $0.isNumber }
        guard chiffres.count >= 13 else {
            erreur = "Numéro de carte invalide : il doit avoir au moins 13 chiffres."
            return
        }
        do {
            try await api.connecterParCarte(
                numeroCarte: numeroCarte,
                motDePasse: motDePasse
            )
        } catch {
            erreur = error.localizedDescription
        }
    }

    private func creerProfil() async {
        guard nouveauMotDePasse.count >= 8 else {
            erreur = "Le mot de passe doit avoir au moins 8 caractères."
            return
        }
        guard nouveauMotDePasse == nouveauMotDePasseConfirmation else {
            erreur = "Les deux mots de passe ne correspondent pas."
            return
        }
        do {
            let cree = try await api.creerProfil(
                nomAffiche: nouveauNom,
                nomUtilisateur: nouveauUtilisateur,
                motDePasse: nouveauMotDePasse,
                question: nouvelleQuestion,
                reponse: nouvelleReponse
            )
            nomUtilisateur = nouveauUtilisateur
            if let carteCreee = cree.numeroCarte {
                numeroCarte = carteCreee
            }
            motDePasse = nouveauMotDePasse
            info = "Profil créé. Tu peux te connecter ci-dessus avec ta nouvelle carte."
        } catch {
            erreur = error.localizedDescription
        }
    }

    private func voirQuestion() async {
        do {
            questionRecuperation = try await api.questionDeRecuperation(
                nomUtilisateur: utilisateurRecuperation.trimmingCharacters(in: .whitespaces)
            )
        } catch {
            erreur = error.localizedDescription
        }
    }

    private func reinitialiser() async {
        do {
            try await api.reinitialiserMotDePasse(
                nomUtilisateur: utilisateurRecuperation.trimmingCharacters(in: .whitespaces),
                reponse: reponseRecuperation,
                nouveauMotDePasse: motDePasseRecuperation
            )
            nomUtilisateur = utilisateurRecuperation
            motDePasse = motDePasseRecuperation
            info = "Mot de passe réinitialisé. Connecte-toi avec le nouveau."
        } catch {
            erreur = error.localizedDescription
        }
    }
}

// MARK: - Application principale (onglets)

struct VuePrincipale: View {
    @ObservedObject var api: BanqueAPI

    var body: some View {
        TabView {
            VueComptes(api: api)
                .tabItem { Label("Comptes", systemImage: "creditcard") }
            VueOperations(api: api)
                .tabItem { Label("Opérations", systemImage: "arrow.left.arrow.right") }
            VueNouveauCompte(api: api)
                .tabItem { Label("Nouveau compte", systemImage: "plus.circle") }
            VuePret(api: api)
                .tabItem { Label("Prêt", systemImage: "percent") }
            VueConversion(api: api)
                .tabItem { Label("Conversion", systemImage: "dollarsign.circle") }
        }
    }
}

// MARK: - Comptes et historique

struct VueComptes: View {
    @ObservedObject var api: BanqueAPI
    @State private var idSelectionne: Int?
    @State private var operations: [Operation] = []
    @State private var erreur: String?

    private var totalCAD: Int {
        api.comptes.filter { $0.devise == "CAD" }.reduce(0) { $0 + $1.soldeCents }
    }
    private var totalUSD: Int {
        api.comptes.filter { $0.devise == "USD" }.reduce(0) { $0 + $1.soldeCents }
    }

    private var soldeCarteAffichee: String {
        if let idSelectionne,
           let compte = api.comptes.first(where: { $0.id == idSelectionne }) {
            return compte.soldeTexte()
        }
        return api.comptes.first?.soldeTexte() ?? "0"
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ZStack(alignment: .bottomLeading) {
                        RoundedRectangle(cornerRadius: 16)
                            .fill(
                                LinearGradient(
                                    colors: [Color.teal, Color.green],
                                    startPoint: .topLeading,
                                    endPoint: .bottomTrailing
                                )
                            )
                        VStack(alignment: .leading, spacing: 12) {
                            HStack {
                                LogoLifeBanque(taille: 36, clair: true)
                                Text("Life Banque")
                                    .fontWeight(.bold)
                                Spacer()
                                Text("Débit")
                            }
                            Spacer()
                            Text(api.utilisateur?.numeroCarteMasqueTexte ?? "•••• •••• ••••")
                                .font(.system(.title3, design: .monospaced))
                            HStack {
                                Text(api.nomAffiche.uppercased())
                                Spacer()
                                Text(soldeCarteAffichee)
                                    .fontWeight(.bold)
                            }
                        }
                        .foregroundStyle(.white)
                        .padding(16)
                    }
                    .frame(height: 168)
                    .listRowInsets(EdgeInsets(top: 8, leading: 0, bottom: 8, trailing: 0))
                    .listRowBackground(Color.clear)
                }

                Section {
                    Text("Bonjour, \(api.nomAffiche)")
                    Text("Total CAD : \(formateArgent(totalCAD, devise: "CAD"))")
                    Text("Total USD : \(formateArgent(totalUSD, devise: "USD"))")
                }

                Section("Mes comptes") {
                    if api.comptes.isEmpty {
                        Text("Aucun compte pour le moment. Ouvre-en un dans l'onglet « Nouveau compte ».")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(api.comptes) { compte in
                        Button {
                            idSelectionne = compte.id
                        } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(compte.nom)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(.primary)
                                Text("\(compte.etiquetteType) · \(compte.devise) · \(compte.statut)")
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                                Text(compte.soldeTexte())
                                    .fontWeight(.bold)
                                    .foregroundStyle(compte.estBloque ? .secondary : .primary)
                            }
                        }
                        .listRowBackground(
                            compte.id == idSelectionne ? Color.green.opacity(0.12) : Color.clear
                        )
                    }
                }

                Section("Historique du compte sélectionné") {
                    if operations.isEmpty {
                        Text("Aucune opération affichée pour ce compte.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(operations.reversed()) { operation in
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(operation.estEntree ? "+" : "-")\(formateArgent(operation.montantCents, devise: operation.devise)) — \(operation.description)")
                                .fontWeight(.medium)
                            Text("\(operation.date) · solde après : \(formateArgent(operation.soldeApresCents, devise: operation.devise))")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }
            .navigationTitle("Mes comptes")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Quitter") { api.deconnecter() }
                }
            }
            .refreshable {
                try? await api.rafraichir()
            }
            .task {
                if idSelectionne == nil {
                    idSelectionne = api.comptes.first?.id
                }
            }
            .task(id: idSelectionne) {
                await chargerHistorique()
            }
        }
        .alert(
            "Problème",
            isPresented: Binding(
                get: { erreur != nil },
                set: { if !$0 { erreur = nil } }
            )
        ) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(erreur ?? "")
        }
    }

    private func chargerHistorique() async {
        guard let idSelectionne else {
            operations = []
            return
        }
        do {
            operations = try await api.historique(compteId: idSelectionne)
        } catch {
            erreur = error.localizedDescription
            operations = []
        }
    }
}

// MARK: - Dépôts, retraits, factures et virements

struct VueOperations: View {
    @ObservedObject var api: BanqueAPI

    @State private var compteId: Int?
    @State private var montant = ""
    @State private var beneficiaire = ""
    @State private var reference = ""
    @State private var destinationId: Int?
    @State private var actionEnAttente: String?
    @State private var montrerConfirmation = false
    @State private var erreur: String?
    @State private var succes: String?

    private var compteSelectionne: Compte? {
        api.comptes.first { $0.id == compteId }
    }

    private var texteConfirmation: String {
        guard let compteSelectionne, let actionEnAttente else { return "" }
        var texte = "Montant : \(montant) \(compteSelectionne.devise)\n"
        texte += "Compte : \(compteSelectionne.nom)\n"
        texte += "Solde actuel : \(compteSelectionne.soldeTexte())"
        if actionEnAttente == "facture" {
            texte += "\nBénéficiaire : \(beneficiaire)"
        }
        if actionEnAttente == "virement",
           let destination = api.comptes.first(where: { $0.id == destinationId }) {
            texte += "\nDestination : \(destination.nom) (\(destination.devise))"
            if destination.devise != compteSelectionne.devise {
                texte += "\nLes devises sont différentes : conversion au taux fixe 1 USD = 1,36 CAD."
            }
        }
        return texte
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Compte et montant") {
                    if api.comptes.isEmpty {
                        Text("Aucun compte. Ouvre-en un dans l'onglet « Nouveau compte ».")
                            .foregroundStyle(.secondary)
                    } else {
                        Picker("Compte", selection: $compteId) {
                            ForEach(api.comptes) { compte in
                                Text("\(compte.nom) (\(compte.devise)) — \(compte.soldeTexte())")
                                    .tag(Optional(compte.id))
                            }
                        }
                        TextField("Montant, ex. 25,50", text: $montant)
                            .keyboardType(.decimalPad)
                        HStack {
                            Button("Déposer") { demanderConfirmation("depot") }
                            Spacer()
                            Button("Retirer") { demanderConfirmation("retrait") }
                        }
                    }
                }

                Section("Payer une facture") {
                    TextField("Bénéficiaire, ex. Hydro-Québec", text: $beneficiaire)
                    TextField("Référence (facultatif)", text: $reference)
                    Button("Payer la facture") { demanderConfirmation("facture") }
                }

                Section {
                    Picker("Destination", selection: $destinationId) {
                        Text("Choisir…").tag(Optional<Int>.none)
                        ForEach(api.comptes.filter { $0.id != compteId }) { compte in
                            Text("\(compte.nom) (\(compte.devise)) — \(compte.soldeTexte())")
                                .tag(Optional(compte.id))
                        }
                    }
                    Button("Transférer / convertir") { demanderConfirmation("virement") }
                    Text("Si les devises sont différentes, le montant de destination est converti automatiquement.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                } header: {
                    Text("Virement entre mes comptes")
                }
            }
            .navigationTitle("Opérations")
            .task {
                if compteId == nil {
                    compteId = api.comptes.first?.id
                }
            }
            .alert("Confirmer l'opération ?", isPresented: $montrerConfirmation) {
                Button("Annuler", role: .cancel) { }
                Button("Confirmer") {
                    Task { await executer() }
                }
            } message: {
                Text(texteConfirmation)
            }
            .alert(
                "Problème",
                isPresented: Binding(
                    get: { erreur != nil },
                    set: { if !$0 { erreur = nil } }
                )
            ) {
                Button("OK", role: .cancel) { }
            } message: {
                Text(erreur ?? "")
            }
            .alert(
                "Réussi",
                isPresented: Binding(
                    get: { succes != nil },
                    set: { if !$0 { succes = nil } }
                )
            ) {
                Button("OK", role: .cancel) { }
            } message: {
                Text(succes ?? "")
            }
        }
    }

    private func demanderConfirmation(_ action: String) {
        guard compteSelectionne != nil else {
            erreur = "Choisis d'abord un compte."
            return
        }
        guard !montant.trimmingCharacters(in: .whitespaces).isEmpty else {
            erreur = "Le montant est vide. Exemple : 25,50"
            return
        }
        if action == "facture", beneficiaire.trimmingCharacters(in: .whitespaces).isEmpty {
            erreur = "Entre le bénéficiaire de la facture."
            return
        }
        if action == "virement", destinationId == nil {
            erreur = "Choisis un compte de destination différent."
            return
        }
        actionEnAttente = action
        montrerConfirmation = true
    }

    private func executer() async {
        guard let compteSelectionne, let actionEnAttente else { return }
        let montantNettoye = montant.trimmingCharacters(in: .whitespaces)
        do {
            let message: String
            switch actionEnAttente {
            case "depot":
                message = try await api.deposer(compteId: compteSelectionne.id, montant: montantNettoye)
            case "retrait":
                message = try await api.retirer(compteId: compteSelectionne.id, montant: montantNettoye)
            case "facture":
                message = try await api.payerFacture(
                    compteId: compteSelectionne.id,
                    montant: montantNettoye,
                    beneficiaire: beneficiaire,
                    reference: reference
                )
            case "virement":
                guard let destinationId else {
                    erreur = "Choisis un compte de destination différent."
                    return
                }
                message = try await api.transferer(
                    sourceId: compteSelectionne.id,
                    destinationId: destinationId,
                    montant: montantNettoye
                )
            default:
                message = "Opération réussie."
            }
            succes = message
        } catch {
            erreur = error.localizedDescription
        }
    }
}

// MARK: - Ouverture de compte

struct VueNouveauCompte: View {
    @ObservedObject var api: BanqueAPI

    @State private var nom = ""
    @State private var typeCompte = "courant"
    @State private var devise = "CAD"
    @State private var depot = ""
    @State private var erreur: String?
    @State private var succes: String?

    var body: some View {
        NavigationStack {
            Form {
                TextField("Nom (vide = nom automatique)", text: $nom)
                Picker("Type de compte", selection: $typeCompte) {
                    Text("Compte courant — limite 1 000,00").tag("courant")
                    Text("Compte épargne — min. 100,00, pénalité 5,00").tag("epargne")
                    Text("Compte étudiant — limite 500,00").tag("etudiant")
                }
                Picker("Devise", selection: $devise) {
                    Text("CAD — dollars canadiens").tag("CAD")
                    Text("USD — dollars américains").tag("USD")
                }
                TextField("Dépôt initial (vide = 0)", text: $depot)
                    .keyboardType(.decimalPad)
                Button("Ouvrir le compte") {
                    Task { await ouvrir() }
                }
                if let succes {
                    Text(succes).foregroundStyle(.green)
                }
            }
            .navigationTitle("Nouveau compte")
        }
        .alert("Problème", isPresented: $erreurEstPresentee) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(erreur ?? "")
        }
    }

    private var erreurEstPresentee: Binding<Bool> {
        Binding(
            get: { erreur != nil },
            set: { if !$0 { erreur = nil } }
        )
    }

    private func ouvrir() async {
        do {
            succes = try await api.ouvrirCompte(
                nom: nom,
                typeCompte: typeCompte,
                devise: devise,
                depotInitial: depot.trimmingCharacters(in: .whitespaces)
            )
            nom = ""
            depot = ""
        } catch {
            erreur = error.localizedDescription
        }
    }
}

// MARK: - Simulateur de prêt

struct VuePret: View {
    @ObservedObject var api: BanqueAPI

    @State private var principal = ""
    @State private var taux = ""
    @State private var duree = ""
    @State private var simulation: SimulationPret?
    @State private var erreur: String?

    var body: some View {
        NavigationStack {
            Form {
                TextField("Montant du prêt (CAD), ex. 12000", text: $principal)
                    .keyboardType(.decimalPad)
                TextField("Taux annuel en %, ex. 12", text: $taux)
                    .keyboardType(.decimalPad)
                TextField("Durée en mois (6 à 120), ex. 12", text: $duree)
                    .keyboardType(.numberPad)
                Button("Calculer") {
                    Task { await calculer() }
                }

                if let simulation {
                    Section("Résultat de la simulation") {
                        Text("Mensualité prévue : \(formateArgent(simulation.mensualiteCents, devise: "CAD"))")
                            .fontWeight(.semibold)
                        Text("Intérêts totaux : \(formateArgent(simulation.interetTotalCents, devise: "CAD"))")
                        Text("Total des remboursements : \(formateArgent(simulation.totalCents, devise: "CAD"))")
                        Button("Enregistrer cette simulation") {
                            Task { await enregistrer() }
                        }
                    }

                    Section("Premières échéances") {
                        ForEach(Array(simulation.echeancier.prefix(6).enumerated()), id: \.offset) { _, echeance in
                            Text("Mois \(echeance.mois) — \(formateArgent(echeance.paiementCents, devise: "CAD")) (intérêts \(formateArgent(echeance.interetCents, devise: "CAD")))")
                                .font(.footnote)
                        }
                        if let derniere = simulation.echeancier.last {
                            Text("Dernière échéance (mois \(derniere.mois)) : \(formateArgent(derniere.paiementCents, devise: "CAD"))")
                                .font(.footnote)
                        }
                    }
                }

                Text("Simulation seulement : aucun montant n'est déposé au compte.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .navigationTitle("Simuler un prêt")
        }
        .alert("Problème", isPresented: $erreurEstPresentee) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(erreur ?? "")
        }
    }

    private var erreurEstPresentee: Binding<Bool> {
        Binding(
            get: { erreur != nil },
            set: { if !$0 { erreur = nil } }
        )
    }

    private func moisValide() throws -> Int {
        guard let mois = Int(duree.trimmingCharacters(in: .whitespaces)), (6...120).contains(mois) else {
            throw ErreurAPI.message("Durée invalide : elle doit être entre 6 et 120 mois.")
        }
        return mois
    }

    private func calculer() async {
        do {
            simulation = try await api.calculerPret(
                principal: principal.trimmingCharacters(in: .whitespaces),
                taux: taux.trimmingCharacters(in: .whitespaces),
                mois: try moisValide()
            )
        } catch {
            erreur = error.localizedDescription
        }
    }

    private func enregistrer() async {
        do {
            try await api.enregistrerPret(
                principal: principal.trimmingCharacters(in: .whitespaces),
                taux: taux.trimmingCharacters(in: .whitespaces),
                mois: try moisValide()
            )
            erreur = nil // simulation enregistrée côté serveur
        } catch {
            erreur = error.localizedDescription
        }
    }
}

// MARK: - Conversion CAD/USD

struct VueConversion: View {
    @ObservedObject var api: BanqueAPI

    @State private var sens = "CAD-USD"
    @State private var montant = ""
    @State private var resultat: String?
    @State private var erreur: String?

    var body: some View {
        NavigationStack {
            Form {
                Picker("Sens de la conversion", selection: $sens) {
                    Text("CAD → USD").tag("CAD-USD")
                    Text("USD → CAD").tag("USD-CAD")
                }
                TextField("Montant, ex. 100,00", text: $montant)
                    .keyboardType(.decimalPad)
                Button("Convertir (simulation)") {
                    Task { await convertir() }
                }
                if let resultat {
                    Text(resultat).fontWeight(.semibold)
                }
                Text("Taux fixe de l'équipe : 1 USD = 1,36 CAD. Pour déplacer de l'argent, utilise l'onglet « Opérations » et choisis deux comptes de devises différentes.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .navigationTitle("Conversion")
        }
        .alert("Problème", isPresented: $erreurEstPresentee) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(erreur ?? "")
        }
    }

    private var erreurEstPresentee: Binding<Bool> {
        Binding(
            get: { erreur != nil },
            set: { if !$0 { erreur = nil } }
        )
    }

    private func convertir() async {
        let morceaux = sens.split(separator: "-")
        guard morceaux.count == 2 else { return }
        do {
            let reponse = try await api.convertir(
                montant: montant.trimmingCharacters(in: .whitespaces),
                de: String(morceaux[0]),
                vers: String(morceaux[1])
            )
            resultat = "\(formateArgent(reponse.montantCents, devise: reponse.from)) = \(formateArgent(reponse.convertiCents, devise: reponse.to)) (\(reponse.taux))"
        } catch {
            erreur = error.localizedDescription
        }
    }
}
