// Optional, experimental Apple Arcade adapter. Compile with swiftc or run with swift.
// Only a fresh capture of this exact app can authorize one targeted gesture.
import Cocoa
import Darwin
import ImageIO

struct Problem: Error, CustomStringConvertible {
    let description: String
    init(_ text: String) { description = text }
}

let appID = "com.playstack.balatroarcade"
let fm = FileManager.default
let temp = fm.temporaryDirectory.appendingPathComponent("balatro-skill-\(getuid())", isDirectory: true)
let imageURL = temp.appendingPathComponent("frame.png")
let stateURL = temp.appendingPathComponent("frame.json")
let usage = """
mac.swift self-test | capture | clear
mac.swift click FRAME X Y [--send]
mac.swift drag FRAME X Y END_X END_Y [--send]
Use pixels of the full, original capture. Omitting --send only prints a plan.
"""

struct Window: Codable, Equatable {
    let pid: pid_t
    let id: CGWindowID
    let rect: CGRect
}

struct Frame: Codable {
    let window: Window
    let width: Int
    let height: Int
    let created: TimeInterval
    let frame: UUID

    func check(now: TimeInterval, live: Window, token: String) throws {
        guard frame.uuidString == token, live == window,
              now >= created, now - created < 90 else {
            throw Problem("Frame expired or window changed. Capture again.")
        }
    }

    func point(_ x: Double, _ y: Double) throws -> CGPoint {
        let r = window.rect
        guard x.isFinite, y.isFinite, r.width >= 300, r.height >= 180,
              width > 0, height > 0, x >= 0, y >= 0, x < Double(width), y < Double(height) else {
            throw Problem("Coordinates outside the capture.")
        }
        let scale = Double(width) / r.width
        guard scale >= 0.9, scale <= 4, abs(Double(height) - r.height * scale) <= 2 else {
            throw Problem("Capture and window geometry do not agree.")
        }
        let dx = x / scale, dy = y / scale
        guard dx >= 6, dx < r.width - 6, dy >= 36, dy < r.height - 6 else {
            throw Problem("Point on a protected window edge or title bar.")
        }
        return CGPoint(x: r.minX + dx, y: r.minY + dy)
    }
}

func liveWindow() throws -> Window {
    let apps = NSRunningApplication.runningApplications(withBundleIdentifier: appID)
    guard apps.count == 1, let app = apps.first, !app.isTerminated, !app.isHidden,
          let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements],
                                                    kCGNullWindowID) as? [[String: Any]] else {
        throw Problem("Need one visible macOS Balatro+ (Apple Arcade) window.")
    }
    let pid = app.processIdentifier
    let matches: [Window] = windows.compactMap { entry in
        guard (entry[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid,
              (entry[kCGWindowLayer as String] as? NSNumber)?.intValue == 0,
              let title = entry[kCGWindowName as String] as? String,
              ["Balatro", "Balatro+"].contains(title),
              let number = entry[kCGWindowNumber as String] as? NSNumber,
              let bounds = entry[kCGWindowBounds as String] as? NSDictionary,
              let rect = CGRect(dictionaryRepresentation: bounds as CFDictionary),
              rect.width >= 300, rect.height >= 180 else { return nil }
        return Window(pid: pid, id: number.uint32Value, rect: rect)
    }
    guard matches.count == 1, let window = matches.first else {
        throw Problem("No unique Balatro+ game window. Check visibility and screen recording access.")
    }
    return window
}

func clear() throws {
    for file in [stateURL, imageURL] where fm.fileExists(atPath: file.path) {
        try fm.removeItem(at: file)
    }
}

func capture() throws {
    guard CGPreflightScreenCaptureAccess() else {
        throw Problem("Screen recording permission unavailable. Use a host-provided game view.")
    }
    let window = try liveWindow()
    try clear()
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
    process.arguments = ["-x", "-o", "-t", "png", "-l", String(window.id), imageURL.path]
    try process.run()
    process.waitUntilExit()
    guard process.terminationStatus == 0, try liveWindow() == window,
          let src = CGImageSourceCreateWithURL(imageURL as CFURL, nil),
          let cg = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        try clear()
        throw Problem("Capture failed or game moved. No frame issued.")
    }
    let frame = Frame(window: window, width: cg.width, height: cg.height,
                      created: Date().timeIntervalSince1970, frame: UUID())
    _ = try frame.point(Double(cg.width) / 2, Double(cg.height) / 2)
    try JSONEncoder().encode(frame).write(to: stateURL, options: .atomic)
    print("frame \(frame.frame.uuidString)  pixels \(cg.width)x\(cg.height)")
    print(imageURL.path)
}

func post(_ kind: CGEventType, _ pt: CGPoint, to window: Window,
          previous: CGPoint? = nil) throws {
    guard let event = CGEvent(mouseEventSource: nil, mouseType: kind,
                              mouseCursorPosition: pt, mouseButton: .left) else {
        throw Problem("Could not construct the event.")
    }
    event.setIntegerValueField(.mouseEventWindowUnderMousePointer, value: Int64(window.id))
    event.setIntegerValueField(.mouseEventWindowUnderMousePointerThatCanHandleThisEvent, value: Int64(window.id))
    event.setIntegerValueField(.mouseEventClickState, value: kind == .mouseMoved ? 0 : 1)
    if let prior = previous {
        event.setDoubleValueField(.mouseEventDeltaX, value: pt.x - prior.x)
        event.setDoubleValueField(.mouseEventDeltaY, value: pt.y - prior.y)
    }
    event.postToPid(window.pid)
}

