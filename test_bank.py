# -*- coding: utf-8 -*-
"""Automated tests of the mini banking service (fictional data)."""

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import mini_banking_service as bank_module
from mini_banking_service import (
    Bank,
    BankingError,
    BankingInterface,
    calculate_loan,
    convert_cents,
    format_money,
    parse_amount_cents,
)


class InputSequence:
    """Test input_fn: provides the answers in order, then EOF."""

    def __init__(self, values):
        self._iter = iter(values)

    def __call__(self, prompt=""):
        try:
            return next(self._iter)
        except StopIteration:
            raise EOFError from None


class TestUtilities(unittest.TestCase):
    def test_format_and_parse_amounts(self):
        self.assertEqual(format_money(123456, "CAD"), "1,234.56 CAD")
        self.assertEqual(parse_amount_cents("25.50"), 2550)
        self.assertEqual(parse_amount_cents(" 1,234.56 $ "), 123456)
        self.assertEqual(parse_amount_cents("25,50"), 2550)
        self.assertEqual(parse_amount_cents("100 CAD"), 10000)
        self.assertEqual(parse_amount_cents("0", allow_zero=True), 0)

    def test_invalid_amounts(self):
        for text in ["", "   ", "abc", "-5", "0", "12.345", "1.2.3"]:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_amount_cents(text)

    def test_conversion_fixed_rate(self):
        # 100.00 USD -> 136.00 CAD ; 100.00 CAD -> 73.53 USD
        self.assertEqual(convert_cents(10_000, "USD", "CAD"), 13_600)
        self.assertEqual(convert_cents(10_000, "CAD", "USD"), 7_353)
        with self.assertRaises(BankingError):
            convert_cents(1_000, "EUR", "CAD")

    def test_loan(self):
        simulation = calculate_loan(1_200_000, Decimal("12"), 12)
        self.assertEqual(simulation.monthly_payment_cents, 106_619)
        self.assertEqual(simulation.total_interest_cents, 79_423)
        self.assertEqual(simulation.total_cents, 12_794_23)
        self.assertEqual(simulation.schedule[-1].balance_after_cents, 0)

        interest_free = calculate_loan(120_000, Decimal("0"), 12)
        self.assertEqual(interest_free.monthly_payment_cents, 10_000)
        self.assertEqual(interest_free.total_interest_cents, 0)

    def test_invalid_loan(self):
        with self.assertRaises(BankingError):
            calculate_loan(0, Decimal("5"), 12)
        with self.assertRaises(BankingError):
            calculate_loan(100_000, Decimal("31"), 12)
        with self.assertRaises(BankingError):
            calculate_loan(100_000, Decimal("5"), 3)


