import AppKit

/// The game as the menus see it. Remembers what they asked for.
private final class FakeGame: NSObject, SFActions {
    var log: [String] = []
    var values: [Int: Float] = [:]
    var keys: [Int: [Int]] = [0: [0x0D], 1: []]
    let appName = "Strafe"
    let maximumKeys = 3

    var maps = ["a", "b", "c"].map(FakeGame.map)
    static func map(_ name: String) -> SFMap {
        let map = SFMap()
        map.name = name
        map.title = "Map \(name)"
        map.detail = ""
        map.movement = "Bhop"
        map.stages = "One stage"
        map.community = name >= "c"  // the first two are ours
        map.credits = map.community ? "Made by Ann, 2014." : ""
        map.tier = map.community ? 2 : 0
        return map
    }

    let settings: [SFSetting] = [
        make(0, .controls, .number, "sensitivity", 0, 10), make(1, .video, .toggle, "hdr", 0, 1), make(2, .video, .choice, "shape", 0, 2),
        make(3, .audio, .percent, "volume", 0, 1), make(4, .game, .toggle, "ghost", 0, 1)
    ]
    private static func make(_ id: Int, _ page: SFSettingPage, _ kind: SFSettingKind, _ key: String, _ low: Float, _ high: Float) -> SFSetting {
        let s = SFSetting()
        s.identifier = id
        s.page = page
        s.kind = kind
        s.key = key
        s.label = key
        s.help = ""
        s.minimum = low
        s.maximum = high
        s.step = kind == .percent ? 0.05 : 1
        s.choices = kind == .choice ? ["One", "Two", "Three"] : []
        return s
    }

    var bindings: [SFBinding] {
        keys.keys.sorted().map { action in
            let b = SFBinding()
            b.action = action
            b.label = "Action \(action)"
            b.keyCodes = keys[action]!.map { NSNumber(value: $0) }
            b.keyNames = keys[action]!.map { "K\($0)" }
            return b
        }
    }

    func playMap(_ name: String) { log.append("play \(name)") }
    func watchBest(onMap name: String) { log.append("best \(name)") }
    func watchRoute(onMap name: String) { log.append("route \(name)") }
    func watchLastRun() { log.append("last run") }
    func playNextMap() { log.append("next map") }
    func resume() { log.append("resume") }
    func restart() { log.append("restart") }
    func leaveToTitle() { log.append("title") }
    func quit() { log.append("quit") }
    func value(of setting: Int) -> Float { values[setting] ?? 0 }
    func setValue(_ value: Float, of setting: Int) { values[setting] = value }
    var pictureChanged = false
    let pictureText = "1920 × 1080, 60 Hz"
    func applyPicture() {
        pictureChanged = false
        log.append("apply")
    }
    func keepPicture(_ keep: Bool) { log.append(keep ? "keep" : "go back") }
    func resetSettings(on page: SFSettingPage) { log.append("reset \(page.rawValue)") }
    func note(forSetting setting: Int) -> String? { nil }
    func bindKey(_ code: Int, replacing oldCode: Int, toAction action: Int) -> String? {
        keys[action]!.removeAll { $0 == oldCode }
        keys[action]!.append(code)
        return nil
    }
    func unbindKey(_ code: Int, fromAction action: Int) { keys[action]!.removeAll { $0 == code } }
    func play(_ sound: SFSound) {}
}

/// Shows the real menus in a window that nobody can see and clicks what a player would click.
final class MenuTest {
    private let game = FakeGame()
    private var pointer = CGPoint.zero
    private let menu: Menu
    private let window: NSWindow
    private static let size = NSSize(width: 1512, height: 982)

    init() {
        NSApplication.shared.setActivationPolicy(.prohibited)
        menu = Menu(actions: game)
        window = NSWindow(contentRect: NSRect(origin: .zero, size: Self.size), styleMask: .borderless, backing: .buffered, defer: false)
        window.contentView = menu.view
        window.alphaValue = 0
        // SwiftUI ignores clicks in a window that was never shown, and scrolls only on a screen. One point
        // of this one is on it.
        window.ignoresMouseEvents = true
        window.setFrameOrigin(NSPoint(x: 1 - Self.size.width, y: 1 - Self.size.height))
        window.orderBack(nil)
        menu.model.focus.pointer = { [unowned self] in pointer }
    }

