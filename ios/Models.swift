import Foundation

// MARK: - Models matching the mobile server's JSON responses

struct User: Codable, Identifiable {
    let id: Int
    let username: String
    let displayName: String
    let cardNumber: String?
    let maskedCardNumber: String?

    /// Masked number shown on the app's bank card (•••• … 9010).
    var maskedCardText: String {
        if let maskedCardNumber { return maskedCardNumber }
        guard let cardNumber else { return "••••" }
        let digits = cardNumber.filter { $0.isNumber }
        guard digits.count > 4 else { return "••••" }
        return "•••• •••• •••• \(digits.suffix(4))"
    }
}

struct Account: Codable, Identifiable, Hashable {
    let id: Int
    let name: String
    let accountType: String
    let typeLabel: String
    let currency: String
    let balanceCents: Int
    let debitLimitCents: Int
    let minimumBalanceCents: Int
    let penaltyCents: Int
    let status: String

    var isBlocked: Bool { status == "blocked" }

    func balanceText() -> String {
        return formatMoney(balanceCents, currency: currency)
    }
}

struct Operation: Codable, Identifiable {
    let id: Int
    let accountId: Int
    let type: String
    let amountCents: Int
    let balanceAfterCents: Int
    let description: String
    let currency: String
    let date: String

    var isIncoming: Bool {
        type == "deposit" || type == "transfer_in" || type == "conversion_in"
    }
}

struct Installment: Codable {
    let month: Int
    let interestCents: Int
    let principalCents: Int
    let paymentCents: Int
    let balanceAfterCents: Int
}

struct LoanSimulation: Codable {
    let principalCents: Int
    let annualRatePercent: String
    let termMonths: Int
    let monthlyPaymentCents: Int
    let totalInterestCents: Int
    let totalCents: Int
    let schedule: [Installment]
}

// MARK: - Complete server responses

struct LoginResponse: Decodable {
    let token: String
    let user: User
    let accounts: [Account]
}

struct AccountsResponse: Decodable {
    let accounts: [Account]
}

struct HistoryResponse: Decodable {
    let operations: [Operation]
}

struct OperationResponse: Decodable {
    let ok: Bool?
    let message: String?
    let accounts: [Account]?
    let account: Account?
}

struct UserResponse: Decodable {
    let user: User
}

struct QuestionResponse: Decodable {
    let question: String
}

struct LoanResponse: Decodable {
    let simulation: LoanSimulation
}

struct ConversionResponse: Decodable {
    let amountCents: Int
    let convertedCents: Int
    let from: String
    let to: String
    let rate: String
}

struct ErrorResponse: Decodable {
    let error: String
}

// MARK: - Money formatting (amounts arrive in cents)

func formatMoney(_ cents: Int, currency: String) -> String {
    let formatter = NumberFormatter()
    formatter.numberStyle = .currency
    formatter.currencyCode = currency
    formatter.locale = Locale(identifier: "en_CA")
    let value = Double(cents) / 100.0
    return formatter.string(from: NSNumber(value: value)) ?? "\(value) \(currency)"
}