class TestBank(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db_path = Path(self.directory.name) / "test.db"
        self.bank = Bank(self.db_path)
        self.user = self.bank.authenticate("demo", "demo1234")
        self.assertIsNotNone(self.user)

    def tearDown(self):
        self.bank.close()
        self.directory.cleanup()

    def account(self, name):
        return next(
            a for a in self.bank.list_accounts(self.user.id) if a.name == name
        )

    def test_login_and_duplicate(self):
        self.assertIsNone(self.bank.authenticate("demo", "wrong-password"))
        self.assertIsNone(self.bank.authenticate("unknown", "demo1234"))
        with self.assertRaises(BankingError):
            self.bank.create_user(
                "DEMO", "Other", "other12345", "What is your color?", "red"
            )

    def test_login_by_card_number(self):
        # Same login as the first page of a banking app.
        user = self.bank.authenticate_by_card(
            "4556 1234 5678 9010", "demo1234"
        )
        self.assertIsNotNone(user)
        self.assertEqual(user.card_number, "4556123456789010")
        self.assertIsNone(
            self.bank.authenticate_by_card("4556 1234 5678 9010", "wrong12345")
        )
        self.assertIsNone(
            self.bank.authenticate_by_card("1234", "demo1234")
        )
        self.assertEqual(
            bank_module.format_card_number("4556123456789010"),
            "4556 1234 5678 9010",
        )
        self.assertEqual(
            bank_module.mask_card_number("4556123456789010"),
            "•••• •••• •••• 9010",
        )

    def test_access_recovery(self):
        self.assertFalse(
            self.bank.verify_recovery_answer("demo", "red")
        )
        self.assertTrue(
            self.bank.verify_recovery_answer("demo", "  BLUE ")
        )
        self.bank.change_password("demo", "newpassword123")
        self.assertIsNone(self.bank.authenticate("demo", "demo1234"))
        self.assertIsNotNone(self.bank.authenticate("demo", "newpassword123"))

    def test_blocked_account_deposit_refused_without_saving(self):
        blocked = self.account("Old student account")
        before = len(self.bank.history(blocked.id))
        with self.assertRaises(BankingError):
            self.bank.deposit(blocked.id, 1_000, self.user.id)
        after = self.account("Old student account")
        self.assertEqual(after.balance_cents, blocked.balance_cents)
        self.assertEqual(len(self.bank.history(blocked.id)), before)

    def test_withdrawal_without_funds_refused_without_saving(self):
        account = self.bank.open_account(
            self.user.id, "Small account", "student", "CAD", 1_000
        )
        before = len(self.bank.history(account.id))
        with self.assertRaises(BankingError):
            self.bank.withdraw(account.id, 2_000, self.user.id)
        self.assertEqual(
            self.account("Small account").balance_cents, 1_000
        )
        self.assertEqual(len(self.bank.history(account.id)), before)

    def test_savings_minimum_balance_penalty(self):
        account = self.bank.open_account(
            self.user.id, "Test savings", "savings", "CAD", 15_000
        )
        operation = self.bank.withdraw(
            account.id, 10_000, self.user.id
        )
        # 100.00 withdrawal + 5.00 penalty: final balance of 45.00.
        self.assertEqual(operation.amount_cents, 10_500)
        self.assertEqual(operation.balance_after_cents, 4_500)
        self.assertEqual(self.account("Test savings").balance_cents, 4_500)

    def test_transfer_converts_and_links_operations(self):
        source = self.account("USD account")
        destination = self.account("Main account")
        source_op, destination_op = self.bank.transfer(
            source.id, destination.id, 10_000, self.user.id
        )
        self.assertEqual(source_op.amount_cents, 10_000)
        self.assertEqual(destination_op.amount_cents, 13_600)
        self.assertEqual(source_op.operation_group, destination_op.operation_group)
        self.assertEqual(self.account("USD account").balance_cents, 32_000)
        self.assertEqual(self.account("Main account").balance_cents, 138_600)

    def test_transfer_to_blocked_account_is_atomic(self):
        source = self.account("USD account")
        blocked = self.account("Old student account")
        source_balance_before = source.balance_cents
        blocked_balance_before = blocked.balance_cents
        with self.assertRaises(BankingError):
            self.bank.transfer(
                source.id, blocked.id, 1_000, self.user.id
            )
        self.assertEqual(self.account("USD account").balance_cents, source_balance_before)
        self.assertEqual(
            self.account("Old student account").balance_cents, blocked_balance_before
        )

    def test_bill_without_funds_refused(self):
        account = self.bank.open_account(
            self.user.id, "Small account 2", "checking", "CAD", 500
        )
        with self.assertRaises(BankingError):
            self.bank.pay_bill(
                account.id, 600, "Fictional supplier", "", self.user.id
            )
        self.assertEqual(self.account("Small account 2").balance_cents, 500)


class TestInterface(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db_path = Path(self.directory.name) / "test.db"
        self.bank = Bank(self.db_path)

    def tearDown(self):
        self.bank.close()
        self.directory.cleanup()

    def _interface(self, inputs):
        outputs = []
        sequence = InputSequence(inputs)
        interface = BankingInterface(
            self.bank,
            input_fn=sequence,
            output_fn=outputs.append,
            password_fn=sequence,
        )
        return interface, outputs

    def test_invalid_amounts_then_valid_deposit(self):
        interface, outputs = self._interface(
            [
                "1",              # log in
                "demo",
                "demo1234",
                "4",              # deposit
                "1",              # main account
                "",               # empty -> asked again
                "abc",            # text -> asked again
                "10.00",          # valid amount
                "y",              # confirm
                "10",             # log out
                "0",              # quit
            ]
        )
        interface.run()
        text = "\n".join(outputs)
        self.assertIn("Invalid amount", text)
        self.assertIn("Deposit successful", text)
        account = next(
            a
            for a in self.bank.list_accounts(1)
            if a.name == "Main account"
        )
        self.assertEqual(account.balance_cents, 126_000)

    def test_cancelling_a_withdrawal_changes_nothing(self):
        interface, outputs = self._interface(
            [
                "1", "demo", "demo1234",
                "5",              # withdraw
                "1",              # main account
                "cancel",         # cancels at the amount step
                "10",             # log out
                "0",
            ]
        )
        interface.run()
        self.assertIn("Operation cancelled", "\n".join(outputs))
        account = next(
            a
            for a in self.bank.list_accounts(1)
            if a.name == "Main account"
        )
        self.assertEqual(account.balance_cents, 125_000)

    def test_invalid_menu_choice_then_quit(self):
        interface, outputs = self._interface(["9", "0"])
        interface.run()
        self.assertIn("Invalid choice", "\n".join(outputs))

    def test_ask_amount_retries_after_error(self):
        interface, _outputs = self._interface(["", "  ", "abc", "-4", "2.50"])
        self.assertEqual(interface.ask_amount("Amount: "), 250)


if __name__ == "__main__":
    unittest.main()
