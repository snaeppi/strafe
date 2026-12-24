import AppKit

@main
struct UiTests {
    nonisolated(unsafe) static var failures = 0

    static func check(_ got: String?, _ want: String?, _ what: String) {
        guard got != want else { return print("ok   \(what)") }
        failures += 1
        print("FAIL \(what): \(got ?? "nothing"), expected \(want ?? "nothing")")
    }

    static func main() {
        // Without a name everything runs.
        let wanted = CommandLine.arguments.dropFirst(), parts = MenuTest.parts.filter { wanted.isEmpty || wanted.contains($0.key) }
        guard !parts.isEmpty else { fatalError("no part of the test is called \(wanted.joined(separator: ", "))") }
        arrowKeys()
        for part in parts.sorted(by: { $0.key < $1.key }) { part.value(MenuTest()) }
        exit(failures == 0 ? 0 : 1)
    }

    static func arrowKeys() {
        // A list on the left, a page of rows on the right, and buttons below the page.
        var items: [(id: String, frame: CGRect)] = (0..<5).map { ("tab\($0)", CGRect(x: 0, y: CGFloat($0) * 56, width: 280, height: 52)) }
        items += (0..<8).map { ("row\($0)", CGRect(x: 340, y: CGFloat($0) * 48, width: 760, height: 46)) }
        items += [("play", CGRect(x: 340, y: 420, width: 90, height: 40)), ("watch", CGRect(x: 440, y: 420, width: 160, height: 40))]
        func from(_ id: String, _ d: Direction) -> String? {
            nextFocus(from: items.first { $0.id == id }!.frame, among: items.filter { $0.id != id }, towards: d)
        }
        check(from("tab1", .down), "tab2", "down moves within the list, not to nearer rows beside it")
        check(from("tab0", .up), nil, "up stops at the top")
        check(from("tab2", .right), "row2", "right goes to the row beside")
        check(from("row4", .left), "tab3", "left returns to the list")
        check(from("row7", .down), "play", "down reaches the buttons")
        check(from("play", .right), "watch", "right moves along the buttons")
        check(from("watch", .up), "row7", "up returns to the page")
    }
}
