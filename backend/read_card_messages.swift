// Reads the SMS of one sender from Messages and passes the card purchases in them to the app. card-messages.sh installs it.
// It is a program of its own, so that only this program needs Full Disk Access, not the app or a terminal.
import Foundation
import SQLite3

let env = ProcessInfo.processInfo.environment
let messages = env["MESSAGES_DB"] ?? NSHomeDirectory() + "/Library/Messages/chat.db"
let app = env["EXPENSE_URL"] ?? "http://127.0.0.1:8010"

/// Leaves the result where card-messages.sh shows it, in place of the one before.
func finish(_ result: String, _ code: Int32) -> Never {
    let line = "\(Date().formatted(.iso8601)) \(result)\n"
    if CommandLine.arguments.count > 1 {
        try? line.write(toFile: CommandLine.arguments[1], atomically: true, encoding: .utf8)
    } else {
        print(line, terminator: "")
    }
    exit(code)
}

var db: OpaquePointer?
var rows: OpaquePointer?
// An SMS passed on by an iPhone can carry a mark after the name of its sender.
let query = """
    SELECT m.text, m.attributedBody FROM message m JOIN handle h ON h.ROWID = m.handle_id
    WHERE h.id LIKE 'BANGKOKBANK%' AND m.is_from_me = 0
    """
guard sqlite3_open_v2(messages, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK,
      sqlite3_prepare_v2(db, query, -1, &rows, nil) == SQLITE_OK else {
    finish("Messages cannot be read. Turn on Full Disk Access for Expense Card Messages in System Settings.", 1)
}

// Nothing else leaves this program: no codes, no balances.
let purchase = try! NSRegularExpression(pattern: #"ใช้บัตร\s*X-?\d{4}\s*@[^@]*?\d{1,2}:\d{2}"#)
var total = 0, found: [String] = []
while sqlite3_step(rows) == SQLITE_ROW {
    total += 1
    var text = ""
    if let plain = sqlite3_column_text(rows, 0) {
        text = String(cString: plain)
    } else if let body = sqlite3_column_blob(rows, 1) {
        // Newer messages are only kept with their formatting. Their text stands in it as it is.
        text = String(decoding: Data(bytes: body, count: Int(sqlite3_column_bytes(rows, 1))), as: UTF8.self)
    }
    if let match = purchase.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) {
        found.append(String(text[Range(match.range, in: text)!]))
    }
}
if total == 0 { finish("There is no message from BANGKOKBANK on this Mac yet.", 1) }

var request = URLRequest(url: URL(string: app + "/api/card-messages")!)
request.httpMethod = "POST"
request.setValue("application/json", forHTTPHeaderField: "Content-Type")
request.httpBody = try! JSONSerialization.data(withJSONObject: ["text": found.joined(separator: "\n")])
URLSession.shared.dataTask(with: request) { data, response, error in
    guard error == nil, (response as? HTTPURLResponse)?.statusCode == 200, let data,
          let reply = try? JSONSerialization.jsonObject(with: data) as? [String: Int], let added = reply["added"] else {
        finish("The expense app did not take the messages. Is it running? The next try is in 5 minutes.", 1)
    }
    finish("\(total) messages from BANGKOKBANK, \(found.count) of them card purchases, \(added) new in the app.", 0)
}.resume()
dispatchMain()
