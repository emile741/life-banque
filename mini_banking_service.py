#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fictional mini banking service — team Python project.

Team design choices
--------------------
* Interactive console interface, entirely in English.
* SQLite storage (a single database, queryable with SQL).
* Amounts are stored as integer cents in the database to avoid the
  rounding errors of floating-point numbers.
* A fixed conversion rate is used: 1 USD = 1.36 CAD.
* Transfers happen between accounts of the same profile. If the
  currencies differ, the destination amount is converted.
* The loan is a simulation: no amount is deposited into the account.
* Any invalid input is explained and asked again; the user can type
  "cancel" to go back to the menu without saving anything.

This program is only meant for a demonstration with fictional data.
Never enter a real password or personal information.
"""

from __future__ import annotations

import getpass
import hashlib
import re
import secrets
import sqlite3
import sys
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


# ---------------------------------------------------------------------------
# Constants chosen by the team
# ---------------------------------------------------------------------------

CAD_PER_USD = Decimal("1.36")        # 1 USD = 1.36 CAD
DEMO_CARD_NUMBER = "4556123456789010"  # fictional demonstration card
MAX_AMOUNT_CENTS = 100_000_000       # 1,000,000.00 per operation
MAX_LOAN_CENTS = 5_000_000           # 50,000.00
MAX_LOAN_RATE = Decimal("30")        # 30 % per year

# Rules specific to each account type.
# Amounts are in cents of the account currency.
ACCOUNT_RULES = {
    "checking": {
        "label": "Checking account",
        "debit_limit_cents": 100_000,      # 1,000.00 per operation
        "minimum_balance_cents": 0,
        "penalty_cents": 0,
    },
    "savings": {
        "label": "Savings account",
        "debit_limit_cents": 200_000,      # 2,000.00 per operation
        "minimum_balance_cents": 10_000,   # recommended minimum balance: 100.00
        "penalty_cents": 500,              # 5.00 penalty
    },
    "student": {
        "label": "Student account",
        "debit_limit_cents": 50_000,       # 500.00 per operation
        "minimum_balance_cents": 0,
        "penalty_cents": 0,
    },
}

CURRENCIES = {"CAD", "USD"}
ACCOUNT_STATUSES = {"active", "blocked"}

OPERATION_LABELS = {
    "deposit": "Deposit",
    "withdrawal": "Withdrawal",
    "bill_payment": "Bill payment",
    "transfer_out": "Transfer sent",
    "transfer_in": "Transfer received",
    "conversion_out": "Conversion sent",
    "conversion_in": "Conversion received",
}

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,20}$")
CANCEL_WORDS = {"cancel", "c", "quit"}


class UserCancelled(Exception):
    """The user cancelled the current step: nothing is saved."""


class InputExhausted(Exception):
    """The input source is exhausted (end of file, Ctrl+D, etc.)."""


class BankingError(ValueError):
    """Banking rule not respected: the operation must not be saved."""


# ---------------------------------------------------------------------------
# Models (classes chosen by the team)
# ---------------------------------------------------------------------------

@dataclass
class User:
    id: int
    username: str
    display_name: str
    card_number: str | None = None


@dataclass
class Account:
    id: int
    user_id: int
    name: str
    account_type: str
    currency: str
    balance_cents: int
    debit_limit_cents: int
    minimum_balance_cents: int
    penalty_cents: int
    status: str = "active"

    @property
    def type_label(self) -> str:
        return ACCOUNT_RULES[self.account_type]["label"]


@dataclass
class Operation:
    id: int
    account_id: int
    operation_type: str
    amount_cents: int
    balance_before_cents: int
    balance_after_cents: int
    description: str
    currency: str
    operation_date: str
    operation_group: str | None = None
    counterparty_name: str | None = None
    conversion_rate: str | None = None


@dataclass
class LoanInstallment:
    month: int
    interest_cents: int
    principal_cents: int
    payment_cents: int
    balance_after_cents: int


@dataclass
class LoanSimulation:
    principal_cents: int
    annual_rate_percent: Decimal
    term_months: int
    monthly_payment_cents: int
    total_interest_cents: int
    total_cents: int
    schedule: list[LoanInstallment]


# ---------------------------------------------------------------------------
# Money, hashing and normalization utilities
# ---------------------------------------------------------------------------

def format_money(cents: int, currency: str = "CAD") -> str:
    """Format cents as text, e.g. 123456 -> '1,234.56 CAD'."""
    sign = "-" if cents < 0 else ""
    value = abs(int(cents))
    dollars, remainder = divmod(value, 100)
    dollars_text = f"{dollars:,}"
    return f"{sign}{dollars_text}.{remainder:02d} {currency}"


def parse_amount_cents(text: str, *, allow_zero: bool = False) -> int:
    """
    Convert an input like "25.50", "25,50 $", "1,234.56" or "100 CAD"
    into cents. Raises ValueError with a clear message on error.
    """
    if text is None:
        raise ValueError("The amount is empty. Example: 25.50")
    raw = str(text).strip()
    if not raw:
        raise ValueError("The amount is empty. Example: 25.50")

    # Thousands separators and a currency symbol are accepted.
    cleaned = raw.replace("\u202f", "").replace("\u00a0", "").replace(" ", "")
    cleaned = cleaned.replace("$", "")
    cleaned = re.sub(r"(?i)(cad|usd)$", "", cleaned)
    cleaned = re.sub(r"(?i)^(cad|usd)", "", cleaned)

    # Accept both English (1,234.56) and French (1 234,56) notation.
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")

    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        raise ValueError(
            f"\"{raw}\" is not a valid amount. "
            "Enter a number only, for example 25.50."
        ) from None

    if not value.is_finite():
        raise ValueError("The amount must be a finite number. Example: 25.50.")

    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value != rounded:
        raise ValueError(
            "The amount must have at most two decimals. Example: 25.50."
        )

    cents = int(rounded * 100)
    if cents < 0 or (cents == 0 and not allow_zero):
        raise ValueError("The amount must be greater than zero. Example: 25.50.")
    if cents > MAX_AMOUNT_CENTS:
        raise ValueError(
            "The amount exceeds the allowed limit of "
            f"{format_money(MAX_AMOUNT_CENTS)}. Try again with a smaller amount."
        )
    return cents


def convert_cents(amount_cents: int, source_currency: str, target_currency: str) -> int:
    """Convert cents using the fixed rate 1 USD = 1.36 CAD."""
    if source_currency not in CURRENCIES or target_currency not in CURRENCIES:
        raise BankingError(
            "Currency not supported. Choose CAD or USD."
        )
    if amount_cents < 0:
        raise BankingError("The amount to convert cannot be negative.")
    if source_currency == target_currency:
        return int(amount_cents)

    amount = Decimal(amount_cents)
    if source_currency == "USD" and target_currency == "CAD":
        converted = amount * CAD_PER_USD
    else:  # CAD -> USD
        converted = amount / CAD_PER_USD
    return int(converted.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _hash_secret(secret: str) -> str:
    """Hash a password or an answer with a random salt."""
    salt = secrets.token_bytes(16)
    derivation = hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), salt, 200_000
    )
    return f"{salt.hex()}${derivation.hex()}"


def _verify_secret(secret: str, fingerprint: str) -> bool:
    try:
        salt_hex, derivation_hex = fingerprint.split("$", 1)
        salt = bytes.fromhex(salt_hex)
    except (ValueError, AttributeError):
        return False
    derivation = hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), salt, 200_000
    )
    return secrets.compare_digest(derivation.hex(), derivation_hex)


def _normalize_answer(answer: str) -> str:
    """Normalize a recovery answer: lowercase, without accents."""
    text = unicodedata.normalize("NFKD", str(answer).strip().lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .!?")


def normalize_card_number(card_number: str) -> str:
    """Keep only the digits of an entered card number."""
    return re.sub(r"\D", "", str(card_number or ""))


def format_card_number(card_number: str) -> str:
    """Put a card number in groups of four: 4556 1234 5678 9010."""
    digits = normalize_card_number(card_number)
    return " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))


def mask_card_number(card_number: str) -> str:
    """Mask everything except the last four digits: •••• •••• •••• 9010."""
    digits = normalize_card_number(card_number)
    if len(digits) <= 4:
        return "••••"
    last = digits[-4:]
    masked_groups = ["••••"] * ((len(digits) - 4 + 3) // 4)
    return " ".join(masked_groups + [last])


# ---------------------------------------------------------------------------
# Loan simulation (pure calculation, no money moves)
# ---------------------------------------------------------------------------

def calculate_loan(
    principal_cents: int,
    annual_rate_percent: Decimal,
    term_months: int,
) -> LoanSimulation:
    if principal_cents <= 0:
        raise BankingError("The loan amount must be greater than zero.")
    if principal_cents > MAX_LOAN_CENTS:
        raise BankingError(
            "The simulated loan exceeds the allowed limit of "
            f"{format_money(MAX_LOAN_CENTS)}."
        )
    if annual_rate_percent < 0 or annual_rate_percent > MAX_LOAN_RATE:
        raise BankingError(
            "The annual rate must be between 0 and "
            f"{MAX_LOAN_RATE} %. Example: 6.5."
        )
    if term_months < 6 or term_months > 120:
        raise BankingError("The loan term must be between 6 and 120 months.")

    monthly_rate = (annual_rate_percent / Decimal("100")) / Decimal("12")
    principal = Decimal(principal_cents)

    if monthly_rate == 0:
        monthly_payment = int(
            (principal / term_months).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
    else:
        factor = (Decimal("1") + monthly_rate) ** term_months
        payment = principal * monthly_rate * factor / (factor - Decimal("1"))
        monthly_payment = int(payment.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    balance = principal_cents
    schedule: list[LoanInstallment] = []
    total_interest = 0
    total = 0
    for month in range(1, term_months + 1):
        interest = int(
            (Decimal(balance) * monthly_rate).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        if month == term_months:
            principal_part = balance
        else:
            principal_part = monthly_payment - interest
            if principal_part <= 0:
                raise BankingError(
                    "The computed monthly payment does not cover the interest. "
                    "Try again with a longer term."
                )
            if principal_part > balance:
                principal_part = balance
        payment = interest + principal_part
        balance -= principal_part
        total_interest += interest
        total += payment
        schedule.append(
            LoanInstallment(month, interest, principal_part, payment, balance)
        )

    return LoanSimulation(
        principal_cents=principal_cents,
        annual_rate_percent=annual_rate_percent,
        term_months=term_months,
        monthly_payment_cents=monthly_payment,
        total_interest_cents=total_interest,
        total_cents=total,
        schedule=schedule,
    )


# ---------------------------------------------------------------------------
# Service layer: banking rules + SQLite access
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    card_number TEXT,
    password_hash TEXT NOT NULL,
    recovery_question TEXT NOT NULL,
    recovery_answer_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (account_type IN ('checking', 'savings', 'student')),
    currency TEXT NOT NULL CHECK (currency IN ('CAD', 'USD')),
    balance_cents INTEGER NOT NULL CHECK (balance_cents >= 0),
    debit_limit_cents INTEGER NOT NULL CHECK (debit_limit_cents > 0),
    minimum_balance_cents INTEGER NOT NULL CHECK (minimum_balance_cents >= 0),
    penalty_cents INTEGER NOT NULL CHECK (penalty_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'blocked')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    operation_type TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    balance_before_cents INTEGER NOT NULL CHECK (balance_before_cents >= 0),
    balance_after_cents INTEGER NOT NULL CHECK (balance_after_cents >= 0),
    description TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (currency IN ('CAD', 'USD')),
    operation_date TEXT NOT NULL,
    operation_group TEXT,
    counterparty_name TEXT,
    conversion_rate TEXT
);

CREATE TABLE IF NOT EXISTS loan_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    annual_rate_percent TEXT NOT NULL,
    term_months INTEGER NOT NULL CHECK (term_months >= 6 AND term_months <= 120),
    monthly_payment_cents INTEGER NOT NULL CHECK (monthly_payment_cents >= 0),
    total_interest_cents INTEGER NOT NULL CHECK (total_interest_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    simulation_date TEXT NOT NULL
);
"""


