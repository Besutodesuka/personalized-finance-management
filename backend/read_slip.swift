// Reads a picture from standard input and prints its rows of text and its QR codes as JSON. run.sh compiles it.
import Foundation
import Vision

let text = VNRecognizeTextRequest()
text.recognitionLanguages = ["th-TH", "en-US"]
text.usesLanguageCorrection = false  // names and reference codes are not dictionary words
let codes = VNDetectBarcodesRequest()
codes.symbologies = [.qr]
do {
    try VNImageRequestHandler(data: FileHandle.standardInput.readDataToEndOfFile()).perform([text, codes])
} catch {
    FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8))
    exit(1)
}

// A label and its value are found apart, left and right. Put what stands at one height into one row.
var rows: [[VNRecognizedTextObservation]] = []
for found in (text.results ?? []).sorted(by: { $0.boundingBox.midY > $1.boundingBox.midY }) {
    if let first = rows.last?.first, abs(first.boundingBox.midY - found.boundingBox.midY) < first.boundingBox.height / 2 {
        rows[rows.count - 1].append(found)
    } else {
        rows.append([found])
    }
}
let lines = rows.map { row in
    row.sorted { $0.boundingBox.minX < $1.boundingBox.minX }.compactMap { $0.topCandidates(1).first?.string }.joined(separator: " ")
}
let out: [String: [String]] = ["lines": lines, "qr": (codes.results ?? []).compactMap(\.payloadStringValue)]
FileHandle.standardOutput.write(try JSONEncoder().encode(out))
