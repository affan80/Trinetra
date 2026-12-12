// Prints the CGWindowID of the first on-screen window owned by the given process id (spike #32 evidence capture).
import CoreGraphics
import Foundation

let pid = Int32(CommandLine.arguments[1])!
let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
for window in windows where (window[kCGWindowOwnerPID as String] as? Int32) == pid && (window[kCGWindowLayer as String] as? Int) == 0 {
    print(window[kCGWindowNumber as String] as! Int, CommandLine.arguments.count > 2 ? "\(window[kCGWindowBounds as String]!)" : "")
    exit(0)
}
exit(1)
