// Optional macOS report export. The simulation itself needs only Python.
// Run: swift -module-cache-path /tmp/midterm2-swift-cache build_pdf.swift
import AppKit
import CoreText
import PDFKit

let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
let source = try String(contentsOf: root.appendingPathComponent("REPORT.md"), encoding: .utf8)
let lines = source.components(separatedBy: .newlines)
let output = root.appendingPathComponent("Midterm#2.pdf")
var box = CGRect(x: 0, y: 0, width: 612, height: 792)
let context = CGContext(output as CFURL, mediaBox: &box, nil)!
var cursor: CGFloat = 738
var pageOpen = false

func nextPage() {
    if pageOpen { context.endPDFPage() }
    context.beginPDFPage(nil)
    pageOpen = true
    cursor = 738
}

func attributed(_ text: String, size: CGFloat = 12, bold: Bool = false) -> NSAttributedString {
    let paragraph = NSMutableParagraphStyle()
    paragraph.lineSpacing = 2
    let name = bold ? "TimesNewRomanPS-BoldMT" : "TimesNewRomanPSMT"
    return NSAttributedString(string: text.replacingOccurrences(of: "`", with: ""), attributes: [
        .font: NSFont(name: name, size: size)!,
        .foregroundColor: NSColor.black,
        .paragraphStyle: paragraph
    ])
}

func height(_ text: NSAttributedString, _ width: CGFloat) -> CGFloat {
    let frame = CTFramesetterCreateWithAttributedString(text)
    return ceil(CTFramesetterSuggestFrameSizeWithConstraints(frame, CFRange(), nil,
                CGSize(width: width, height: 2000), nil).height) + 3
}

func draw(_ text: NSAttributedString, _ rect: CGRect) {
    let frame = CTFramesetterCreateWithAttributedString(text)
    CTFrameDraw(CTFramesetterCreateFrame(frame, CFRange(), CGPath(rect: rect, transform: nil), nil), context)
}

func paragraph(_ line: String, heading: Bool = false) {
    let text = attributed(line, size: heading ? 13 : 12, bold: heading)
    let h = height(text, 504)
    if cursor - h < (heading ? 96 : 54) { nextPage() }
    draw(text, CGRect(x: 54, y: cursor-h, width: 504, height: h))
    cursor -= h + (heading ? 8 : 7)
}

func cells(_ line: String) -> [String] {
    line.split(separator: "|", omittingEmptySubsequences: true)
        .map { $0.trimmingCharacters(in: .whitespaces) }
}

func table(_ rows: [[String]]) {
    let widths: [CGFloat]
    if rows[0].count == 8 { widths = [52, 36, 60, 52, 56, 62, 130, 56] }
    else if rows[0].count == 4 { widths = [140, 60, 65, 239] }
    else if rows[0][0] == "Rule" { widths = [35, 280, 189] }
    else { widths = [106, 174, 224] }
    func rowHeight(_ row: [String], _ bold: Bool) -> CGFloat {
        zip(row, widths).map { height(attributed($0.0, size: 10.5, bold: bold), $0.1-10) }.max()! + 8
    }
    func row(_ data: [String], _ bold: Bool) {
        let h = rowHeight(data, bold)
        var x: CGFloat = 54
        for (cell, width) in zip(data, widths) {
            let rect = CGRect(x: x, y: cursor-h, width: width, height: h)
            context.setStrokeColor(CGColor(gray: 0, alpha: 1))
            context.setLineWidth(0.4)
            context.stroke(rect)
            draw(attributed(cell, size: 10.5, bold: bold), rect.insetBy(dx: 5, dy: 4))
            x += width
        }
        cursor -= h
    }
    if cursor - rowHeight(rows[0], true) - rowHeight(rows[1], false) < 54 { nextPage() }
    row(rows[0], true)
    for data in rows.dropFirst() {
        if cursor - rowHeight(data, false) < 54 {
            nextPage()
            row(rows[0], true)
        }
        row(data, false)
    }
    cursor -= 9
}

nextPage()
var index = 0
while index < lines.count {
    let line = lines[index].trimmingCharacters(in: .whitespaces)
    if line.hasPrefix("|") {
        var rows: [[String]] = []
        while index < lines.count && lines[index].hasPrefix("|") {
            let data = cells(lines[index])
            if !data.allSatisfy({ $0.allSatisfy({ $0 == "-" || $0 == ":" }) }) { rows.append(data) }
            index += 1
        }
        table(rows)
        continue
    }
    if !line.isEmpty {
        paragraph(String(line.drop(while: { $0 == "#" || $0 == " " })), heading: line.hasPrefix("#"))
    }
    index += 1
}
context.endPDFPage()
context.closePDF()

let pdf = PDFDocument(url: output)!
let preview = URL(fileURLWithPath: "/tmp/zombie_midterm2_preview", isDirectory: true)
try FileManager.default.createDirectory(at: preview, withIntermediateDirectories: true)
for index in 0..<pdf.pageCount {
    let image = pdf.page(at: index)!.thumbnail(of: NSSize(width: 918, height: 1188), for: .mediaBox)
    let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
    try bitmap.representation(using: .png, properties: [:])!
        .write(to: preview.appendingPathComponent("page\(index+1).png"))
}
print("Created \(pdf.pageCount) pages; rendered every page for review.")