class Bank:
    """Banking rules and persistence. Knows nothing about the interface."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        if self.db_path.parent != Path(""):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()
        self._ensure_card_column()
        self._create_demo_data_if_empty()

    def close(self) -> None:
        self.conn.close()

    def _ensure_card_column(self) -> None:
        """Add the card column to databases created before this feature."""
        columns = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(users)")
        }
        if "card_number" not in columns:
            with self.conn:
                self.conn.execute(
                    "ALTER TABLE users ADD COLUMN card_number TEXT"
                )
        with self.conn:
            self.conn.execute(
                "UPDATE users SET card_number = ? "
                "WHERE username = 'demo' "
                "AND (card_number IS NULL OR card_number = '')",
                (DEMO_CARD_NUMBER,),
            )

    # -- object factories ----------------------------------------------

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> Account:
        return Account(
            id=row["id"],
            user_id=row["user_id"],
            name=row["name"],
            account_type=row["account_type"],
            currency=row["currency"],
            balance_cents=row["balance_cents"],
            debit_limit_cents=row["debit_limit_cents"],
            minimum_balance_cents=row["minimum_balance_cents"],
            penalty_cents=row["penalty_cents"],
            status=row["status"],
        )

    @staticmethod
    def _row_to_operation(row: sqlite3.Row) -> Operation:
        return Operation(
            id=row["id"],
            account_id=row["account_id"],
            operation_type=row["operation_type"],
            amount_cents=row["amount_cents"],
            balance_before_cents=row["balance_before_cents"],
            balance_after_cents=row["balance_after_cents"],
            description=row["description"],
            currency=row["currency"],
            operation_date=row["operation_date"],
            operation_group=row["operation_group"],
            counterparty_name=row["counterparty_name"],
            conversion_rate=row["conversion_rate"],
        )

    def _account_or_error(
        self, account_id: int, user_id: int | None = None
    ) -> Account:
        row = self.conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        if row is None:
            raise BankingError(
                "Account not found. Choose an account from the displayed list."
            )
        account = self._row_to_account(row)
        if user_id is not None and account.user_id != user_id:
            raise BankingError(
                "This account does not belong to your profile. Choose one of your accounts."
            )
        return account

    # -- fictional demonstration data -----------------------------------

    def _create_demo_data_if_empty(self) -> None:
        count = self.conn.execute(
            "SELECT COUNT(*) AS n FROM users"
        ).fetchone()["n"]
        if count:
            return

        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO users
                    (username, display_name, card_number, password_hash,
                     recovery_question, recovery_answer_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "demo",
                    "Mary Demo",
                    DEMO_CARD_NUMBER,
                    _hash_secret("demo1234"),
                    "What is your favorite color?",
                    _hash_secret(_normalize_answer("blue")),
                    date.today().isoformat(),
                ),
            )
            user_id = cursor.lastrowid

            demo_accounts = [
                # (name, type, currency, initial balance, status)
                ("Main account", "checking", "CAD", 125_000, "active"),
                ("Project savings", "savings", "CAD", 300_000, "active"),
                ("USD account", "checking", "USD", 42_000, "active"),
                ("Old student account", "student", "CAD", 7_500, "blocked"),
            ]
            for name, account_type, currency, balance, status in demo_accounts:
                rules = ACCOUNT_RULES[account_type]
                cursor = self.conn.execute(
                    """
                    INSERT INTO accounts
                        (user_id, name, account_type, currency, balance_cents,
                         debit_limit_cents, minimum_balance_cents, penalty_cents,
                         status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        name,
                        account_type,
                        currency,
                        balance,
                        rules["debit_limit_cents"],
                        rules["minimum_balance_cents"],
                        rules["penalty_cents"],
                        status,
                        date.today().isoformat(),
                    ),
                )
                account_id = cursor.lastrowid
                self.conn.execute(
                    """
                    INSERT INTO operations
                        (account_id, operation_type, amount_cents,
                         balance_before_cents, balance_after_cents, description,
                         currency, operation_date)
                    VALUES (?, 'deposit', ?, 0, ?, ?, ?, ?)
                    """,
                    (
                        account_id,
                        balance,
                        balance,
                        "Initial demonstration deposit",
                        currency,
                        date.today().isoformat(),
                    ),
                )

    # -- profiles, login and recovery ------------------------------------

    def username_exists(self, username: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE",
            (username.strip(),),
        ).fetchone()
        return row is not None

    def create_user(
        self,
        username: str,
        display_name: str,
        password: str,
        recovery_question: str,
        recovery_answer: str,
    ) -> User:
        username = username.strip()
        display_name = display_name.strip()
        recovery_question = recovery_question.strip()

        if not USERNAME_RE.match(username):
            raise BankingError(
                "Invalid username: 3 to 20 characters among "
                "letters, digits, period, hyphen and underscore. "
                "Example: mary.tremblay"
            )
        if len(display_name) < 2 or len(display_name) > 50:
            raise BankingError("The display name must be between 2 and 50 characters.")
        if len(password) < 8:
            raise BankingError("The password must be at least 8 characters long.")
        if len(recovery_question) < 8:
            raise BankingError(
                "The recovery question must be at least 8 characters long. "
                "Example: What is your favorite color?"
            )
        if len(_normalize_answer(recovery_answer)) < 2:
            raise BankingError("The recovery answer is too short.")

        # Unique fictional card assigned to the new profile (demo only).
        card_number = None
        for _ in range(20):
            candidate = "4556" + "".join(
                str(secrets.randbelow(10)) for _ in range(12)
            )
            exists = self.conn.execute(
                "SELECT 1 FROM users WHERE card_number = ?",
                (candidate,),
            ).fetchone()
            if exists is None:
                card_number = candidate
                break
        if card_number is None:
            raise BankingError("Could not generate a unique card number. Try again.")

        try:
            with self.conn:
                cursor = self.conn.execute(
                    """
                    INSERT INTO users
                        (username, display_name, card_number, password_hash,
                         recovery_question, recovery_answer_hash, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        username,
                        display_name,
                        card_number,
                        _hash_secret(password),
                        recovery_question,
                        _hash_secret(_normalize_answer(recovery_answer)),
                        date.today().isoformat(),
                    ),
                )
        except sqlite3.IntegrityError:
            raise BankingError(
                f"The username \"{username}\" is already taken. "
                "Choose another one."
            ) from None

        return User(
            cursor.lastrowid, username, display_name, card_number
        )

    def authenticate(self, username: str, password: str) -> User | None:
        row = self.conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
            (username.strip(),),
        ).fetchone()
        if row is None:
            return None
        if not _verify_secret(password, row["password_hash"]):
            return None
        return User(
            row["id"],
            row["username"],
            row["display_name"],
            row["card_number"],
        )

    def authenticate_by_card(
        self, card_number: str, password: str
    ) -> User | None:
        """
        Login like a real banking app:
        card number (spaces and dashes ignored) + password.
        """
        digits = normalize_card_number(card_number)
        if not (13 <= len(digits) <= 19):
            return None
        row = self.conn.execute(
            "SELECT * FROM users WHERE card_number = ?",
            (digits,),
        ).fetchone()
        if row is None:
            return None
        if not _verify_secret(password, row["password_hash"]):
            return None
        return User(
            row["id"],
            row["username"],
            row["display_name"],
            row["card_number"],
        )

    def user_by_id(self, user_id: int) -> User | None:
        row = self.conn.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return None
        return User(
            row["id"],
            row["username"],
            row["display_name"],
            row["card_number"],
        )

    def recovery_question_for(self, username: str) -> str | None:
        row = self.conn.execute(
            "SELECT recovery_question FROM users "
            "WHERE username = ? COLLATE NOCASE",
            (username.strip(),),
        ).fetchone()
        return row["recovery_question"] if row else None

    def verify_recovery_answer(self, username: str, answer: str) -> bool:
        row = self.conn.execute(
            "SELECT recovery_answer_hash FROM users "
            "WHERE username = ? COLLATE NOCASE",
            (username.strip(),),
        ).fetchone()
        if row is None:
            return False
        return _verify_secret(
            _normalize_answer(answer), row["recovery_answer_hash"]
        )

    def change_password(self, username: str, new_password: str) -> None:
        if len(new_password) < 8:
            raise BankingError("The password must be at least 8 characters long.")
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE users SET password_hash = ? "
                "WHERE username = ? COLLATE NOCASE",
                (_hash_secret(new_password), username.strip()),
            )
        if cursor.rowcount == 0:
            raise BankingError("Profile not found: check the username.")

    # -- accounts --------------------------------------------------------

    def list_accounts(self, user_id: int) -> list[Account]:
        rows = self.conn.execute(
            "SELECT * FROM accounts WHERE user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()
        return [self._row_to_account(row) for row in rows]

    def open_account(
        self,
        user_id: int,
        name: str,
        account_type: str,
        currency: str,
        initial_deposit_cents: int = 0,
    ) -> Account:
        name = name.strip()
        currency = currency.strip().upper()
        if account_type not in ACCOUNT_RULES:
            raise BankingError(
                "Unknown account type. Choose: checking, savings or student."
            )
        if currency not in CURRENCIES:
            raise BankingError("Currency not supported. Choose CAD or USD.")
        if not name or len(name) > 30:
            raise BankingError("The account name must be 1 to 30 characters long.")
        if initial_deposit_cents < 0:
            raise BankingError("The initial deposit cannot be negative.")
        if initial_deposit_cents > MAX_AMOUNT_CENTS:
            raise BankingError("The initial deposit exceeds the allowed limit.")

        rules = ACCOUNT_RULES[account_type]
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO accounts
                    (user_id, name, account_type, currency, balance_cents,
                     debit_limit_cents, minimum_balance_cents, penalty_cents,
                     status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                """,
                (
                    user_id,
                    name,
                    account_type,
                    currency,
                    initial_deposit_cents,
                    rules["debit_limit_cents"],
                    rules["minimum_balance_cents"],
                    rules["penalty_cents"],
                    date.today().isoformat(),
                ),
            )
            account_id = cursor.lastrowid
            if initial_deposit_cents > 0:
                self.conn.execute(
                    """
                    INSERT INTO operations
                        (account_id, operation_type, amount_cents,
                         balance_before_cents, balance_after_cents, description,
                         currency, operation_date)
                    VALUES (?, 'deposit', ?, 0, ?, 'Initial deposit', ?, ?)
                    """,
                    (
                        account_id,
                        initial_deposit_cents,
                        initial_deposit_cents,
                        currency,
                        date.today().isoformat(),
                    ),
                )
        return self._account_or_error(account_id, user_id)

    # -- debit rules (funds, limit, penalty) -----------------------------

    def compute_debit(
        self, account: Account, amount_cents: int
    ) -> tuple[int, int, int]:
        """
        Return (penalty, total debit, balance after) for a debit of the
        requested amount. Raises BankingError without changing anything
        if the withdrawal is impossible.
        """
        if amount_cents <= 0:
            raise BankingError("The amount must be greater than zero.")
        if account.status != "active":
            raise BankingError(
                f"The account \"{account.name}\" is blocked. You can view "
                "its balance and history, but no operation is allowed."
            )
        if amount_cents > account.debit_limit_cents:
            raise BankingError(
                "The amount exceeds the per-operation limit of this account: "
                f"{format_money(account.debit_limit_cents, account.currency)}. "
                "Try again with a smaller amount or type \"cancel\"."
            )
        if amount_cents > account.balance_cents:
            raise BankingError(
                "Insufficient funds: this account contains "
                f"{format_money(account.balance_cents, account.currency)}. "
                "Try again with a smaller amount or type \"cancel\"."
            )

        after_without_penalty = account.balance_cents - amount_cents
        penalty = 0
        if (
            account.penalty_cents > 0
            and after_without_penalty < account.minimum_balance_cents
        ):
            penalty = account.penalty_cents
        if penalty and after_without_penalty - penalty < 0:
            raise BankingError(
                "Insufficient funds to cover the amount and the "
                f"{format_money(penalty, account.currency)} penalty tied to the "
                f"minimum balance of {format_money(account.minimum_balance_cents, account.currency)}. "
                "Try again with a smaller amount or type \"cancel\"."
            )
        return penalty, amount_cents + penalty, after_without_penalty - penalty

    def _record_operation(
        self,
        account_id: int,
        operation_type: str,
        amount_cents: int,
        balance_before: int,
        balance_after: int,
        description: str,
        currency: str,
        operation_group: str | None = None,
        counterparty_name: str | None = None,
        conversion_rate: str | None = None,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO operations
                (account_id, operation_type, amount_cents, balance_before_cents,
                 balance_after_cents, description, currency, operation_date,
                 operation_group, counterparty_name, conversion_rate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_id,
                operation_type,
                amount_cents,
                balance_before,
                balance_after,
                description,
                currency,
                date.today().isoformat(),
                operation_group,
                counterparty_name,
                conversion_rate,
            ),
        )
        return cursor.lastrowid

    def _operation_by_id(self, operation_id: int) -> Operation:
        row = self.conn.execute(
            "SELECT * FROM operations WHERE id = ?", (operation_id,)
        ).fetchone()
        if row is None:  # should never happen inside the transaction
            raise BankingError("Operation not found after saving.")
        return self._row_to_operation(row)

    # -- regular operations ----------------------------------------------

    def deposit(
        self, account_id: int, amount_cents: int, user_id: int | None = None
    ) -> Operation:
        if amount_cents <= 0:
            raise BankingError("The deposit amount must be greater than zero.")
        with self.conn:
            account = self._account_or_error(account_id, user_id)
            if account.status != "active":
                raise BankingError(
                    f"The account \"{account.name}\" is blocked: no deposit is allowed."
                )
            after = account.balance_cents + amount_cents
            self.conn.execute(
                "UPDATE accounts SET balance_cents = ? WHERE id = ?",
                (after, account_id),
            )
            operation_id = self._record_operation(
                account_id, "deposit", amount_cents,
                account.balance_cents, after, "Cash deposit", account.currency,
            )
        return self._operation_by_id(operation_id)

    def withdraw(
        self, account_id: int, amount_cents: int, user_id: int | None = None
    ) -> Operation:
        with self.conn:
            account = self._account_or_error(account_id, user_id)
            _penalty, total_debited, after = self.compute_debit(account, amount_cents)
            self.conn.execute(
                "UPDATE accounts SET balance_cents = ? WHERE id = ?",
                (after, account_id),
            )
            operation_id = self._record_operation(
                account_id, "withdrawal", total_debited,
                account.balance_cents, after, "Teller withdrawal", account.currency,
            )
        return self._operation_by_id(operation_id)

    def pay_bill(
        self,
        account_id: int,
        amount_cents: int,
        payee: str,
        reference: str = "",
        user_id: int | None = None,
    ) -> Operation:
        payee = payee.strip()
        reference = reference.strip()
        if not payee or len(payee) > 50:
            raise BankingError(
                "The bill payee name must be 1 to 50 characters long."
            )
        if len(reference) > 30:
            raise BankingError("The bill reference must be at most 30 characters.")
        description = f"Bill payment to {payee}"
        if reference:
            description += f" (ref. {reference})"

        with self.conn:
            account = self._account_or_error(account_id, user_id)
            _penalty, total_debited, after = self.compute_debit(account, amount_cents)
            self.conn.execute(
                "UPDATE accounts SET balance_cents = ? WHERE id = ?",
                (after, account_id),
            )
            operation_id = self._record_operation(
                account_id, "bill_payment", total_debited,
                account.balance_cents, after, description, account.currency,
                counterparty_name=payee,
            )
        return self._operation_by_id(operation_id)

    def transfer(
        self,
        source_account_id: int,
        destination_account_id: int,
        source_amount_cents: int,
        user_id: int | None = None,
        *,
        outgoing_type: str = "transfer_out",
        incoming_type: str = "transfer_in",
        outgoing_label: str = "Transfer to",
        incoming_label: str = "Transfer received from",
    ) -> tuple[Operation, Operation]:
        """
        Atomic transfer between two accounts of the same profile. If the
        currencies differ, the destination amount is converted with the
        team's fixed rate.
        """
        if source_account_id == destination_account_id:
            raise BankingError(
                "The destination account must be different from the source account."
            )
        if source_amount_cents <= 0:
            raise BankingError("The transfer amount must be greater than zero.")

        with self.conn:
            source = self._account_or_error(source_account_id, user_id)
            destination = self._account_or_error(
                destination_account_id, user_id
            )
            _penalty, _total, source_after = self.compute_debit(
                source, source_amount_cents
            )
            if destination.status != "active":
                raise BankingError(
                    f"The destination account \"{destination.name}\" is blocked: "
                    "the transfer is cancelled and no balance was changed."
                )

            destination_amount = convert_cents(
                source_amount_cents, source.currency, destination.currency
            )
            if destination_amount <= 0:
                raise BankingError(
                    "The converted amount would be zero in the destination "
                    "currency. Increase the amount or type \"cancel\"."
                )

            destination_after = destination.balance_cents + destination_amount
            group = uuid.uuid4().hex
            rate = (
                str(CAD_PER_USD)
                if source.currency != destination.currency
                else None
            )

            self.conn.execute(
                "UPDATE accounts SET balance_cents = ? WHERE id = ?",
                (source_after, source.id),
            )
            self.conn.execute(
                "UPDATE accounts SET balance_cents = ? WHERE id = ?",
                (destination_after, destination.id),
            )
            source_operation = self._record_operation(
                source.id, outgoing_type, source_amount_cents,
                source.balance_cents, source_after,
                f"{outgoing_label} {destination.name}",
                source.currency, operation_group=group,
                counterparty_name=destination.name, conversion_rate=rate,
            )
            destination_operation = self._record_operation(
                destination.id, incoming_type, destination_amount,
                destination.balance_cents, destination_after,
                f"{incoming_label} {source.name}",
                destination.currency, operation_group=group,
                counterparty_name=source.name, conversion_rate=rate,
            )
        return (
            self._operation_by_id(source_operation),
            self._operation_by_id(destination_operation),
        )

    def history(self, account_id: int, limit: int = 50) -> list[Operation]:
        rows = self.conn.execute(
            """
            SELECT * FROM operations
            WHERE account_id = ?
            ORDER BY operation_date DESC, id DESC
            LIMIT ?
            """,
            (account_id, limit),
        ).fetchall()
        return [self._row_to_operation(row) for row in rows]

    def save_loan_simulation(
        self, user_id: int, simulation: LoanSimulation
    ) -> int:
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO loan_applications
                    (user_id, amount_cents, annual_rate_percent,
                     term_months, monthly_payment_cents, total_interest_cents,
                     total_cents, simulation_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    simulation.principal_cents,
                    str(simulation.annual_rate_percent),
                    simulation.term_months,
                    simulation.monthly_payment_cents,
                    simulation.total_interest_cents,
                    simulation.total_cents,
                    date.today().isoformat(),
                ),
            )
        return cursor.lastrowid


