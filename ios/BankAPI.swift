import Foundation

enum ApiError: LocalizedError {
    case message(String)

    var errorDescription: String? {
        switch self {
        case .message(let text):
            return text
        }
    }
}

/// Client of the mobile server (`mobile_server.py`).
/// All banking rules stay checked on the server side:
/// the iOS app only presents and sends requests.
@MainActor
final class BankAPI: ObservableObject {
    @Published var user: User?
    @Published var accounts: [Account] = []
    @Published var token: String? {
        didSet {
            if let token {
                UserDefaults.standard.set(token, forKey: "lifeBankToken")
            } else {
                UserDefaults.standard.removeObject(forKey: "lifeBankToken")
            }
        }
    }

    init() {
        self.token = UserDefaults.standard.string(forKey: "lifeBankToken")
    }

    var displayName: String {
        user?.displayName ?? "Session"
    }

    // MARK: - Generic request

    private func request<T: Decodable>(
        _ path: String,
        method: String = "GET",
        body: [String: Any]? = nil
    ) async throws -> T {
        guard let url = URL(string: Config.serverAddress + path) else {
            throw ApiError.message("Invalid server address: \(Config.serverAddress)")
        }
        var urlRequest = URLRequest(url: url)
        urlRequest.httpMethod = method
        urlRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let token {
            urlRequest.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        if let body {
            urlRequest.httpBody = try JSONSerialization.data(withJSONObject: body)
        }

        let (data, response) = try await URLSession.shared.data(for: urlRequest)
        guard let httpResponse = response as? HTTPURLResponse else {
            throw ApiError.message("The server did not respond.")
        }
        guard (200...299).contains(httpResponse.statusCode) else {
            if let error = try? JSONDecoder().decode(ErrorResponse.self, from: data) {
                throw ApiError.message(error.error)
            }
            throw ApiError.message("Server error \(httpResponse.statusCode).")
        }
        return try JSONDecoder().decode(T.self, from: data)
    }

    // MARK: - Session

    func restoreSession() async {
        guard token != nil else { return }
        do {
            let response: AccountsResponse = try await request("/api/accounts")
            accounts = response.accounts
        } catch {
            // Expired token: go back to the login screen.
            token = nil
            user = nil
            accounts = []
        }
    }

    func login(username: String, password: String) async throws {
        let response: LoginResponse = try await request(
            "/api/login",
            method: "POST",
            body: ["username": username, "password": password]
        )
        applyLogin(response)
    }

    /// Login from the first page of a real banking app:
    /// bank card number + password.
    func loginWithCard(cardNumber: String, password: String) async throws {
        let response: LoginResponse = try await request(
            "/api/login",
            method: "POST",
            body: ["cardNumber": cardNumber, "password": password]
        )
        applyLogin(response)
    }

    private func applyLogin(_ response: LoginResponse) {
        token = response.token
        user = response.user
        accounts = response.accounts
    }

    func logout() {
        // The token is simply forgotten on the device.
        // (The demonstration server will close the session on expiration.)
        token = nil
        user = nil
        accounts = []
    }

    func createProfile(
        displayName: String,
        username: String,
        password: String,
        question: String,
        answer: String
    ) async throws -> User {
        let response: UserResponse = try await request(
            "/api/create-profile",
            method: "POST",
            body: [
                "displayName": displayName,
                "username": username,
                "password": password,
                "question": question,
                "answer": answer,
            ]
        )
        return response.user
    }

    func recoveryQuestion(username: String) async throws -> String {
        let response: QuestionResponse = try await request(
            "/api/recover/question",
            method: "POST",
            body: ["username": username]
        )
        return response.question
    }

    func resetPassword(
        username: String,
        answer: String,
        newPassword: String
    ) async throws {
        let _: OperationResponse = try await request(
            "/api/recover/reset",
            method: "POST",
            body: [
                "username": username,
                "answer": answer,
                "newPassword": newPassword,
            ]
        )
    }

    // MARK: - Accounts and operations

    func refresh() async throws {
        let response: AccountsResponse = try await request("/api/accounts")
        accounts = response.accounts
    }

    func history(accountId: Int) async throws -> [Operation] {
        let response: HistoryResponse = try await request(
            "/api/accounts/\(accountId)/history?limit=50"
        )
        return response.operations
    }

    @discardableResult
    private func operation(_ path: String, body: [String: Any]) async throws -> String {
        let response: OperationResponse = try await request(path, method: "POST", body: body)
        if let accounts = response.accounts {
            self.accounts = accounts
        }
        return response.message ?? "Operation successful."
    }

    func deposit(accountId: Int, amount: String) async throws -> String {
        try await operation("/api/deposit", body: ["accountId": accountId, "amount": amount])
    }

    func withdraw(accountId: Int, amount: String) async throws -> String {
        try await operation("/api/withdraw", body: ["accountId": accountId, "amount": amount])
    }

    func payBill(
        accountId: Int,
        amount: String,
        payee: String,
        reference: String
    ) async throws -> String {
        try await operation(
            "/api/pay-bill",
            body: [
                "accountId": accountId,
                "amount": amount,
                "payee": payee,
                "reference": reference,
            ]
        )
    }

    func transfer(sourceId: Int, destinationId: Int, amount: String) async throws -> String {
        try await operation(
            "/api/transfer",
            body: ["sourceId": sourceId, "destinationId": destinationId, "amount": amount]
        )
    }

    func openAccount(
        name: String,
        accountType: String,
        currency: String,
        initialDeposit: String
    ) async throws -> String {
        try await operation(
            "/api/accounts",
            body: [
                "name": name,
                "accountType": accountType,
                "currency": currency,
                "initialDeposit": initialDeposit.isEmpty ? "0" : initialDeposit,
            ]
        )
    }

    // MARK: - Loan and conversion

    func calculateLoan(principal: String, rate: String, months: Int) async throws -> LoanSimulation {
        let response: LoanResponse = try await request(
            "/api/loan/calculate",
            method: "POST",
            body: ["principal": principal, "annualRatePercent": rate, "months": months]
        )
        return response.simulation
    }

    func saveLoan(principal: String, rate: String, months: Int) async throws {
        let _: LoanResponse = try await request(
            "/api/loan/save",
            method: "POST",
            body: ["principal": principal, "annualRatePercent": rate, "months": months]
        )
    }

    func convert(amount: String, from: String, to: String) async throws -> ConversionResponse {
        try await request(
            "/api/convert",
            method: "POST",
            body: ["amount": amount, "from": from, "to": to]
        )
    }
}
