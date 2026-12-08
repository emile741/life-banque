import SwiftUI

// MARK: - Root: login or main app

struct ContentView: View {
    @StateObject private var api = BankAPI()

    var body: some View {
        Group {
            if api.token != nil {
                MainView(api: api)
            } else {
                LoginView(api: api)
            }
        }
        .task {
            await api.restoreSession()
        }
    }
}

// MARK: - Life Bank logo (green flower drawn natively)

struct LifeBankLogo: View {
    var size: CGFloat = 96
    var light: Bool = false

    private var colors: [Color] {
        if light {
            return [.white, Color(red: 0.72, green: 1.0, blue: 0.82)]
        }
        return [
            Color(red: 0.13, green: 0.77, blue: 0.37),
            Color(red: 0.35, green: 0.95, blue: 0.55),
        ]
    }

    var body: some View {
        ZStack {
            // Stem
            Capsule()
                .fill(light ? Color.white : Color(red: 0.08, green: 0.45, blue: 0.24))
                .frame(width: size * 0.07, height: size * 0.42)
                .offset(y: size * 0.30)
                .rotationEffect(.degrees(6))
            // Leaf
            Ellipse()
                .fill(light ? Color.white.opacity(0.85) : Color(red: 0.13, green: 0.77, blue: 0.37))
                .frame(width: size * 0.30, height: size * 0.14)
                .offset(x: size * 0.16, y: size * 0.22)
                .rotationEffect(.degrees(-28))
            // Petals
            ForEach(0..<8) { index in
                Ellipse()
                    .fill(colors[index % 2])
                    .frame(width: size * 0.20, height: size * 0.38)
                    .offset(y: -size * 0.24)
                    .rotationEffect(.degrees(Double(index) * 45))
            }
            // Flower center
            Circle()
                .fill(Color(red: 0.98, green: 0.80, blue: 0.08))
                .frame(width: size * 0.20, height: size * 0.20)
                .overlay(
                    Circle().stroke(Color(red: 0.08, green: 0.45, blue: 0.24), lineWidth: max(1, size * 0.02))
                )
        }
        .frame(width: size, height: size)
    }
}

// MARK: - Login, profile creation and recovery

struct LoginView: View {
    @ObservedObject var api: BankAPI

    @State private var username = "demo"
    @State private var cardNumber = "4556 1234 5678 9010"
    @State private var password = "demo1234"
    @State private var errorMessage: String?
    @State private var infoMessage: String?

    // Profile creation
    @State private var newDisplayName = ""
    @State private var newUsername = ""
    @State private var newPassword = ""
    @State private var newPasswordConfirmation = ""
    @State private var newQuestion = ""
    @State private var newAnswer = ""

