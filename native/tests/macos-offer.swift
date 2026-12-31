import AppKit
import Foundation

// Write synthetic fixtures only in a disposable hosted session. Never request
// permission or read anything that was on the system pasteboard before the test.
let env = ProcessInfo.processInfo.environment
guard env["GITHUB_ACTIONS"] == "true", env["RUNNER_ENVIRONMENT"] == "github-hosted" else { exit(2) }
let board = CommandLine.arguments.count == 3
    ? NSPasteboard(name: NSPasteboard.Name(rawValue: CommandLine.arguments[2]))
    : NSPasteboard.general
switch CommandLine.arguments[1] {
case "check":
    // On systems with per-app privacy controls the runner cannot consent for the app.
    print(board.responds(to: NSSelectorFromString("accessBehavior")) ? "restricted" : "legacy")
case "text":
    board.clearContents()
    guard board.setString("拾贴 CI example", forType: .string) else { exit(6) }
case "png":
    let image = try Data(contentsOf: URL(fileURLWithPath: "native/icons/32x32.png"))
    board.clearContents()
    guard board.setData(image, forType: .png) else { exit(3) }
case "protected":
    let marker = NSPasteboard.PasteboardType("org.nspasteboard.ConcealedType")
    board.declareTypes([marker, .string], owner: nil)
    guard board.setData(Data([1]), forType: marker),
          board.setString("fixture-protected", forType: .string) else { exit(4) }
default:
    exit(5)
}