func perform(_ command: String, _ args: [String]) throws {
    let send = args.last == "--send"
    let words = Array(args.dropLast(send ? 1 : 0))
    guard words.count == (command == "click" ? 3 : 5) else { throw Problem(usage) }
    let token = words[0]
    let values = try words.dropFirst().map { word -> Double in
        guard let value = Double(word), value.isFinite else { throw Problem("Invalid coordinate.") }
        return value
    }
    let frame = try JSONDecoder().decode(Frame.self, from: Data(contentsOf: stateURL))
    let window = try liveWindow()
    try frame.check(now: Date().timeIntervalSince1970, live: window, token: token)
    let start = try frame.point(values[0], values[1])
    let end = command == "click" ? start : try frame.point(values[2], values[3])
    if command == "drag", hypot(end.x - start.x, end.y - start.y) < 8 {
        throw Problem("Drag too short to distinguish from a click.")
    }
    if !send {
        print("Plan only. \(command) \(values) in the verified game window.")
        return
    }
    guard CGPreflightPostEventAccess() else { throw Problem("Accessibility event access unavailable.") }
    // Consume the old frame before emitting an event, including on partial failure.
    try fm.removeItem(at: stateURL)
    try post(.mouseMoved, start, to: window)
    usleep(90000)
    try frame.check(now: Date().timeIntervalSince1970, live: liveWindow(), token: token)
    try post(.leftMouseDown, start, to: window)
    var last = start
    var released = false
    defer {
        if !released, NSRunningApplication(processIdentifier: window.pid)?.bundleIdentifier == appID {
            try? post(.leftMouseUp, last, to: window)
        }
    }
    if command == "drag" {
        usleep(230000)
        for i in 1...36 {
            if i % 6 == 1 {
                try frame.check(now: Date().timeIntervalSince1970, live: liveWindow(), token: token)
            }
            let t = Double(i) / 36.0
            let p = CGPoint(x: start.x + t * (end.x - start.x), y: start.y + t * (end.y - start.y))
            try post(.leftMouseDragged, p, to: window, previous: last)
            last = p
            usleep(16000)
        }
        usleep(160000)
    } else {
        usleep(80000)
    }
    try post(.leftMouseUp, last, to: window)
    released = true
    print("Event sent. Capture again to confirm the result visually.")
}

func testGeometry() throws {
    let id = UUID()
    for (w, h, scale) in [(450,301,2), (477,310,2), (770,482,2), (1000,600,1)] {
        let window = Window(pid: 1, id: 42, rect: CGRect(x: -150, y: 101, width: w, height: h))
        let frame = Frame(window: window, width: w*scale, height: h*scale, created: 100, frame: id)
        let center = try frame.point(Double(frame.width)/2, Double(frame.height)/2)
        guard center == CGPoint(x: window.rect.midX, y: window.rect.midY) else {
            throw Problem("Coordinate check failed.")
        }
        try frame.check(now: 110, live: window, token: id.uuidString)
        let moved = Window(pid: 1, id: 42, rect: window.rect.offsetBy(dx: 1, dy: 0))
        guard (try? frame.point(60, 10)) == nil,
              (try? frame.point(60, .nan)) == nil,
              (try? frame.point(-1, 100)) == nil,
              (try? frame.point(Double(frame.width), 100)) == nil,
              (try? frame.check(now: 110, live: window, token: "other")) == nil,
              (try? frame.check(now: 110, live: moved, token: id.uuidString)) == nil,
              (try? frame.check(now: 190, live: window, token: id.uuidString)) == nil else {
            throw Problem("Guard check failed.")
        }
    }
    print("PASS: four synthetic window sizes, bounds, token, moved window and expiry. No UI events.")
}

func run() throws {
    let args = Array(CommandLine.arguments.dropFirst())
    if args == ["self-test"] { try testGeometry(); return }
    guard let command = args.first, ["capture","click","drag","clear"].contains(command) else {
        throw Problem(usage)
    }
    umask(0o077)
    try fm.createDirectory(at: temp, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    let attrs = try fm.attributesOfItem(atPath: temp.path)
    guard attrs[.type] as? FileAttributeType == .typeDirectory,
          (attrs[.ownerAccountID] as? NSNumber)?.uint32Value == getuid(),
          (attrs[.posixPermissions] as? NSNumber)?.intValue == 0o700 else {
        throw Problem("Need a private temporary directory.")
    }
    let fd = open(temp.appendingPathComponent("lock").path, O_RDWR | O_CREAT | O_NOFOLLOW, 0o600)
    guard fd >= 0, flock(fd, LOCK_EX | LOCK_NB) == 0 else { throw Problem("Adapter is busy.") }
    defer { close(fd) }
    if ["capture", "clear"].contains(command), args.count != 1 { throw Problem(usage) }
    switch command {
    case "capture": try capture()
    case "clear": try clear()
    default: try perform(command, Array(args.dropFirst()))
    }
}

do {
    try run()
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(2)
}