# ---------------------------------------------------------------------------
# Interactive interface
# ---------------------------------------------------------------------------

def _console_password(prompt: str) -> str:
    """Hide the password on a real terminal, otherwise read a line."""
    if sys.stdin.isatty():
        try:
            return getpass.getpass(prompt)
        except (EOFError, KeyboardInterrupt):
            raise
        except Exception:
            return input(prompt)
    return input(prompt)


class BankingInterface:
    """The user's journey, step by step."""

    def __init__(self, bank: Bank, input_fn=input, output_fn=print, password_fn=None):
        self.bank = bank
        self.input_fn = input_fn
        self.output_fn = output_fn
        self.password_fn = password_fn or _console_password

    # -- validated input primitives --------------------------------------

    def _read(self, prompt: str) -> str:
        try:
            return self.input_fn(prompt)
        except EOFError:
            raise InputExhausted() from None

    def _check_cancel(self, text: str) -> str:
        if text.strip().lower() in CANCEL_WORDS:
            raise UserCancelled()
        return text

    def ask_text(
        self,
        prompt: str,
        *,
        min_length: int = 1,
        max_length: int = 80,
        example: str = "",
        required: bool = True,
    ) -> str:
        while True:
            raw = self._read(prompt)
            self._check_cancel(raw)
            text = raw.strip()
            if not text and not required:
                return ""
            if len(text) < min_length or len(text) > max_length:
                example_text = f" Example: {example}" if example else ""
                self.output_fn(
                    f"Invalid input: enter {min_length} to {max_length} "
                    f"characters (an empty field or spaces only is not accepted)."
                    f"{example_text} Type \"cancel\" to go back to the menu."
                )
                continue
            return text

    def ask_password(self, prompt: str, *, confirmation: bool = False) -> str:
        while True:
            try:
                raw = self.password_fn(prompt)
            except EOFError:
                raise InputExhausted() from None
            self._check_cancel(str(raw))
            if len(str(raw)) < 8:
                self.output_fn(
                    "Password too short: it must be at least 8 characters. "
                    "Try again, or type \"cancel\" to go back to the menu."
                )
                continue
            if not confirmation:
                return str(raw)
            second = self.password_fn("Confirm the password: ")
            self._check_cancel(str(second))
            if str(second) != str(raw):
                self.output_fn(
                    "The two passwords do not match. "
                    "Type them again, or type \"cancel\"."
                )
                continue
            return str(raw)

    def ask_amount(
        self,
        prompt: str,
        *,
        allow_zero: bool = False,
        maximum_cents: int = MAX_AMOUNT_CENTS,
    ) -> int:
        while True:
            raw = self._read(prompt)
            self._check_cancel(raw)
            try:
                amount = parse_amount_cents(raw, allow_zero=allow_zero)
            except ValueError as error:
                self.output_fn(f"Invalid amount: {error}")
                continue
            if amount > maximum_cents:
                self.output_fn(
                    "Amount too high: the limit for this step is "
                    f"{format_money(maximum_cents)}. Try again with a smaller "
                    "amount, or type \"cancel\"."
                )
                continue
            return amount

    def ask_int(self, prompt: str, minimum: int, maximum: int) -> int:
        while True:
            raw = self._read(prompt)
            self._check_cancel(raw)
            try:
                value = int(raw.strip())
            except ValueError:
                self.output_fn(
                    f"Invalid input: \"{raw.strip()}\" is not a whole number. "
                    f"Enter an integer from {minimum} to {maximum}, for example {minimum}. "
                    "Type \"cancel\" to go back to the menu."
                )
                continue
            if value < minimum or value > maximum:
                self.output_fn(
                    f"Value out of range: enter between {minimum} and {maximum} inclusive. "
                    "Type \"cancel\" to go back to the menu."
                )
                continue
            return value

    def ask_rate_percent(self, prompt: str) -> Decimal:
        while True:
            raw = self._read(prompt)
            self._check_cancel(raw)
            cleaned = raw.strip().replace(" ", "").replace(",", ".")
            try:
                rate = Decimal(cleaned)
                if not rate.is_finite():
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                self.output_fn(
                    f"Invalid rate: \"{raw.strip()}\" is not a number. "
                    "Enter an annual percentage, for example 6.5."
                )
                continue
            if rate < 0 or rate > MAX_LOAN_RATE:
                self.output_fn(
                    f"Rate out of range: it must be between 0 and {MAX_LOAN_RATE} %. "
                    "Example: 6.5. Type \"cancel\" to go back to the menu."
                )
                continue
            return rate

    def ask_choice(self, prompt: str, options: dict[str, str]) -> str:
        for key, label in options.items():
            self.output_fn(f"  {key}. {label}")
        while True:
            raw = self._read(prompt)
            self._check_cancel(raw)
            choice = raw.strip().lower()
            if choice in options:
                return choice
            keys = ", ".join(options)
            self.output_fn(
                f"Invalid choice: \"{raw.strip()}\". Choose among: {keys}. "
                "Type \"cancel\" to go back to the menu."
            )

    def confirm(self, summary: str) -> bool:
        self.output_fn("")
        self.output_fn(summary)
        while True:
            raw = self._read("Confirm? (y/n): ")
            self._check_cancel(raw)
            answer = raw.strip().lower()
            if answer in {"y", "yes"}:
                return True
            if answer in {"n", "no"}:
                return False
            self.output_fn("Answer \"y\" to confirm or \"n\" to cancel the operation.")

    # -- login, profile creation and recovery ----------------------------

    def run(self) -> None:
        while True:
            self.output_fn("")
            self.output_fn("=" * 52)
            self.output_fn("  FICTIONAL MINI BANKING SERVICE")
            self.output_fn("=" * 52)
            try:
                choice = self.ask_choice(
                    "What do you want to do? ",
                    {
                        "1": "Log in",
                        "2": "Create a profile",
                        "3": "Recover my access (forgot password)",
                        "0": "Quit",
                    },
                )
                if choice == "0":
                    self.output_fn("Goodbye! Thanks for using the demo bank.")
                    return
                if choice == "1":
                    user = self._login()
                elif choice == "2":
                    self._create_profile()
                    user = None
                else:
                    self._recover_access()
                    user = None
            except UserCancelled:
                self.output_fn("Action cancelled: back to the menu. No data was changed.")
                continue

            if user is not None:
                self._session_menu(user)

    def _login(self) -> User | None:
        for attempt in range(1, 4):
            username = self.ask_text(
                "Username: ", min_length=1, max_length=20
            )
            password = self.ask_password("Password: ")
            user = self.bank.authenticate(username, password)
            if user is not None:
                self.output_fn(f"Welcome, {user.display_name}!")
                return user
            remaining = 3 - attempt
            self.output_fn(
                "Invalid username or password. "
                + (
                    f"You have {remaining} attempt(s) left."
                    if remaining
                    else "Login refused after 3 failures. "
                    "You can try again or use access recovery."
                )
            )
        return None

    def _create_profile(self) -> None:
        self.output_fn("\n--- Creating a fictional profile ---")
        display_name = self.ask_text(
            "Display name: ", min_length=2, max_length=50, example="Mary Tremblay"
        )

        while True:
            username = self.ask_text(
                "Username (3 to 20 characters): ",
                min_length=3,
                max_length=20,
                example="mary.tremblay",
            )
            if not USERNAME_RE.match(username):
                self.output_fn(
                    "Invalid username: use only letters, "
                    "digits, periods, hyphens and underscores (no spaces). "
                    "Example: mary.tremblay"
                )
                continue
            if self.bank.username_exists(username):
                self.output_fn(
                    f"The username \"{username}\" is already taken. "
                    "Choose another one, or type \"cancel\"."
                )
                continue
            break

        password = self.ask_password(
            "Fictional password (8 characters minimum): ", confirmation=True
        )
        question = self.ask_text(
            "Made-up recovery question: ",
            min_length=8,
            max_length=120,
            example="What is your favorite color?",
        )
        answer = self.ask_text(
            "Answer to the recovery question: ",
            min_length=2,
            max_length=80,
        )

        summary = (
            "Summary of the profile to create:\n"
            f"  Display name: {display_name}\n"
            f"  Username: {username}\n"
            "  (the password will never be displayed)"
        )
        if not self.confirm(summary):
            self.output_fn("Creation cancelled: no profile was saved.")
            return

        try:
            self.bank.create_user(
                username, display_name, password, question, answer
            )
        except BankingError as error:
            self.output_fn(f"Profile not created: {error}")
            return
        self.output_fn(
            f"Profile \"{username}\" created successfully. Log in now."
        )

    def _recover_access(self) -> None:
        self.output_fn("\n--- Fictional access recovery ---")
        question = None
        username = ""
        for _ in range(3):
            username = self.ask_text(
                "Username of the profile to recover: ",
                min_length=1,
                max_length=20,
            )
            question = self.bank.recovery_question_for(username)
            if question is not None:
                break
            self.output_fn(
                "No profile has this username. Check the spelling "
                "and try again, or type \"cancel\" to go back to the menu."
            )
        if question is None:
            self.output_fn("Recovery cancelled after 3 unknown usernames.")
            return

        self.output_fn(f"Recovery question: {question}")
        for attempt in range(1, 4):
            answer = self.ask_text(
                "Your answer: ", min_length=1, max_length=80
            )
            if self.bank.verify_recovery_answer(username, answer):
                break
            remaining = 3 - attempt
            self.output_fn(
                "Incorrect answer. "
                + (
                    f"You have {remaining} attempt(s) left."
                    if remaining
                    else "Recovery refused after 3 failures."
                )
            )
        else:
            return

        new = self.ask_password(
            "New fictional password (8 characters minimum): ",
            confirmation=True,
        )
        self.bank.change_password(username, new)
        self.output_fn(
            "Password reset successfully. Log in with the new one."
        )

    # -- logged-in session ------------------------------------------------

    def _session_menu(self, user: User) -> None:
        while True:
            self.output_fn("")
            self.output_fn(f"--- {user.display_name}'s session ---")
            try:
                choice = self.ask_choice(
                    "What do you want to do? ",
                    {
                        "1": "View my accounts and balances",
                        "2": "Open an account",
                        "3": "View an account's history",
                        "4": "Deposit money",
                        "5": "Withdraw money",
                        "6": "Pay a bill",
                        "7": "Transfer between my accounts",
                        "8": "Simulate a loan",
                        "9": "Convert CAD/USD dollars",
                        "10": "Log out",
                    },
                )
                if choice == "10":
                    self.output_fn("Session closed. See you soon!")
                    return
                actions = {
                    "1": self._show_accounts,
                    "2": self._open_account,
                    "3": self._view_history,
                    "4": self._deposit,
                    "5": self._withdraw,
                    "6": self._pay_bill,
                    "7": self._transfer,
                    "8": self._simulate_loan,
                    "9": self._convert,
                }
                actions[choice](user)
            except UserCancelled:
                self.output_fn(
                    "Operation cancelled: back to the menu. "
                    "No confirmed data was lost."
                )
            except BankingError as error:
                self.output_fn(f"Action impossible: {error}")

    def _visible_accounts(self, user: User) -> list[Account]:
        return self.bank.list_accounts(user.id)

    def _print_account_line(self, number: int, account: Account) -> None:
        self.output_fn(
            f"  {number}. {account.name} — {account.type_label} ({account.currency}): "
            f"{format_money(account.balance_cents, account.currency)}"
        )
        self.output_fn(
            f"     status: {account.status} | per-operation limit: "
            f"{format_money(account.debit_limit_cents, account.currency)} | "
            f"minimum balance: {format_money(account.minimum_balance_cents, account.currency)}"
        )

    def _show_accounts(self, user: User) -> None:
        accounts = self._visible_accounts(user)
        self.output_fn("\nYour accounts:")
        if not accounts:
            self.output_fn("  No account yet. Choose \"Open an account\".")
            return
        for number, account in enumerate(accounts, start=1):
            self._print_account_line(number, account)
        total_cad = sum(a.balance_cents for a in accounts if a.currency == "CAD")
        total_usd = sum(a.balance_cents for a in accounts if a.currency == "USD")
        self.output_fn(
            f"CAD total: {format_money(total_cad, 'CAD')} | "
            f"USD total: {format_money(total_usd, 'USD')}"
        )

    def _choose_account(
        self,
        user: User,
        *,
        for_operation: bool = False,
        currency: str | None = None,
        exclude_id: int | None = None,
        context: str = "your account",
    ) -> Account | None:
        accounts = [
            a
            for a in self._visible_accounts(user)
            if (currency is None or a.currency == currency) and a.id != exclude_id
        ]
        if not accounts:
            details = []
            if currency:
                details.append(f"in {currency}")
            self.output_fn(
                "No account available here"
                + (f" ({' '.join(details)})" if details else "")
                + ". First open an account of that type (menu 2), then try again."
            )
            return None

        self.output_fn(f"\nChoose {context}:")
        for number, account in enumerate(accounts, start=1):
            self._print_account_line(number, account)

        while True:
            raw = self._read(f"Account number (1 to {len(accounts)}): ")
            self._check_cancel(raw)
            try:
                number = int(raw.strip())
            except ValueError:
                self.output_fn(
                    f"Invalid input: \"{raw.strip()}\" is not a number. "
                    f"Enter a number from 1 to {len(accounts)}, or type \"cancel\"."
                )
                continue
            if number < 1 or number > len(accounts):
                self.output_fn(
                    f"Number out of range: choose between 1 and {len(accounts)}, "
                    "or type \"cancel\"."
                )
                continue
            account = accounts[number - 1]
            break

        if for_operation and account.status != "active":
            self.output_fn(
                f"Blocked account: \"{account.name}\" cannot be used for this "
                "operation. Its balance and history remain viewable."
            )
            return None
        return account

    def _validate_debit_with_input(
        self, account: Account, amount_prompt: str
    ) -> tuple[int, int, int, int]:
        """Ask for the amount again as long as it breaks the account rules."""
        while True:
            amount = self.ask_amount(amount_prompt)
            try:
                penalty, total, after = self.bank.compute_debit(account, amount)
            except BankingError as error:
                self.output_fn(str(error))
                continue
            return amount, penalty, total, after

    def _debit_summary(
        self,
        title: str,
        account: Account,
        amount: int,
        penalty: int,
        after: int,
        details: str = "",
    ) -> str:
        lines = [
            f"{title}:",
            f"  Account: {account.name} ({account.currency})",
            f"  Requested amount: {format_money(amount, account.currency)}",
        ]
        if penalty:
            lines.append(
                f"  Penalty (balance below the minimum): "
                f"{format_money(penalty, account.currency)}"
            )
        if details:
            lines.append(f"  {details}")
        lines.append(f"  Current balance: {format_money(account.balance_cents, account.currency)}")
        lines.append(f"  Balance after the operation: {format_money(after, account.currency)}")
        return "\n".join(lines)

    # -- opening and viewing ------------------------------------------------

    def _open_account(self, user: User) -> None:
        self.output_fn("\n--- Opening an account ---")
        chosen_type = self.ask_choice(
            "Account type: ",
            {
                "1": "Checking account (limit 1,000.00 per operation, no fees)",
                "2": "Savings account (limit 2,000.00, minimum balance 100.00, penalty 5.00)",
                "3": "Student account (limit 500.00, no fees)",
            },
        )
        account_type = {"1": "checking", "2": "savings", "3": "student"}[chosen_type]
        rules = ACCOUNT_RULES[account_type]

        chosen_currency = self.ask_choice(
            "Account currency: ", {"1": "Canadian dollars (CAD)", "2": "US dollars (USD)"}
        )
        currency = "CAD" if chosen_currency == "1" else "USD"

        default_name = f"{rules['label']} {currency}"
        while True:
            raw = self._read(f"Account name [{default_name}]: ")
            self._check_cancel(raw)
            name = raw.strip() or default_name
            if len(name) > 30:
                self.output_fn("Name too long: 30 characters maximum. Try again or type \"cancel\".")
                continue
            break

        deposit_amount = self.ask_amount(
            "Initial deposit (0 to open without a deposit): ", allow_zero=True
        )
        summary = (
            "Opening summary:\n"
            f"  Name: {name}\n"
            f"  Type: {rules['label']}\n"
            f"  Currency: {currency}\n"
            f"  Initial deposit: {format_money(deposit_amount, currency)}\n"
            f"  Per-operation limit: {format_money(rules['debit_limit_cents'], currency)}\n"
            f"  Minimum balance: {format_money(rules['minimum_balance_cents'], currency)}"
            + (
                f" | penalty: {format_money(rules['penalty_cents'], currency)}"
                if rules["penalty_cents"]
                else ""
            )
        )
        if not self.confirm(summary):
            self.output_fn("Opening cancelled: no account was created.")
            return
        account = self.bank.open_account(
            user.id, name, account_type, currency, deposit_amount
        )
        self.output_fn(
            f"Account \"{account.name}\" opened successfully. Balance: "
            f"{format_money(account.balance_cents, account.currency)}."
        )

    def _view_history(self, user: User) -> None:
        account = self._choose_account(
            user, for_operation=False, context="the account to view"
        )
        if account is None:
            return
        operations = self.bank.history(account.id, limit=50)
        self.output_fn(
            f"\nHistory of \"{account.name}\" (current balance: "
            f"{format_money(account.balance_cents, account.currency)}):"
        )
        if not operations:
            self.output_fn("  No operation recorded for this account.")
            return
        for operation in reversed(operations):
            label = OPERATION_LABELS.get(
                operation.operation_type, operation.operation_type
            )
            sign = "+" if operation.operation_type in {
                "deposit", "transfer_in", "conversion_in"
            } else "-"
            self.output_fn(
                f"  {operation.operation_date} | {label} | "
                f"{operation.description} | "
                f"{sign}{format_money(operation.amount_cents, operation.currency)} | "
                f"balance after: {format_money(operation.balance_after_cents, operation.currency)}"
            )

    # -- deposits, withdrawals and bills -------------------------------------

    def _deposit(self, user: User) -> None:
        account = self._choose_account(
            user, for_operation=True, context="the account to credit"
        )
        if account is None:
            return
        amount = self.ask_amount("Amount to deposit: ")
        after = account.balance_cents + amount
        summary = (
            "Deposit summary:\n"
            f"  Account: {account.name} ({account.currency})\n"
            f"  Deposited amount: {format_money(amount, account.currency)}\n"
            f"  Current balance: {format_money(account.balance_cents, account.currency)}\n"
            f"  Balance after the deposit: {format_money(after, account.currency)}"
        )
        if not self.confirm(summary):
            self.output_fn("Deposit cancelled: no amount was added.")
            return
        operation = self.bank.deposit(account.id, amount, user.id)
        self.output_fn(
            f"Deposit successful. New balance: "
            f"{format_money(operation.balance_after_cents, account.currency)}."
        )

    def _withdraw(self, user: User) -> None:
        account = self._choose_account(
            user, for_operation=True, context="the account to debit"
        )
        if account is None:
            return
        amount, penalty, _total, after = self._validate_debit_with_input(
            account, "Amount to withdraw: "
        )
        summary = self._debit_summary("Withdrawal summary", account, amount, penalty, after)
        if not self.confirm(summary):
            self.output_fn("Withdrawal cancelled: the balance is unchanged.")
            return
        operation = self.bank.withdraw(account.id, amount, user.id)
        self.output_fn(
            f"Withdrawal successful. New balance: "
            f"{format_money(operation.balance_after_cents, account.currency)}."
        )

    def _pay_bill(self, user: User) -> None:
        account = self._choose_account(
            user, for_operation=True, context="the account to debit"
        )
        if account is None:
            return
        payee = self.ask_text(
            "Bill payee (e.g. Hydro-Quebec): ",
            min_length=1,
            max_length=50,
        )
        while True:
            raw = self._read("Bill reference (empty if none): ")
            self._check_cancel(raw)
            reference = raw.strip()
            if len(reference) > 30:
                self.output_fn("Reference too long: 30 characters maximum. Try again or type \"cancel\".")
                continue
            break
        amount, penalty, _total, after = self._validate_debit_with_input(
            account, "Bill amount: "
        )
        details = f"Payee: {payee}"
        if reference:
            details += f" | Reference: {reference}"
        summary = self._debit_summary(
            "Bill payment summary", account, amount, penalty, after, details
        )
        if not self.confirm(summary):
            self.output_fn("Payment cancelled: the balance is unchanged.")
            return
        operation = self.bank.pay_bill(
            account.id, amount, payee, reference, user.id
        )
        self.output_fn(
            f"Bill paid successfully. New balance: "
            f"{format_money(operation.balance_after_cents, account.currency)}."
        )

    # -- transfers and conversions ---------------------------------------------

    def _transfer(self, user: User) -> None:
        source = self._choose_account(
            user, for_operation=True, context="the source account"
        )
        if source is None:
            return
        destination = self._choose_account(
            user,
            for_operation=True,
            exclude_id=source.id,
            context="the destination account",
        )
        if destination is None:
            return

        amount, penalty, _total, source_after = self._validate_debit_with_input(
            source, f"Amount to transfer (in {source.currency}): "
        )
        destination_amount = convert_cents(amount, source.currency, destination.currency)
        destination_after = destination.balance_cents + destination_amount

        lines = [
            "Transfer summary:",
            f"  Source: {source.name} ({source.currency}) — {format_money(amount, source.currency)}",
            f"  Destination: {destination.name} ({destination.currency}) — "
            f"{format_money(destination_amount, destination.currency)} received",
        ]
        if source.currency != destination.currency:
            lines.append(
                f"  Rate used: 1 USD = {CAD_PER_USD} CAD "
                "(conversion fees: none)"
            )
        if penalty:
            lines.append(
                f"  Penalty on the source: {format_money(penalty, source.currency)}"
            )
        lines.append(
            f"  Source balance after: {format_money(source_after, source.currency)}"
        )
        lines.append(
            f"  Destination balance after: {format_money(destination_after, destination.currency)}"
        )
        if not self.confirm("\n".join(lines)):
            self.output_fn("Transfer cancelled: no balance was changed.")
            return

        source_op, destination_op = self.bank.transfer(
            source.id, destination.id, amount, user.id
        )
        self.output_fn(
            "Transfer successful. "
            f"Source: {format_money(source_op.balance_after_cents, source.currency)} | "
            f"Destination: {format_money(destination_op.balance_after_cents, destination.currency)}."
        )

    def _convert(self, user: User) -> None:
        self.output_fn(
            f"\nTeam's fixed rate: 1 USD = {CAD_PER_USD} CAD."
        )
        mode = self.ask_choice(
            "What do you want to do? ",
            {
                "1": "Simulate a conversion only",
                "2": "Make a conversion between two of my accounts",
            },
        )
        direction = self.ask_choice(
            "Conversion direction: ",
            {"1": "CAD → USD", "2": "USD → CAD"},
        )
        if direction == "1":
            source_currency, target_currency = "CAD", "USD"
        else:
            source_currency, target_currency = "USD", "CAD"

        amount = self.ask_amount(f"Amount to convert (in {source_currency}): ")
        converted = convert_cents(amount, source_currency, target_currency)
        self.output_fn(
            f"Result: {format_money(amount, source_currency)} = "
            f"{format_money(converted, target_currency)} "
            f"(rate: 1 USD = {CAD_PER_USD} CAD)."
        )
        if mode == "1":
            self.output_fn("Simulation only: no balance was changed.")
            return

        source = self._choose_account(
            user,
            for_operation=True,
            currency=source_currency,
            context=f"the source account in {source_currency}",
        )
        if source is None:
            return
        destination = self._choose_account(
            user,
            for_operation=True,
            currency=target_currency,
            exclude_id=source.id,
            context=f"the destination account in {target_currency}",
        )
        if destination is None:
            return

        _penalty, _total, source_after = self.bank.compute_debit(source, amount)
        destination_after = destination.balance_cents + converted
        summary = (
            "Conversion between accounts summary:\n"
            f"  Source: {source.name} — debits {format_money(amount, source_currency)}\n"
            f"  Destination: {destination.name} — receives {format_money(converted, target_currency)}\n"
            f"  Source balance after: {format_money(source_after, source_currency)}\n"
            f"  Destination balance after: {format_money(destination_after, target_currency)}"
        )
        if not self.confirm(summary):
            self.output_fn("Conversion cancelled: no balance was changed.")
            return
        source_op, destination_op = self.bank.transfer(
            source.id,
            destination.id,
            amount,
            user.id,
            outgoing_type="conversion_out",
            incoming_type="conversion_in",
            outgoing_label="Conversion to",
            incoming_label="Conversion received from",
        )
        self.output_fn(
            "Conversion done. "
            f"Source: {format_money(source_op.balance_after_cents, source_currency)} | "
            f"Destination: {format_money(destination_op.balance_after_cents, target_currency)}."
        )

    # -- loan (simulation) -------------------------------------------------------

    def _simulate_loan(self, user: User) -> None:
        self.output_fn("\n--- Loan simulator (simulation only) ---")
        principal = self.ask_amount(
            "Loan amount to simulate (in CAD, maximum 50,000.00): ",
            maximum_cents=MAX_LOAN_CENTS,
        )
        rate = self.ask_rate_percent("Annual rate in % (0 to 30): ")
        term = self.ask_int("Term in months (6 to 120, e.g. 24): ", 6, 120)

        try:
            simulation = calculate_loan(principal, rate, term)
        except BankingError as error:
            self.output_fn(f"Simulation impossible: {error}")
            return

        self.output_fn(
            f"Simulated loan: {format_money(principal, 'CAD')} at {rate} % per year "
            f"over {term} months."
        )
        self.output_fn(f"Planned monthly payment: {format_money(simulation.monthly_payment_cents, 'CAD')}")
        self.output_fn(f"Planned total interest: {format_money(simulation.total_interest_cents, 'CAD')}")
        self.output_fn(f"Total repayments: {format_money(simulation.total_cents, 'CAD')}")
        self.output_fn("First installments (month | interest | principal | payment | balance):")
        for installment in simulation.schedule[:6]:
            self.output_fn(
                f"  {installment.month} | {format_money(installment.interest_cents, 'CAD')} | "
                f"{format_money(installment.principal_cents, 'CAD')} | "
                f"{format_money(installment.payment_cents, 'CAD')} | "
                f"{format_money(installment.balance_after_cents, 'CAD')}"
            )
        last = simulation.schedule[-1]
        self.output_fn(
            f"Last installment (month {last.month}): payment "
            f"{format_money(last.payment_cents, 'CAD')}, final balance "
            f"{format_money(last.balance_after_cents, 'CAD')}."
        )

        if self.confirm("Save this simulation to your profile? (No amount will be deposited into the account.)"):
            self.bank.save_loan_simulation(user.id, simulation)
            self.output_fn("Simulation saved.")
        else:
            self.output_fn("Simulation not saved.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Fictional and interactive mini banking service (demonstration)."
    )
    parser.add_argument(
        "--db",
        default=str(Path(__file__).with_name("bank.db")),
        help="Path to the SQLite file (default: bank.db next to the program).",
    )
    arguments = parser.parse_args(argv)

    database_existed = Path(arguments.db).exists()
    bank = Bank(arguments.db)
    if not database_existed:
        print("New database created with the fictional demonstration profile:")
        print("  username: demo    password: demo1234")
        print("  recovery: \"What is your favorite color?\" -> blue")
    interface = BankingInterface(bank)
    try:
        interface.run()
    except (KeyboardInterrupt, InputExhausted):
        print(
            "\nProgram interrupted. No operation in progress "
            "was saved."
        )
    finally:
        bank.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
