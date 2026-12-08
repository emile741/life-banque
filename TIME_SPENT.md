# Estimated work time per step — individual project

> **Context:** I was the only team member on this project.
> All the steps below were therefore done by a single
> person, spread over several work sessions.
>
> The durations are an indicative estimate, built from the
> size and complexity of each part (one does not code
> 2,000 lines in a few minutes). Replace these numbers
> with the time **actually** spent if the teacher asks for an
> exact record.

## Estimated breakdown (a single person)

| # | Step | What was done | Estimated time |
| --- | --- | --- | --- |
| 1 | Reading the instructions and brainstorming | Walking through the user journey, list of operations, open questions (CAD/USD rate, account types) | 45 min |
| 2 | Design | Choice of classes (`User`, `Account`, `Operation`, `Bank`, interface), SQLite schema, rules per account type (limits, minimum balance, penalty) | 1 h 15 |
| 3 | Banking engine | Profile creation, password hashing, login, accounts, deposits/withdrawals/bills/transfers in SQLite transactions, loan calculation and currency conversion | 2 h 30 |
| 4 | Console interface | Login and session menus, account opening, viewing balances and history, confirmation before every operation | 2 h 00 |
| 5 | Reliable input | Validation of empty fields, textual/negative amounts, insufficient funds, per-operation limits, blocked account, invalid card; error messages and retry; "cancel" option | 2 h 00 |
| 6 | Tests and fixes | Unit tests (18 tests), edge cases, checking that a refused operation changes neither the balance nor the history, adjustments | 1 h 30 |
| 7 | Phone mobile version | Small Python server + API, mobile page (login, accounts, operations, history, loan, conversion), manifest installable on the home screen | 2 h 30 |
| 8 | Life Bank branding | Bank name, green flower logo (web and icons), home screen with card number + password, dashboard bank card | 1 h 00 |
| 9 | Native iOS version (SwiftUI) | iPhone screens: card login, accounts and history, operations, loan, conversion; network client; Xcode guide | 2 h 30 |
| 10 | Documentation and delivery | README, demonstration guide, checking the final ZIP archive | 45 min |
| | **Estimated total** | | **16 h 45** |

## Individual work

| Person | Roles in the project | Actual time |
| --- | --- | --- |
| Me alone | Analysis, design, banking engine, interfaces (console, mobile, iOS), validations, tests, logo, documentation | ___ h ___ min |

## Remarks

- Alone in the team, I had to do all the parts: design,
  code, tests, phone interface, logo and documentation.
- The longest steps are those where the code is the biggest
  and the most tested: the banking engine, the mobile version and the
  iOS screen.
- Validations and tests deliberately take an important place:
  the instructions require that the program never crashes
  on incorrect input.
- The total time corresponds to individual work spread over
  several sessions, not a single session of a few minutes.