    // Recovery
    @State private var recoveryUsername = ""
    @State private var recoveryQuestion = ""
    @State private var recoveryAnswer = ""
    @State private var recoveryNewPassword = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(spacing: 6) {
                        LifeBankLogo(size: 104)
                        Text("Life Bank")
                            .font(.title2)
                            .fontWeight(.bold)
                        Text("Your money, made simple.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 8)
                    .listRowBackground(Color.clear)
                }

                Section("Login") {
                    TextField("Bank card number", text: $cardNumber)
                        .keyboardType(.numberPad)
                        .textContentType(.creditCardNumber)
                    SecureField("Password", text: $password)
                        .textContentType(.password)
                    Button("Log in") {
                        Task { await logIn() }
                    }
                    .fontWeight(.semibold)
                    Text("Demo card: 4556 1234 5678 9010 · password demo1234")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Create a fictional profile") {
                    TextField("Display name", text: $newDisplayName)
                    TextField("Username", text: $newUsername)
                        .autocapitalization(.none)
                        .disableAutocorrection(true)
                    SecureField("Password (8+ characters)", text: $newPassword)
                        .textContentType(.newPassword)
                    SecureField("Confirm the password", text: $newPasswordConfirmation)
                        .textContentType(.newPassword)
                    TextField("Recovery question", text: $newQuestion)
                    TextField("Answer", text: $newAnswer)
                    Button("Create the profile") {
                        Task { await createProfile() }
                    }
                }

                Section("Forgot your password?") {
                    TextField("Username", text: $recoveryUsername)
                        .autocapitalization(.none)
                        .disableAutocorrection(true)
                    Button("See my question") {
                        Task { await showQuestion() }
                    }
                    if !recoveryQuestion.isEmpty {
                        Text("Question: \(recoveryQuestion)")
                            .fontWeight(.semibold)
                    }
                    TextField("Your answer", text: $recoveryAnswer)
                    SecureField("New password", text: $recoveryNewPassword)
                        .textContentType(.newPassword)
                    Button("Reset the password") {
                        Task { await resetPassword() }
                    }
                }

                Section {
                    Text("Server: \(Config.serverAddress)")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("The computer and the phone must be on the same Wi-Fi, and the mobile server must be running on the computer.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    if let infoMessage {
                        Text(infoMessage)
                            .font(.footnote)
                            .foregroundStyle(.green)
                    }
                }
            }
            .navigationTitle("Life Bank")
        }
        .alert(
            "Problem",
            isPresented: Binding(
                get: { errorMessage != nil },
                set: { if !$0 { errorMessage = nil } }
            )
        ) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(errorMessage ?? "")
        }
    }

    private func logIn() async {
        let digits = cardNumber.filter { $0.isNumber }
        guard digits.count >= 13 else {
            errorMessage = "Invalid card number: it must have at least 13 digits."
            return
        }
        do {
            try await api.loginWithCard(
                cardNumber: cardNumber,
                password: password
            )
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func createProfile() async {
        guard newPassword.count >= 8 else {
            errorMessage = "The password must be at least 8 characters long."
            return
        }
        guard newPassword == newPasswordConfirmation else {
            errorMessage = "The two passwords do not match."
            return
        }
        do {
            let created = try await api.createProfile(
                displayName: newDisplayName,
                username: newUsername,
                password: newPassword,
                question: newQuestion,
                answer: newAnswer
            )
            username = newUsername
            if let createdCard = created.cardNumber {
                cardNumber = createdCard
            }
            password = newPassword
            infoMessage = "Profile created. You can log in above with your new card."
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func showQuestion() async {
        do {
            recoveryQuestion = try await api.recoveryQuestion(
                username: recoveryUsername.trimmingCharacters(in: .whitespaces)
            )
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func resetPassword() async {
        do {
            try await api.resetPassword(
                username: recoveryUsername.trimmingCharacters(in: .whitespaces),
                answer: recoveryAnswer,
                newPassword: recoveryNewPassword
            )
            username = recoveryUsername
            password = recoveryNewPassword
            infoMessage = "Password reset. Log in with the new one."
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}

// MARK: - Main app (tabs)

struct MainView: View {
    @ObservedObject var api: BankAPI

    var body: some View {
        TabView {
            AccountsView(api: api)
                .tabItem { Label("Accounts", systemImage: "creditcard") }
            OperationsView(api: api)
                .tabItem { Label("Operations", systemImage: "arrow.left.arrow.right") }
            NewAccountView(api: api)
                .tabItem { Label("New account", systemImage: "plus.circle") }
            LoanView(api: api)
                .tabItem { Label("Loan", systemImage: "percent") }
            ConversionView(api: api)
                .tabItem { Label("Conversion", systemImage: "dollarsign.circle") }
        }
    }
}

// MARK: - Accounts and history

struct AccountsView: View {
    @ObservedObject var api: BankAPI
    @State private var selectedId: Int?
    @State private var operations: [Operation] = []
    @State private var errorMessage: String?

    private var totalCAD: Int {
        api.accounts.filter { $0.currency == "CAD" }.reduce(0) { $0 + $1.balanceCents }
    }
    private var totalUSD: Int {
        api.accounts.filter { $0.currency == "USD" }.reduce(0) { $0 + $1.balanceCents }
    }

    private var displayedCardBalance: String {
        if let selectedId,
           let account = api.accounts.first(where: { $0.id == selectedId }) {
            return account.balanceText()
        }
        return api.accounts.first?.balanceText() ?? "0"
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
                                LifeBankLogo(size: 36, light: true)
                                Text("Life Bank")
                                    .fontWeight(.bold)
                                Spacer()
                                Text("Debit")
                            }
                            Spacer()
                            Text(api.user?.maskedCardText ?? "•••• •••• ••••")
                                .font(.system(.title3, design: .monospaced))
                            HStack {
                                Text(api.displayName.uppercased())
                                Spacer()
                                Text(displayedCardBalance)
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
                    Text("Hello, \(api.displayName)")
                    Text("CAD total: \(formatMoney(totalCAD, currency: "CAD"))")
                    Text("USD total: \(formatMoney(totalUSD, currency: "USD"))")
                }

                Section("My accounts") {
                    if api.accounts.isEmpty {
                        Text("No account yet. Open one in the \"New account\" tab.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(api.accounts) { account in
                        Button {
                            selectedId = account.id
                        } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(account.name)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(.primary)
                                Text("\(account.typeLabel) · \(account.currency) · \(account.status)")
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                                Text(account.balanceText())
                                    .fontWeight(.bold)
                                    .foregroundStyle(account.isBlocked ? .secondary : .primary)
                            }
                        }
                        .listRowBackground(
                            account.id == selectedId ? Color.green.opacity(0.12) : Color.clear
                        )
                    }
                }

                Section("History of the selected account") {
                    if operations.isEmpty {
                        Text("No operation displayed for this account.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(operations.reversed()) { operation in
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(operation.isIncoming ? "+" : "-")\(formatMoney(operation.amountCents, currency: operation.currency)) — \(operation.description)")
                                .fontWeight(.medium)
                            Text("\(operation.date) · balance after: \(formatMoney(operation.balanceAfterCents, currency: operation.currency))")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }
            .navigationTitle("My accounts")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Leave") { api.logout() }
                }
            }
            .refreshable {
                try? await api.refresh()
            }
            .task {
                if selectedId == nil {
                    selectedId = api.accounts.first?.id
                }
            }
            .task(id: selectedId) {
                await loadHistory()
            }
        }
        .alert(
            "Problem",
            isPresented: Binding(
                get: { errorMessage != nil },
                set: { if !$0 { errorMessage = nil } }
            )
        ) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(errorMessage ?? "")
        }
    }

    private func loadHistory() async {
        guard let selectedId else {
            operations = []
            return
        }
        do {
            operations = try await api.history(accountId: selectedId)
        } catch {
            errorMessage = error.localizedDescription
            operations = []
        }
    }
}

// MARK: - Deposits, withdrawals, bills and transfers

struct OperationsView: View {
    @ObservedObject var api: BankAPI

    @State private var accountId: Int?
    @State private var amount = ""
    @State private var payee = ""
    @State private var reference = ""
    @State private var destinationId: Int?
    @State private var pendingAction: String?
    @State private var showConfirmation = false
    @State private var errorMessage: String?
    @State private var successMessage: String?

    private var selectedAccount: Account? {
        api.accounts.first { $0.id == accountId }
    }

    private var confirmationText: String {
        guard let selectedAccount, let pendingAction else { return "" }
        var text = "Amount: \(amount) \(selectedAccount.currency)\n"
        text += "Account: \(selectedAccount.name)\n"
        text += "Current balance: \(selectedAccount.balanceText())"
        if pendingAction == "bill" {
            text += "\nPayee: \(payee)"
        }
        if pendingAction == "transfer",
           let destination = api.accounts.first(where: { $0.id == destinationId }) {
            text += "\nDestination: \(destination.name) (\(destination.currency))"
            if destination.currency != selectedAccount.currency {
                text += "\nThe currencies differ: conversion at the fixed rate 1 USD = 1.36 CAD."
            }
        }
        return text
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Account and amount") {
                    if api.accounts.isEmpty {
                        Text("No account. Open one in the \"New account\" tab.")
                            .foregroundStyle(.secondary)
                    } else {
                        Picker("Account", selection: $accountId) {
                            ForEach(api.accounts) { account in
                                Text("\(account.name) (\(account.currency)) — \(account.balanceText())")
                                    .tag(Optional(account.id))
                            }
                        }
                        TextField("Amount, e.g. 25.50", text: $amount)
                            .keyboardType(.decimalPad)
                        HStack {
                            Button("Deposit") { askConfirmation("deposit") }
                            Spacer()
                            Button("Withdraw") { askConfirmation("withdraw") }
                        }
                    }
                }

                Section("Pay a bill") {
                    TextField("Payee, e.g. Hydro-Quebec", text: $payee)
                    TextField("Reference (optional)", text: $reference)
                    Button("Pay the bill") { askConfirmation("bill") }
                }

                Section {
                    Picker("Destination", selection: $destinationId) {
                        Text("Choose…").tag(Optional<Int>.none)
                        ForEach(api.accounts.filter { $0.id != accountId }) { account in
                            Text("\(account.name) (\(account.currency)) — \(account.balanceText())")
                                .tag(Optional(account.id))
                        }
                    }
                    Button("Transfer / convert") { askConfirmation("transfer") }
                    Text("If the currencies differ, the destination amount is converted automatically.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                } header: {
                    Text("Transfer between my accounts")
                }
            }
            .navigationTitle("Operations")
            .task {
                if accountId == nil {
                    accountId = api.accounts.first?.id
                }
            }
            .alert("Confirm the operation?", isPresented: $showConfirmation) {
                Button("Cancel", role: .cancel) { }
                Button("Confirm") {
                    Task { await execute() }
                }
            } message: {
                Text(confirmationText)
            }
            .alert(
                "Problem",
                isPresented: Binding(
                    get: { errorMessage != nil },
                    set: { if !$0 { errorMessage = nil } }
                )
            ) {
                Button("OK", role: .cancel) { }
            } message: {
                Text(errorMessage ?? "")
            }
            .alert(
                "Success",
                isPresented: Binding(
                    get: { successMessage != nil },
                    set: { if !$0 { successMessage = nil } }
                )
            ) {
                Button("OK", role: .cancel) { }
            } message: {
                Text(successMessage ?? "")
            }
        }
    }

    private func askConfirmation(_ action: String) {
        guard selectedAccount != nil else {
            errorMessage = "First choose an account."
            return
        }
        guard !amount.trimmingCharacters(in: .whitespaces).isEmpty else {
            errorMessage = "The amount is empty. Example: 25.50"
            return
        }
        if action == "bill", payee.trimmingCharacters(in: .whitespaces).isEmpty {
            errorMessage = "Enter the bill payee."
            return
        }
        if action == "transfer", destinationId == nil {
            errorMessage = "Choose a different destination account."
            return
        }
        pendingAction = action
        showConfirmation = true
    }

    private func execute() async {
        guard let selectedAccount, let pendingAction else { return }
        let cleanAmount = amount.trimmingCharacters(in: .whitespaces)
        do {
            let message: String
            switch pendingAction {
            case "deposit":
                message = try await api.deposit(accountId: selectedAccount.id, amount: cleanAmount)
            case "withdraw":
                message = try await api.withdraw(accountId: selectedAccount.id, amount: cleanAmount)
            case "bill":
                message = try await api.payBill(
                    accountId: selectedAccount.id,
                    amount: cleanAmount,
                    payee: payee,
                    reference: reference
                )
            case "transfer":
                guard let destinationId else {
                    errorMessage = "Choose a different destination account."
                    return
                }
                message = try await api.transfer(
                    sourceId: selectedAccount.id,
                    destinationId: destinationId,
                    amount: cleanAmount
                )
            default:
                message = "Operation successful."
            }
            successMessage = message
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}

// MARK: - Opening an account

struct NewAccountView: View {
    @ObservedObject var api: BankAPI

    @State private var name = ""
    @State private var accountType = "checking"
    @State private var currency = "CAD"
    @State private var deposit = ""
    @State private var errorMessage: String?
    @State private var successMessage: String?

    var body: some View {
        NavigationStack {
            Form {
                TextField("Name (empty = automatic name)", text: $name)
                Picker("Account type", selection: $accountType) {
                    Text("Checking account — limit 1,000.00").tag("checking")
                    Text("Savings account — min. 100.00, penalty 5.00").tag("savings")
                    Text("Student account — limit 500.00").tag("student")
                }
                Picker("Currency", selection: $currency) {
                    Text("CAD — Canadian dollars").tag("CAD")
                    Text("USD — US dollars").tag("USD")
                }
                TextField("Initial deposit (empty = 0)", text: $deposit)
                    .keyboardType(.decimalPad)
                Button("Open the account") {
                    Task { await open() }
                }
                if let successMessage {
                    Text(successMessage).foregroundStyle(.green)
                }
            }
            .navigationTitle("New account")
        }
        .alert("Problem", isPresented: $errorIsPresented) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(errorMessage ?? "")
        }
    }

    private var errorIsPresented: Binding<Bool> {
        Binding(
            get: { errorMessage != nil },
            set: { if !$0 { errorMessage = nil } }
        )
    }

    private func open() async {
        do {
            successMessage = try await api.openAccount(
                name: name,
                accountType: accountType,
                currency: currency,
                initialDeposit: deposit.trimmingCharacters(in: .whitespaces)
            )
            name = ""
            deposit = ""
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}

// MARK: - Loan simulator

struct LoanView: View {
    @ObservedObject var api: BankAPI

    @State private var principal = ""
    @State private var rate = ""
    @State private var term = ""
    @State private var simulation: LoanSimulation?
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            Form {
                TextField("Loan amount (CAD), e.g. 12000", text: $principal)
                    .keyboardType(.decimalPad)
                TextField("Annual rate in %, e.g. 12", text: $rate)
                    .keyboardType(.decimalPad)
                TextField("Term in months (6 to 120), e.g. 12", text: $term)
                    .keyboardType(.numberPad)
                Button("Calculate") {
                    Task { await calculate() }
                }

                if let simulation {
                    Section("Simulation result") {
                        Text("Planned monthly payment: \(formatMoney(simulation.monthlyPaymentCents, currency: "CAD"))")
                            .fontWeight(.semibold)
                        Text("Total interest: \(formatMoney(simulation.totalInterestCents, currency: "CAD"))")
                        Text("Total repayments: \(formatMoney(simulation.totalCents, currency: "CAD"))")
                        Button("Save this simulation") {
                            Task { await save() }
                        }
                    }

                    Section("First installments") {
                        ForEach(Array(simulation.schedule.prefix(6).enumerated()), id: \.offset) { _, installment in
                            Text("Month \(installment.month) — \(formatMoney(installment.paymentCents, currency: "CAD")) (interest \(formatMoney(installment.interestCents, currency: "CAD")))")
                                .font(.footnote)
                        }
                        if let last = simulation.schedule.last {
                            Text("Last installment (month \(last.month)): \(formatMoney(last.paymentCents, currency: "CAD"))")
                                .font(.footnote)
                        }
                    }
                }

                Text("Simulation only: no amount is deposited into the account.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .navigationTitle("Simulate a loan")
        }
        .alert("Problem", isPresented: $errorIsPresented) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(errorMessage ?? "")
        }
    }

    private var errorIsPresented: Binding<Bool> {
        Binding(
            get: { errorMessage != nil },
            set: { if !$0 { errorMessage = nil } }
        )
    }

    private func validMonths() throws -> Int {
        guard let months = Int(term.trimmingCharacters(in: .whitespaces)), (6...120).contains(months) else {
            throw ApiError.message("Invalid term: it must be between 6 and 120 months.")
        }
        return months
    }

    private func calculate() async {
        do {
            simulation = try await api.calculateLoan(
                principal: principal.trimmingCharacters(in: .whitespaces),
                rate: rate.trimmingCharacters(in: .whitespaces),
                months: try validMonths()
            )
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func save() async {
        do {
            try await api.saveLoan(
                principal: principal.trimmingCharacters(in: .whitespaces),
                rate: rate.trimmingCharacters(in: .whitespaces),
                months: try validMonths()
            )
            errorMessage = nil // simulation saved on the server side
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}

// MARK: - CAD/USD conversion

struct ConversionView: View {
    @ObservedObject var api: BankAPI

    @State private var direction = "CAD-USD"
    @State private var amount = ""
    @State private var result: String?
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            Form {
                Picker("Conversion direction", selection: $direction) {
                    Text("CAD → USD").tag("CAD-USD")
                    Text("USD → CAD").tag("USD-CAD")
                }
                TextField("Amount, e.g. 100.00", text: $amount)
                    .keyboardType(.decimalPad)
                Button("Convert (simulation)") {
                    Task { await convert() }
                }
                if let result {
                    Text(result).fontWeight(.semibold)
                }
                Text("Team's fixed rate: 1 USD = 1.36 CAD. To move money, use the \"Operations\" tab and choose two accounts with different currencies.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .navigationTitle("Conversion")
        }
        .alert("Problem", isPresented: $errorIsPresented) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(errorMessage ?? "")
        }
    }

    private var errorIsPresented: Binding<Bool> {
        Binding(
            get: { errorMessage != nil },
            set: { if !$0 { errorMessage = nil } }
        )
    }

    private func convert() async {
        let pieces = direction.split(separator: "-")
        guard pieces.count == 2 else { return }
        do {
            let response = try await api.convert(
                amount: amount.trimmingCharacters(in: .whitespaces),
                from: String(pieces[0]),
                to: String(pieces[1])
            )
            result = "\(formatMoney(response.amountCents, currency: response.from)) = \(formatMoney(response.convertedCents, currency: response.to)) (\(response.rate))"
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}
