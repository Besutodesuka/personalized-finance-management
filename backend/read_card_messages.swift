// Reads the SMS of one sender from Messages and prints the card purchases in them as JSON. card_reader.py builds and starts it.
// It is a program of its own, so that only this program needs Full Disk Access, not the app or a terminal.
import Foundation
import SQLite3

let messages = ProcessInfo.processInfo.environment["MESSAGES_DB"] ?? NSHomeDirectory() + "/Library/Messages/chat.db"

func finish(_ state: String, _ total: Int = 0, _ purchases: [String] = []) -> Never {
    let found: [String: Any] = ["state": state, "messages": total, "purchases": purchases]
    FileHandle.standardOutput.write(try! JSONSerialization.data(withJSONObject: found))
    exit(0)
}

let file = open(messages, O_RDONLY)
if file < 0 { finish(errno == ENOENT ? "no_messages" : "no_access") }
close(file)

var db: OpaquePointer?
var rows: OpaquePointer?
// An SMS passed on by an iPhone can carry a mark after the name of its sender.
let query = """
    SELECT m.text, m.attributedBody FROM message m JOIN handle h ON h.ROWID = m.handle_id
    WHERE h.id LIKE 'BANGKOKBANK%' AND m.is_from_me = 0
    """
// Nobody has the file open when its "-wal" neighbour is missing. SQLite then only reads it when told that it will not change.
let mode = FileManager.default.fileExists(atPath: messages + "-wal") ? "mode=ro" : "immutable=1"
let address = URL(fileURLWithPath: messages).absoluteString + "?" + mode
guard sqlite3_open_v2(address, &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_URI, nil) == SQLITE_OK,
      sqlite3_prepare_v2(db, query, -1, &rows, nil) == SQLITE_OK else {
    exit(1)  // no answer: card_reader.py calls it a failed read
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
finish(total == 0 ? "no_messages" : "ok", total, found)