    /// Menus fade at the player's pace, so the parts wait a lot. Each can run in a process of its own.
    static let parts: [String: (MenuTest) -> Void] = [
        "maps": { test in for hover in [false, true] { test.tabsAndMaps(pointerArrivesFirst: hover) } },
        "leaving": { $0.everyScreenCanBeLeft() },
        "settings": { $0.everyKindOfSetting() },
        "picture": { $0.newPicturesAreTriedFirst() },
        "keys": { $0.keysCanBeChanged() },
        "loading": { $0.theLoadingScreenNeverCoversTheWholeGame() },
        "lists": {
            $0.listsScroll()
            $0.thereIsOneHighlight()
        }
    ]

    // MARK: What the player does

    private func wait(_ seconds: Double) { RunLoop.main.run(until: Date(timeIntervalSinceNow: seconds)) }

    /// Whether it becomes true. On a busy Mac that takes longer than on a quiet one.
    private func soon(_ isTrue: () -> Bool) -> Bool {
        for _ in 0..<40 where !isTrue() { wait(0.1) }
        return isTrue()
    }

    private func start(_ root: SFRoot, _ page: String? = nil) {
        game.log = []
        menu.show(root, map: "a", progress: "", result: nil)
        if let page { menu.openPage(page) }
        wait(0.4)
    }

    private func post(_ type: NSEvent.EventType, at p: CGPoint) {
        pointer = p
        let event = NSEvent.mouseEvent(with: type, location: NSPoint(x: p.x, y: Self.size.height - p.y), modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                       windowNumber: window.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: type == .leftMouseUp ? 0 : 1)!
        NSApp.postEvent(event, atStart: false)
        while let next = NSApp.nextEvent(matching: .any, until: Date(timeIntervalSinceNow: 0.02), inMode: .default, dequeue: true) { NSApp.sendEvent(next) }
    }

    /// A hand moves the pointer onto an item before it clicks, which highlights the item. macOS tells
    /// SwiftUI only about the real pointer, so the test calls what the hover handler calls.
    private func hover(_ id: String) {
        pointer = middle(of: id)
        menu.model.focus.hover(id)
    }

    private func click(_ id: String, pointerArrivesFirst: Bool = true) {
        guard menu.model.focus.items[id] != nil else { return UiTests.check("no \(id)", id, "is there to click") }
        if pointerArrivesFirst { hover(id) }
        press(at: middle(of: id))
    }

    private func press(at p: CGPoint, movingTo end: CGPoint? = nil) {
        post(.leftMouseDown, at: p)
        if let end { post(.leftMouseDragged, at: end) }
        post(.leftMouseUp, at: end ?? p)
        wait(0.35)
    }

    private func frame(_ id: String) -> CGRect { menu.model.focus.items[id]?.frame ?? .zero }
    private func middle(of id: String) -> CGPoint { CGPoint(x: frame(id).minX + min(20, frame(id).width / 2), y: frame(id).midY) }

    private func key(_ code: Int, _ characters: String = "") {
        _ = menu.handleKey(code, characters: characters)
        wait(0.1)
    }
    private static let returnKey = 0x24, escape = 0x35, down = 0x7D, right = 0x7C, left = 0x7B, tab = 0x30

    private var page: String {
        switch menu.model.page {
        case .root: "root"
        case .maps: "maps, \(menu.model.mapName)"
        case .settings(let page): "settings \(page.rawValue)"
        }
    }

    // MARK: Tests

    private func tabsAndMaps(pointerArrivesFirst hover: Bool) {
        let how = hover ? ", with the pointer already on it" : ""
        start(.title)
        click("title/2", pointerArrivesFirst: hover)
        UiTests.check(page, "settings 0", "a click on Settings opens them" + how)
        click("settings/tab/2", pointerArrivesFirst: hover)
        UiTests.check(page, "settings 2", "one click on a tab opens its page" + how)
        start(.title, "maps")
        click("maps/map/c", pointerArrivesFirst: hover)
        UiTests.check(page, "maps, c", "one click on a map shows it" + how)
        UiTests.check(game.log.last, nil, "and does not start it" + how)
    }

