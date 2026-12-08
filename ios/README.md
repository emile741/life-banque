# Mini-Bank — native iOS version (SwiftUI)

Complete source code of an iPhone application in **SwiftUI**, which uses
the same server and the same database as the project's Python program.

> Important: a native iOS application is compiled and installed with
> **Xcode on a Mac** (Apple does not allow creating one from Linux).
> On the project computer (Linux), only the mobile web version
> (`mobile_server.py`, `mobile/` folder) can be launched directly
> from Safari on the iPhone. This folder contains all the native code,
> ready to open in Xcode.

## Files

| File | Role |
| --- | --- |
| `LifeBankApp.swift` | App entry point (`@main`) |
| `ContentView.swift` | All screens: login, accounts, operations, loan, conversion |
| `BankAPI.swift` | Network client for `mobile_server.py` (session, operations) |
| `Models.swift` | Structures of the data received from the server |
| `Config.swift` | Server address — **edit it if the IP changes** |
| `Info-local-network.txt` | Xcode setting for the local network |

The home screen is that of a real banking application:
**Life Bank** logo (green flower drawn natively), then
**bank card number + password** (demo card:
`4556 1234 5678 9010` / `demo1234`). After login, the dashboard shows
the Life Bank bank card (masked number), the balances, the transaction
history (withdrawals, deposits, transfers…) and the operation tabs:
deposit, withdrawal, bill payment, transfer with automatic conversion,
account opening, loan simulator and CAD/USD converter. Every server
error (invalid amount, insufficient funds, blocked account…) is shown
in an alert, without closing the application.

## Running on a Mac with Xcode (about 5 minutes)

1. **Start the server** on the project computer, on the same
   Wi-Fi as the Mac and the iPhone:

   ```bash
   python3 mobile_server.py --host 0.0.0.0 --port 8000
   ```

   The server displays the address to use, for example
   `http://172.30.115.243:8000`.

2. **Put the right address in the app**: open `Config.swift` and
   write the address displayed in step 1 into `serverAddress`.

3. **Create the Xcode project**: open Xcode → *Create New Project* →
   iOS → *App* → name the product `LifeBank`, interface *SwiftUI*,
   language *Swift*, organization identifier of your choice
   (e.g. `com.example.lifebank`). iOS Deployment Target: **16.0** or later.

4. **Replace the generated files** with those of this folder:
   delete the generated `ContentView.swift` and app file, then
   drag `LifeBankApp.swift`, `ContentView.swift`, `BankAPI.swift`,
   `Models.swift` and `Config.swift` into the Xcode project navigator
   (check "Copy items if needed").

5. **Allow the local network**: follow the instructions in
   `Info-local-network.txt` (key
   `NSAppTransportSecurity` → `NSAllowsLocalNetworking` = YES),
   otherwise iOS will block HTTP requests to the computer.

6. **Sign and run**: *Signing & Capabilities* tab of the target →
   check *Automatically manage signing* and choose your *Personal Team*
   (a free Apple account is enough for a test on your own iPhone).
   Choose an iPhone simulator **or** plug in your iPhone, unlock it
   and trust the computer, then click ▶ *Run*.

7. On the iPhone, if authorization for the local network is requested,
   accept. Log in with the demo card
   `4556 1234 5678 9010` and the password `demo1234`.

## Troubleshooting

- **"The server did not respond"**: the Python server is not
  started, or the iPhone is not on the same Wi-Fi, or the address in
  `Config.swift` is no longer the right one (the IP changed). Check in
  Safari on the iPhone: the server address must display the login
  page of the web version.
- **The app does not launch on the real iPhone**: check step 6
  (personal team selected, iPhone unlocked and approved).
- **Nothing loads after login**: make sure the
  `NSAllowsLocalNetworking` key from step 5 was added.

## Mobile web version (without a Mac)

If no Mac is available, the version in the `mobile/` folder does the
same thing in Safari on iPhone and can be added to the home screen
(**Share → "Add to Home Screen"**): that is what
`mobile_server.py` already serves. The native SwiftUI version above
is useful if the team wants to deliver a real iOS app compiled by Xcode.
