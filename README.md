# My mini banking service — Team Python challenge (project 11)

Interactive console program, entirely in English, that simulates a
small fictional bank letting students manage their money.

## Running the program

```bash
python3 mini_banking_service.py
```

On first launch, a SQLite database `bank.db` is created next to the
program, with a demonstration profile:

| Field | Fictional value |
| --- | --- |
| Username | `demo` |
| Card number (mobile/iOS login) | `4556 1234 5678 9010` |
| Password | `demo1234` |
| Recovery question | "What is your favorite color?" |
| Answer | `blue` |

The demonstration profile already contains four accounts (CAD checking,
CAD savings, USD checking and an old **blocked** student account, useful
to test operation refusals).

## What the user can do

1. Create a profile, log in, or recover access by answering a made-up
   recovery question (3 attempts).
2. Open a **checking**, **savings** or **student** account, in Canadian
   dollars (CAD) or US dollars (USD), with or without an initial deposit.
3. View the balances and history of each account.
4. Deposit money, withdraw money, pay a bill and transfer funds between
   their accounts.
5. Simulate a loan: monthly payment, total interest, total repayments
   and schedule (no amount is deposited into the account).
6. Convert CAD/USD, as a simulation only or between two accounts.
7. **Before every operation**, the program shows its effect on the
   balance and asks for confirmation (`y` / `n`).

## Team design choices

- **Storage: SQLite.** A single `bank.db` database, queried with SQL.
  Operations are recorded in transactions: if a rule fails, nothing is
  changed (no partial operation).
- **Amounts as integer cents** in the database, to avoid the rounding
  errors of floating-point numbers.
- **Fixed conversion rate: 1 USD = 1.36 CAD**, with no added fees.
- **Transfers between accounts of the same profile.** If the currencies
  differ, the destination amount is converted automatically.
- **Main classes:** `User`, `Account`, `Operation`, `LoanSimulation`
  (data); `Bank` (banking rules and SQLite access); `BankingInterface`
  (the user's journey and inputs).

### Rules specific to each account type

| Type | Per-operation limit | Minimum balance | Penalty |
| --- | --- | --- | --- |
| Checking | 1,000.00 | 0.00 | none |
| Savings | 2,000.00 | 100.00 | 5.00 if the balance drops below the minimum |
| Student | 500.00 | 0.00 | none |

No account can go below zero: a withdrawal, bill or transfer larger
than the balance is refused.

## Reliable input: what is validated

At every step, an invalid entry does not crash the program: the problem
is explained, an example or the expected rule is recalled, and then the
information is asked again. Typing `cancel` (or `q`) goes back to the
menu without saving anything.

Validations include, among others:

- required fields empty or filled with spaces only;
- amounts empty, textual, negative, zero or with more than two decimals
  (`25.50`, `25,50 $` and `1,234.56 CAD` are accepted);
- username already taken (case-insensitive) or with forbidden characters;
- password too short or different from its confirmation;
- wrong recovery code/answer (3 attempts maximum);
- unknown identifier at login (3 attempts maximum);
- account not found, account of another profile, or blocked account;
- withdrawal, bill or transfer exceeding the account limit or the
  available balance (taking the possible penalty into account);
- transfer to the same account;
- currency other than CAD or USD;
- loan out of bounds (amount, rate from 0 to 30 %, term from 6 to 120 months);
- non-existent menu choice or account number.

## Automated tests

```bash
python3 -m unittest -v
```

The suite (`test_bank.py`, 18 tests) covers invalid amounts, edge
cases, the savings-account penalty, the blocked account, insufficient
funds, the transfer with conversion, cancellation and the loan
calculation.

## Suggested demonstration

1. Log in with `demo` / `demo1234`, look at the accounts.
2. Try a withdrawal larger than the balance: the program explains,
   then asks for a smaller amount again (or `cancel`).
3. Deposit `10.00` into the main account: the balance summary is
   displayed before the confirmation.
4. Transfer `100.00` from the USD account to the CAD account: the
   received amount is `136.00` CAD at the fixed rate.
5. Try a deposit into the old blocked account: it is refused and the
   history does not change.
6. Log out, then recover access for the `demo` profile
   (answer: `blue`).

## Phone version (iPhone / iOS)

A mobile version usable on iPhone is provided: it is an
**installable web application** (no Mac or Apple account required).

On the computer (which must stay on, on the same Wi-Fi as the phone):

```bash
python3 mobile_server.py --host 0.0.0.0 --port 8000
```

On the iPhone, in Safari, open the address displayed by the server
(e.g. `http://172.30.x.x:8000`), log in with `demo / demo1234`,
then: **Share → "Add to Home Screen"**. The "Life Bank" icon then
appears like an app.

Files: `mobile_server.py` (small Python server + API) and the
`mobile/` folder (`index.html`, `style.css`, `app.js`, manifest and
icons). The phone uses the same `bank.db` database and the same rules
as the console version: a deposit made on the phone is visible in the
console program, and vice versa.

A **native iOS version in SwiftUI** (complete code: login, accounts,
operations, loan, conversion) is in the `ios/` folder, with an Xcode
guide in `ios/README.md`. It compiles with Xcode on a Mac and talks to
the same mobile server.

Limitations to know: this is not a native app published on the
App Store (that would require a Mac with Xcode and an Apple account).
It is a demo reachable over HTTP on the local network only — never
expose it to the Internet or enter real data into it.

## Disclaimer

School project with **entirely fictional** data: do not enter any real
password, card number, personal information or real account. Passwords
are nevertheless stored in hashed form in the database, and the
balances do not represent any real money.