    private func everyScreenCanBeLeft() {
        for (root, back) in [(SFRoot.title, "root"), (.pause, "root"), (.finish, "root")] {
            for (screen, button) in [("maps", "maps/back"), ("settings", "settings/back")] {
                start(root, screen)
                click(button)
                UiTests.check(page, back, "Back leaves \(screen)")
            }
        }
        start(.pause, "settings")
        post(.rightMouseDown, at: CGPoint(x: 1400, y: 900))
        wait(0.3)
        UiTests.check(page, "root", "the right button goes back")
        post(.rightMouseDown, at: CGPoint(x: 1400, y: 900))
        UiTests.check(game.log.last, nil, "but does not resume a paused run")

        let buttons: [(SFRoot, String, String)] = [
            (.title, "title/0", "play a"), (.title, "title/3", "quit"), (.pause, "pause/0", "resume"), (.pause, "pause/1", "restart"),
            (.pause, "pause/4", "title"), (.replayPause, "pause/0", "resume")
        ]
        for (root, id, action) in buttons {
            start(root)
            click(id)
            UiTests.check(game.log.joined(separator: ", "), action, "one click on \(id) does one thing")
        }
        start(.title, "maps")
        click("maps/play")
        UiTests.check(game.log.last, "play a", "Play starts the shown map")
        start(.title, "maps")
        click("maps/map/b")
        click("maps/map/b")
        UiTests.check(game.log.last, "play b", "a click on the shown map starts it")
    }

    private func everyKindOfSetting() {
        start(.title, "settings-video")
        click("settings/1/hdr")
        UiTests.check("\(game.value(of: 1))", "1.0", "a click switches a toggle")
        let row = frame("settings/1/shape")
        press(at: CGPoint(x: row.maxX - 38, y: row.midY))
        press(at: CGPoint(x: row.maxX - 38, y: row.midY))
        UiTests.check("\(game.value(of: 2))", "2.0", "the right arrow goes on by one choice")
        press(at: CGPoint(x: row.maxX - 24 - 28 - 16 - 190 - 16 - 14, y: row.midY))
        UiTests.check("\(game.value(of: 2))", "1.0", "the left arrow goes back by one")

        start(.title, "settings-audio")
        let bar = frame("settings/2/volume"), start = bar.maxX - 24 - 84 - 24 - 240
        press(at: CGPoint(x: start + 8, y: bar.midY), movingTo: CGPoint(x: start + 120, y: bar.midY))
        UiTests.check(String(format: "%.2f", game.value(of: 3)), "0.50", "a bar can be dragged to its middle")

        click("settings/2/reset")
        UiTests.check(game.log.last, nil, "the first click on Reset only asks")
        click("settings/2/reset")
        UiTests.check(game.log.last, "reset 2", "the second one resets the page")
    }

    private func newPicturesAreTriedFirst() {
        let asked = { [self] in menu.model.secondsToKeep.map { "\($0) seconds" } }
        start(.title, "settings-video")
        UiTests.check(menu.model.focus.items["settings/1/apply"].map { _ in "there" }, nil, "without a change there is nothing to apply")
        game.pictureChanged = true
        click("settings/1/hdr")
        click("settings/1/apply")
        UiTests.check(game.log.last, "apply", "Apply uses a new picture")
        UiTests.check(asked(), "15 seconds", "and asks whether to keep it")
        click("keep/0")
        UiTests.check(game.log.last, "keep", "one click keeps it")
        UiTests.check(page, "settings 1", "and returns to the page")

        game.pictureChanged = true
        click("settings/back")
        UiTests.check(asked(), "15 seconds", "leaving the settings applies what was chosen")
        for _ in 0..<14 { menu.model.countDown() }
        UiTests.check(asked(), "1 seconds", "the time runs down")
        menu.model.countDown()
        UiTests.check(game.log.last, "go back", "without an answer the last picture comes back")
        UiTests.check(page, "root", "and the settings are left")

        start(.title, "settings-video")
        game.pictureChanged = true
        key(Self.escape)
        key(Self.escape)
        UiTests.check(game.log.joined(separator: ", "), "apply, go back", "Esc means no")
    }

