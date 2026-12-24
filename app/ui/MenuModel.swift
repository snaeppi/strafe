import SwiftUI

/// What the menus show. The shell decides the root screen, the player moves around from there.
final class MenuModel: ObservableObject {
    enum Page: Equatable {
        case root, maps, settings(SFSettingPage)
    }

    let actions: any SFActions
    let focus = FocusStore()

    @Published private(set) var root: SFRoot = .none
    @Published private(set) var page: Page = .root
    @Published private(set) var maps: [SFMap] = []
    @Published private(set) var mapName = ""       // the map that is loaded or selected
    @Published private(set) var progress = ""      // the current time, on the pause screen
    @Published private(set) var result: SFResult?
    @Published var notice: String?                 // something went wrong, said once
    @Published private(set) var revision = 0       // bumped when a setting changes
    @Published private(set) var listening: Listening?
    @Published private(set) var bindingNote: String?
    @Published private var typed: (setting: SFSetting, text: String)?
    @Published private(set) var confirmingReset: SFSettingPage?
    @Published private(set) var secondsToKeep: Int?  // while the player is asked about a new picture
    private var countdown: Timer?
    private var leavesSettings = false             // once that is answered
    var cancelFrame = CGRect.zero                  // of the button that ends listening

    struct Listening: Equatable {
        var action: Int
        var replacing: Int  // key code, -1 to add one
    }

    init(actions: any SFActions) {
        self.actions = actions
        focus.onMove = { [weak self] in
            self?.commitTyped()
            self?.confirmingReset = nil
            self?.actions.play(.move)
        }
        focus.arrival = { [weak self] from, to in self?.arrival(from: from, to: to) ?? to }
    }

    var map: SFMap? { maps.first { $0.name == mapName } ?? maps.first }

    // MARK: Called by the shell

    func show(_ root: SFRoot, map: String?, progress: String, result: SFResult?) {
        if secondsToKeep != nil { keepPicture(false) }
        refreshMaps()
        if let map { mapName = map }
        self.progress = progress
        if let result { self.result = result }
        withAnimation(Theme.screen) {
            self.root = root
            page = .root
        }
        for screen in ["pause/", "finish/", "maps/"] { focus.forget(scope: screen) }
        enterScope()
    }

    func openPage(_ name: String) {
        switch name {
        case "maps": open(.maps)
        case "settings": open(.settings(.controls))
        case "settings-video": open(.settings(.video))
        case "settings-audio": open(.settings(.audio))
        case "settings-hud": open(.settings(.hud))
        case "settings-game": open(.settings(.game))
        default: break
        }
    }

    func refreshMaps() { maps = actions.maps }

    /// A key, mouse button or wheel notch while a binding waits for one. Escape cancels.
    func captured(code: Int) -> Bool {
        guard let waiting = listening else { return false }
        guard code != 0x35 else {
            stopListening()
            return true
        }
        listening = nil
        let loser = actions.bindKey(code, replacing: waiting.replacing, toAction: waiting.action)
        bindingNote = loser.map { "That key was used for \($0). It now belongs here." }
        actions.play(.select)
        revision += 1
        return true
    }

    func stopListening() {
        listening = nil
        actions.play(.back)
    }

    // MARK: Navigation

    var scope: String {
        if secondsToKeep != nil { return "keep/" }
        switch (page, root) {
        case (.maps, _): return "maps/"
        case (.settings, _): return "settings/"
        case (.root, .title): return "title/"
        case (.root, .pause), (.root, .replayPause): return "pause/"
        case (.root, .finish): return "finish/"
        default: return "none/"
        }
    }

    private func enterScope() {
        let first: String
        if secondsToKeep != nil { return focus.enter(scope: scope, first: "0") }
        switch page {
        case .maps: first = map.map { String($0.row.dropFirst(scope.count)) } ?? "back"
        case .settings(let page): first = "tab/\(page.rawValue)"
        case .root: first = root == .title && map == nil ? "1" : "0"  // without maps there is no Play
        }
        focus.enter(scope: scope, first: first)
    }

    func open(_ page: Page) {
        actions.play(.select)
        if page == .maps { refreshMaps() }
        withAnimation(Theme.screen) { self.page = page }
        focus.forget(scope: scope)
        enterScope()
    }

    func typedText(for s: SFSetting) -> String? { typed?.setting.identifier == s.identifier ? typed?.text : nil }

    func show(page: SFSettingPage) {
        guard self.page != .settings(page) else { return }
        bindingNote = nil
        withAnimation(Theme.quick) { self.page = .settings(page) }
    }

    func back() {
        if secondsToKeep != nil { return keepPicture(false) }
        if actions.pictureChanged { return applyPicture(leaving: true) }
        if page != .root {
            actions.play(.back)
            withAnimation(Theme.screen) { page = .root }
            enterScope()
            return
        }
        switch root {
        case .pause, .replayPause: actions.resume()
        case .finish: open(.maps)
        default: break
        }
    }

    func choose(map: String) { mapName = map }

    func select(_ action: () -> Void) {
        actions.play(.select)
        action()
    }

    // MARK: Settings

    func value(_ s: SFSetting) -> Float { actions.value(of: s.identifier) }

    func set(_ s: SFSetting, _ value: Float) {
        guard value != self.value(s) else { return }
        actions.setValue(value, of: s.identifier)
        revision += 1
        refreshMaps()
    }

