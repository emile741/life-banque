import Foundation

/// iOS application configuration.
///
/// `serverAddress` must point to the computer running
/// `mobile_server.py`, on the same Wi-Fi network as the phone.
/// If the computer's IP address changes, edit this single line:
/// the server prints the address to use when it starts.
enum Config {
    static let serverAddress = "http://172.30.115.243:8000"
}