    private func keysCanBeChanged() {
        let key = "settings/0/key/0/0"
        start(.title, "settings")
        click(key)
        let over = menu.view.hitTest(NSPoint(x: 1000, y: 300))
        UiTests.check(over == nil ? "game" : "menu", "game", "while a key is awaited, buttons and wheel go to the game view")
        UiTests.check(menu.capture(100) ? "taken" : "ignored", "taken", "and count as the new key")
        wait(0.3)
        UiTests.check("\(game.keys[0]!)", "[100]", "a button replaces the key")

        click(key)
        press(at: CGPoint(x: menu.model.cancelFrame.midX, y: menu.model.cancelFrame.midY))
        UiTests.check(menu.isListening ? "waits" : "over", "over", "Cancel ends it")
        UiTests.check("\(game.keys[0]!)", "[100]", "and changes nothing")

        press(at: CGPoint(x: frame(key).maxX - 12, y: frame(key).midY))
        UiTests.check("\(game.keys[0]!)", "[]", "the cross removes a key")
    }

    /// macOS asks the game for no more frames while something opaque covers all of it. The map that is being
    /// loaded then never appears.
    private func theLoadingScreenNeverCoversTheWholeGame() {
        start(.loading)
        wait(0.4)
        let picture = menu.view.bitmapImageRepForCachingDisplay(in: menu.view.bounds)!
        menu.view.cacheDisplay(in: menu.view.bounds, to: picture)
        let opacity = { (y: Int) in Double(picture.colorAt(x: picture.pixelsWide / 2, y: y)!.alphaComponent) }
        UiTests.check(opacity(picture.pixelsHigh / 2) > 0.995 ? "covered" : "seen", "covered", "the loading screen hides the last map")
        UiTests.check(opacity(picture.pixelsHigh - 1) < 0.995 ? "seen" : "covered", "seen", "but leaves a line of it see-through")
    }

    private func listsScroll() {
        start(.title, "maps")
        let before = frame("maps/map/c").minY
        for i in 0..<30 { game.maps.append(FakeGame.map("more\(i)")) }
        start(.title, "maps")
        guard let list = menu.view.hitTest(NSPoint(x: 300, y: 500)),
              let wheel = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: -300, wheel2: 0, wheel3: 0).flatMap(NSEvent.init(cgEvent:))
        else { return UiTests.check(nil, "a list", "there is something to scroll") }
        list.scrollWheel(with: wheel)
        UiTests.check(soon { frame("maps/map/c").minY < before - 100 } ? "moved" : "stayed", "moved", "the wheel scrolls a long list")
        for _ in 0..<25 { self.key(Self.down) }
        let last = { self.frame(self.menu.model.focus.current ?? "") }
        UiTests.check(soon { last().maxY < 860 && last().minY > 100 } ? "in view" : "\(last())", "in view", "the arrow keys scroll it too")
        game.maps.removeLast(30)
    }

    private func thereIsOneHighlight() {
        let focus = menu.model.focus
        start(.title, "settings-video")
        hover("settings/1/hdr")
        UiTests.check(focus.current, "settings/1/hdr", "the pointer moves the highlight")
        UiTests.check(page, "settings 1", "crossing a tab with it changes nothing")
        key(Self.down)
        UiTests.check(focus.current, "settings/1/shape", "the arrow keys go on from there")
        focus.hover("settings/1/hdr")
        UiTests.check(focus.current, "settings/1/shape", "a pointer that lies still does not take the highlight back")
        pointer.x += 1
        focus.hover("settings/1/hdr")
        UiTests.check(focus.current, "settings/1/hdr", "one that moves does")
        key(Self.tab)
        UiTests.check(page, "settings 2", "Tab opens the next page")
        key(Self.right)
        UiTests.check(focus.current, "settings/2/volume", "right enters the page")
        key(Self.left)
        key(Self.escape)
        UiTests.check(page, "root", "Esc goes back")
        start(.title, "maps")
        key(Self.down)
        UiTests.check(page, "maps, b", "the arrow keys show the map they arrive at")
        hover("maps/map/c")
        key(Self.returnKey)
        UiTests.check(game.log.last, "play c", "Return plays the highlighted map")
    }
}