    func adjust(_ s: SFSetting, by steps: Int) {
        typed = nil
        switch s.kind {
        case .toggle: set(s, value(s) == 0 ? 1 : 0)
        case .choice:
            let count = Float(s.choices.count)
            set(s, (value(s) + Float(steps) + count).truncatingRemainder(dividingBy: count))
        default:
            // Land on whole steps, so that typing 1.37 and pressing right gives 1.4.
            let steps0 = value(s) / s.step, down = steps0.rounded(.down), up = steps0.rounded(.up)
            let onStep = abs(steps0 - steps0.rounded()) < 0.01
            let target = onStep ? steps0.rounded() + Float(steps) : (steps > 0 ? up : down) + Float(steps > 0 ? steps - 1 : steps + 1)
            set(s, target * s.step)
        }
        actions.play(.adjust)
    }

    func resetPage(_ page: SFSettingPage) {
        guard confirmingReset == page else {
            confirmingReset = page
            return actions.play(.move)
        }
        confirmingReset = nil
        bindingNote = nil
        actions.resetSettings(on: page)
        actions.play(.select)
        revision += 1
        refreshMaps()
    }

    /// Uses what was chosen about the picture and asks whether to keep it. Without an answer it goes
    /// back, because the player may see nothing at all.
    func applyPicture(leaving: Bool = false) {
        actions.play(.select)
        actions.applyPicture()
        leavesSettings = leaving
        withAnimation(Theme.screen) { secondsToKeep = 15 }
        focus.forget(scope: "keep/")
        enterScope()
        countdown = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.countDown() }
    }

    func countDown() {
        guard let left = secondsToKeep else { return }
        if left > 1 { secondsToKeep = left - 1 } else { keepPicture(false) }
    }

    func keepPicture(_ keep: Bool) {
        countdown?.invalidate()
        actions.keepPicture(keep)
        actions.play(keep ? .select : .back)
        withAnimation(Theme.screen) {
            secondsToKeep = nil
            if leavesSettings { page = .root }
        }
        focus.forget(scope: "settings/")
        enterScope()
    }

    func listen(action: Int, replacing: Int) {
        bindingNote = nil
        listening = Listening(action: action, replacing: replacing)
        actions.play(.select)
    }

    func removeKey(_ code: Int, from action: Int) {
        actions.unbindKey(code, fromAction: action)
        actions.play(.back)
        revision += 1
    }

    private var focusedNumber: SFSetting? {
        guard case .settings(let page) = page, let id = focus.current, let key = id.split(separator: "/").last else { return nil }
        return actions.settings.first { $0.page == page && $0.key == key && $0.kind == .number }
    }

    /// Digits typed while a number is selected replace its value. Return or moving on confirms them.
    private func type(_ characters: String) -> Bool {
        guard let setting = focusedNumber, let c = characters.first else { return false }
        let old = typed?.text ?? ""
        if c.isNumber || c == "." || c == "," || (c == "-" && setting.minimum < 0) {
            let next = old + (c == "," ? "." : String(c))
            if next.count <= 7, next == "-" || next == "." || Float(next) != nil { typed = (setting, next) }
            return true
        }
        if c == "\u{7F}", typed != nil {
            typed = (setting, String(old.dropLast()))
            return true
        }
        return false
    }

    @discardableResult private func commitTyped() -> Bool {
        guard let (setting, text) = typed else { return false }
        typed = nil
        if let v = Float(text) { set(setting, min(max(v, setting.minimum), setting.maximum)) }
        actions.play(.select)
        return true
    }

    // MARK: Keyboard

    func handleKey(code: Int, characters: String) -> Bool {
        if captured(code: code) { return true }
        focus.usesKeyboard()
        if type(characters) { return true }
        switch code {
        case 0x7E: focus.move(.up)
        case 0x7D: focus.move(.down)
        case 0x7B: horizontal(-1)
        case 0x7C: horizontal(1)
        case 0x24, 0x4C, 0x31: if !commitTyped() { focus.activate() }
        case 0x30: nextPage(1)
        case 0x33, 0x75: focus.item?.does.remove?()
        case 0x35:
            if typed != nil { typed = nil } else { back() }
        default: return false
        }
        return true
    }

    /// Left returns to the open page or the shown map, right enters a page at its top.
    private func arrival(from: String, to: String) -> String {
        let tab = "settings/tab/"
        switch page {
        case .settings(let page):
            if to.hasPrefix(tab), !from.hasPrefix(tab) { return tab + "\(page.rawValue)" }
            if from.hasPrefix(tab), !to.hasPrefix(tab), let first = actions.settings.first(where: { $0.page == page }) { return "settings/\(page.rawValue)/\(first.key)" }
        case .maps:
            if maps.contains(where: { $0.row == to }), !maps.contains(where: { $0.row == from }), let map { return map.row }
        case .root: break
        }
        return to
    }

    /// Tab goes through the settings pages from anywhere.
    private func nextPage(_ steps: Int) {
        guard case .settings(let page) = page else { return }
        let count = 5  // pages
        focus.select("settings/tab/\((page.rawValue + steps + count) % count)")
        actions.play(.move)
    }

    private func horizontal(_ steps: Int) {
        if let adjust = focus.item?.does.adjust { adjust(steps) } else { focus.move(steps < 0 ? .left : .right) }
    }
}
