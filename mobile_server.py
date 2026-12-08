#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Server for the mobile / iOS version of the fictional mini banking service.

The phone version is a web app (iPhone-compatible through Safari)
served by this small Python server, with no external dependency.
It reuses the same banking engine and the same SQLite database as
the console program: a single source of truth for the rules.

Launch (on the computer, on the same Wi-Fi network as the phone):

    python3 mobile_server.py --host 0.0.0.0 --port 8000

Then, on the iPhone: open the displayed address in Safari, then
Share → "Add to Home Screen" to install it as an app.

Warning: fictional demonstration over local HTTP. Do not expose this
server to the Internet and never enter real data into it.
"""

from __future__ import annotations

import argparse
import json
import secrets
import socket
import threading
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mini_banking_service import (
    CAD_PER_USD,
    Bank,
    BankingError,
    calculate_loan,
    convert_cents,
    format_card_number,
    mask_card_number,
    parse_amount_cents,
)

BASE_DIR = Path(__file__).resolve().parent
MOBILE_DIR = BASE_DIR / "mobile"

# Only one access to the database at a time: enough and safe for a demo.
LOCK = threading.RLock()
SESSIONS: dict[str, int] = {}  # token -> user id

STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/logo.png": ("logo.png", "image/png"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def account_to_dict(account) -> dict:
    return {
        "id": account.id,
        "name": account.name,
        "accountType": account.account_type,
        "typeLabel": account.type_label,
        "currency": account.currency,
        "balanceCents": account.balance_cents,
        "debitLimitCents": account.debit_limit_cents,
        "minimumBalanceCents": account.minimum_balance_cents,
        "penaltyCents": account.penalty_cents,
        "status": account.status,
    }


def user_to_dict(user) -> dict:
    data = {
        "id": user.id,
        "username": user.username,
        "displayName": user.display_name,
    }
    if getattr(user, "card_number", None):
        data["cardNumber"] = format_card_number(user.card_number)
        data["maskedCardNumber"] = mask_card_number(user.card_number)
    return data


def operation_to_dict(operation) -> dict:
    return {
        "id": operation.id,
        "accountId": operation.account_id,
        "type": operation.operation_type,
        "amountCents": operation.amount_cents,
        "balanceAfterCents": operation.balance_after_cents,
        "description": operation.description,
        "currency": operation.currency,
        "date": operation.operation_date,
    }


class Handler(BaseHTTPRequestHandler):
    # --------------------------------------------------------------
    # Utilities
    # --------------------------------------------------------------

    def log_message(self, format, *args):  # silent during the demo
        pass

    def send_json(self, status: int, data: dict) -> None:
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Invalid message: the sent format is not understood.")
        if not isinstance(data, dict):
            raise ApiError(400, "Invalid message: a JSON object is expected.")
        return data

    def token(self) -> str | None:
        header = self.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return None

    def logged_in_user_id(self) -> int:
        token = self.token()
        if not token or token not in SESSIONS:
            raise ApiError(401, "Session expired or not logged in. Log in again.")
        return SESSIONS[token]

    @staticmethod
    def required_field(body: dict, name: str) -> str:
        value = body.get(name)
        if value is None or str(value).strip() == "":
            raise ApiError(400, f"Missing field: \"{name}\" is required.")
        return str(value).strip()

    @staticmethod
    def amount_from(body: dict, field: str = "amount", allow_zero: bool = False) -> int:
        if field not in body or str(body.get(field, "")).strip() == "":
            raise ApiError(400, "The amount is empty. Example: 25.50")
        try:
            return parse_amount_cents(str(body[field]), allow_zero=allow_zero)
        except ValueError as error:
            raise ApiError(400, str(error)) from None

    @staticmethod
    def int_from(body: dict, field: str) -> int:
        value = body.get(field)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ApiError(400, f"The field \"{field}\" must be a whole number.")
        return value

    def with_bank(self, function):
        """Open the database, run the operation, then close it."""
        with LOCK:
            bank = Bank(self.server.db_path)
            try:
                return function(bank)
            finally:
                bank.close()

    # --------------------------------------------------------------
    # GET requests
    # --------------------------------------------------------------

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/health":
                self.send_json(200, {"ok": True})
                return
            if path == "/api/accounts":
                self.send_json(200, self._list_accounts())
                return
            if path.startswith("/api/accounts/") and path.endswith("/history"):
                self.send_json(200, self._history(path))
                return
            if path in STATIC_FILES:
                self._serve_static(path)
                return
            self.send_json(404, {"error": "Page or address not found."})
        except ApiError as error:
            self.send_json(error.status, {"error": error.message})
        except BankingError as error:
            self.send_json(400, {"error": str(error)})
        except Exception as error:  # never crash the phone screen
            self.send_json(500, {"error": f"Internal error: {error}"})

    def _serve_static(self, path: str) -> None:
        name, content_type = STATIC_FILES[path]
        file = MOBILE_DIR / name
        if not file.is_file():
            self.send_json(404, {"error": "Application file not found."})
            return
        content = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _list_accounts(self) -> dict:
        user_id = self.logged_in_user_id()

        def action(bank: Bank):
            accounts = bank.list_accounts(user_id)
            user = bank.user_by_id(user_id)
            data = {"accounts": [account_to_dict(a) for a in accounts]}
            if user is not None:
                data["user"] = user_to_dict(user)
            return data

        return self.with_bank(action)

    def _history(self, path: str) -> dict:
        user_id = self.logged_in_user_id()
        pieces = path.split("/")
        # /api/accounts/{id}/history
        try:
            account_id = int(pieces[3])
        except (IndexError, ValueError):
            raise ApiError(400, "Invalid account number in the address.")
        query = parse_qs(urlparse(self.path).query)
        try:
            limit = int(query.get("limit", ["50"])[0])
        except ValueError:
            limit = 50
        limit = max(1, min(limit, 200))

        def action(bank: Bank):
            accounts = bank.list_accounts(user_id)
            if account_id not in {a.id for a in accounts}:
                raise ApiError(404, "Account not found in your profile.")
            operations = bank.history(account_id, limit=limit)
            return {"operations": [operation_to_dict(o) for o in operations]}

        return self.with_bank(action)

    # --------------------------------------------------------------
    # POST requests
    # --------------------------------------------------------------

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            routes = {
                "/api/login": self._login,
                "/api/logout": self._logout,
                "/api/create-profile": self._create_profile,
                "/api/recover/question": self._recovery_question,
                "/api/recover/reset": self._reset_password,
                "/api/accounts": self._open_account,
                "/api/deposit": self._deposit,
                "/api/withdraw": self._withdraw,
                "/api/pay-bill": self._pay_bill,
                "/api/transfer": self._transfer,
                "/api/loan/calculate": self._calculate_loan,
                "/api/loan/save": self._save_loan,
                "/api/convert": self._convert,
            }
            if path not in routes:
                self.send_json(404, {"error": "Address not found."})
                return
            status, data = routes[path]()
            self.send_json(status, data)
        except ApiError as error:
            self.send_json(error.status, {"error": error.message})
        except BankingError as error:
            self.send_json(400, {"error": str(error)})
        except Exception as error:
            self.send_json(500, {"error": f"Internal error: {error}"})

    # -- session ---------------------------------------------------

    def _login(self):
        body = self.read_json_body()
        # First page of a real banking app: card number + password.
        # The username is still accepted as a fallback.
        card_number = str(body.get("cardNumber") or "").strip()
        name = str(body.get("username") or "").strip()
        if not card_number and not name:
            raise ApiError(400, "Enter your bank card number to log in.")
        password = str(body.get("password") or "")
        if len(password) < 8:
            raise ApiError(400, "The password must be at least 8 characters long.")

        def action(bank: Bank):
            if card_number:
                user = bank.authenticate_by_card(card_number, password)
            else:
                user = bank.authenticate(name, password)
            if user is None:
                raise ApiError(
                    401,
                    "Invalid card number or password. "
                    "Check the input or use access recovery.",
                )
            token = secrets.token_urlsafe(32)
            with LOCK:
                SESSIONS[token] = user.id
            accounts = bank.list_accounts(user.id)
            return 200, {
                "token": token,
                "user": user_to_dict(user),
                "accounts": [account_to_dict(a) for a in accounts],
            }

        return self.with_bank(action)

    def _logout(self):
        token = self.token()
        if token:
            with LOCK:
                SESSIONS.pop(token, None)
        return 200, {"ok": True}

    def _create_profile(self):
        body = self.read_json_body()
        data = {
            "display_name": self.required_field(body, "displayName"),
            "username": self.required_field(body, "username"),
            "password": str(body.get("password") or ""),
            "recovery_question": self.required_field(body, "question"),
            "recovery_answer": self.required_field(body, "answer"),
        }

        def action(bank: Bank):
            user = bank.create_user(**data)
            return 201, {"user": user_to_dict(user)}

        return self.with_bank(action)

    def _recovery_question(self):
        body = self.read_json_body()
        name = self.required_field(body, "username")

        def action(bank: Bank):
            question = bank.recovery_question_for(name)
            if question is None:
                raise ApiError(404, "No profile has this username.")
            return 200, {"question": question}

        return self.with_bank(action)

    def _reset_password(self):
        body = self.read_json_body()
        name = self.required_field(body, "username")
        answer = self.required_field(body, "answer")
        new = str(body.get("newPassword") or "")
        if len(new) < 8:
            raise ApiError(400, "The new password must be at least 8 characters long.")

        def action(bank: Bank):
            if not bank.verify_recovery_answer(name, answer):
                raise ApiError(400, "Incorrect recovery answer. Try again.")
            bank.change_password(name, new)
            return 200, {"ok": True}

        return self.with_bank(action)

    # -- accounts and operations ------------------------------------

    def _response_with_accounts(self, bank: Bank, user_id: int, message: str, extra=None):
        data = {
            "ok": True,
            "message": message,
            "accounts": [
                account_to_dict(a) for a in bank.list_accounts(user_id)
            ],
        }
        if extra:
            data.update(extra)
        return 200, data

    def _open_account(self):
        user_id = self.logged_in_user_id()
        body = self.read_json_body()
        account_type = self.required_field(body, "accountType")
        currency = self.required_field(body, "currency").upper()
        name = str(body.get("name") or "").strip()
        deposit_amount = 0
        if str(body.get("initialDeposit") or "").strip() != "":
            deposit_amount = self.amount_from(body, "initialDeposit", allow_zero=True)

        def action(bank: Bank):
            if not name:
                label = {
                    "checking": "Checking account",
                    "savings": "Savings account",
                    "student": "Student account",
                }.get(account_type, "Account")
                effective_name = f"{label} {currency}"
            else:
                effective_name = name
            account = bank.open_account(
                user_id, effective_name, account_type, currency, deposit_amount
            )
            return self._response_with_accounts(
                bank,
                user_id,
                f"Account \"{account.name}\" opened successfully.",
                {"account": account_to_dict(account)},
            )

        return self.with_bank(action)

    def _deposit(self):
        user_id = self.logged_in_user_id()
        body = self.read_json_body()
        account_id = self.int_from(body, "accountId")
        amount = self.amount_from(body)

        def action(bank: Bank):
            operation = bank.deposit(account_id, amount, user_id)
            return self._response_with_accounts(
                bank, user_id, "Deposit successful.",
                {"operation": operation_to_dict(operation)},
            )

        return self.with_bank(action)

    def _withdraw(self):
        user_id = self.logged_in_user_id()
        body = self.read_json_body()
        account_id = self.int_from(body, "accountId")
        amount = self.amount_from(body)

        def action(bank: Bank):
            operation = bank.withdraw(account_id, amount, user_id)
            return self._response_with_accounts(
                bank, user_id, "Withdrawal successful.",
                {"operation": operation_to_dict(operation)},
            )

        return self.with_bank(action)

    def _pay_bill(self):
        user_id = self.logged_in_user_id()
        body = self.read_json_body()
        account_id = self.int_from(body, "accountId")
        amount = self.amount_from(body)
        payee = self.required_field(body, "payee")
        reference = str(body.get("reference") or "").strip()

        def action(bank: Bank):
            operation = bank.pay_bill(
                account_id, amount, payee, reference, user_id
            )
            return self._response_with_accounts(
                bank, user_id, "Bill paid successfully.",
                {"operation": operation_to_dict(operation)},
            )

        return self.with_bank(action)

    def _transfer(self):
        user_id = self.logged_in_user_id()
        body = self.read_json_body()
        source_id = self.int_from(body, "sourceId")
        destination_id = self.int_from(body, "destinationId")
        amount = self.amount_from(body)

        def action(bank: Bank):
            source_op, destination_op = bank.transfer(
                source_id, destination_id, amount, user_id
            )
            return self._response_with_accounts(
                bank, user_id, "Transfer successful.",
                {
                    "sourceOperation": operation_to_dict(source_op),
                    "destinationOperation": operation_to_dict(destination_op),
                },
            )

        return self.with_bank(action)

    # -- loan and conversion ------------------------------------------

    def _read_loan_params(self, body: dict):
        principal = self.amount_from(body, "principal")
        rate_text = self.required_field(body, "annualRatePercent")
        try:
            rate = Decimal(rate_text.replace(" ", "").replace(",", "."))
            if not rate.is_finite():
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            raise ApiError(
                400, "Invalid annual rate. Enter a percentage, for example 6.5."
            )
        months = self.int_from(body, "months")
        return principal, rate, months

    @staticmethod
    def _simulation_to_dict(simulation) -> dict:
        return {
            "principalCents": simulation.principal_cents,
            "annualRatePercent": str(simulation.annual_rate_percent),
            "termMonths": simulation.term_months,
            "monthlyPaymentCents": simulation.monthly_payment_cents,
            "totalInterestCents": simulation.total_interest_cents,
            "totalCents": simulation.total_cents,
            "schedule": [
                {
                    "month": e.month,
                    "interestCents": e.interest_cents,
                    "principalCents": e.principal_cents,
                    "paymentCents": e.payment_cents,
                    "balanceAfterCents": e.balance_after_cents,
                }
                for e in simulation.schedule
            ],
        }

    def _calculate_loan(self):
        self.logged_in_user_id()
        body = self.read_json_body()
        principal, rate, months = self._read_loan_params(body)
        simulation = calculate_loan(principal, rate, months)
        return 200, {"simulation": self._simulation_to_dict(simulation)}

    def _save_loan(self):
        user_id = self.logged_in_user_id()
        body = self.read_json_body()
        principal, rate, months = self._read_loan_params(body)
        simulation = calculate_loan(principal, rate, months)

        def action(bank: Bank):
            identifier = bank.save_loan_simulation(
                user_id, simulation
            )
            return 200, {
                "ok": True,
                "id": identifier,
                "simulation": self._simulation_to_dict(simulation),
            }

        return self.with_bank(action)

    def _convert(self):
        self.logged_in_user_id()
        body = self.read_json_body()
        amount = self.amount_from(body)
        source_currency = self.required_field(body, "from").upper()
        target_currency = self.required_field(body, "to").upper()
        converted = convert_cents(amount, source_currency, target_currency)
        return 200, {
            "amountCents": amount,
            "convertedCents": converted,
            "from": source_currency,
            "to": target_currency,
            "rate": f"1 USD = {CAD_PER_USD} CAD",
        }


def lan_address(port: int) -> str | None:
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for info in infos:
            ip = info[4][0]
            if ip and not ip.startswith("127."):
                return f"http://{ip}:{port}"
    except OSError:
        pass
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Mobile version (iPhone/browser) of the fictional mini banking service."
    )
    parser.add_argument("--host", default="0.0.0.0", help="Listen address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument(
        "--db",
        default=str(BASE_DIR / "bank.db"),
        help="Path to the SQLite database (default: the project's bank.db)",
    )
    arguments = parser.parse_args(argv)

    # Create the demonstration database on first launch, then close it:
    # each request opens its own afterwards.
    database = Bank(arguments.db)
    database.close()

    server = ThreadingHTTPServer((arguments.host, arguments.port), Handler)
    server.db_path = arguments.db

    print("Mini banking service — mobile version")
    print(f"  On this computer: http://127.0.0.1:{arguments.port}")
    lan = lan_address(arguments.port)
    if lan:
        print(f"  On an iPhone (same Wi-Fi): {lan}")
    print("  Demo: demo / demo1234 — recovery: blue")
    print("  On iPhone: Safari → address above → Share → \"Add to Home Screen\"")
    print("  Ctrl+C to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
