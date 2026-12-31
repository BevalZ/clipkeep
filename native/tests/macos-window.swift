import CoreGraphics
import Foundation

// Window owner and bounds only. No screenshots or accessibility permission.
let pid = Int32(CommandLine.arguments[1])!
let visible = CommandLine.arguments[2] == "visible"
for _ in 0..<80 {
    guard kill(pid, 0) == 0 else { exit(2) }
    let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
    guard let list = windows as? [[String: Any]] else { exit(3) }
    let panels = list.filter {
        guard $0[kCGWindowOwnerPID as String] as? Int32 == pid,
              let bounds = $0[kCGWindowBounds as String] as? [String: CGFloat] else { return false }
        return (bounds["Width"] ?? 0) >= 340 && (bounds["Height"] ?? 0) >= 380
    }
    if panels.count == (visible ? 1 : 0) { exit(0) }
    Thread.sleep(forTimeInterval: 0.1)
}
exit(1)
