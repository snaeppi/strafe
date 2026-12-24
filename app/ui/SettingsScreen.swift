import SwiftUI

struct SettingsScreen: View {
    @EnvironmentObject var model: MenuModel
    @EnvironmentObject var focus: FocusStore
    let page: SFSettingPage

    private static let tabs: [(page: SFSettingPage, name: String)] =
        [(.controls, "Controls"), (.video, "Video"), (.audio, "Sound"), (.hud, "HUD"), (.game, "Game")]

    private var prefix: String { "settings/\(page.rawValue)/" }
    private var settings: [SFSetting] { model.actions.settings.filter { $0.page == page } }

    var body: some View {
        HStack(alignment: .top, spacing: Theme.Space.xxl) {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                Text("Settings").font(Theme.Text.title).foregroundStyle(Theme.chalk)
                VStack(alignment: .leading, spacing: Theme.Space.xs) {
                    ForEach(Self.tabs, id: \.page.rawValue) { tab in self.tab(tab.page, tab.name) }
                }
                Spacer()
                Footer(back: "settings/back", hints: [("Tab", "next page"), ("Esc", "back")])
            }
            .frame(width: 300, alignment: .leading)
            VStack(alignment: .leading, spacing: Theme.Space.m) {
                ScrollingList {
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(settings, id: \.identifier) { SettingRow(id: prefix + $0.key, setting: $0) }
                        if page == .controls { bindings }
                        HStack(spacing: Theme.Space.m) {
                            if page == .video, model.actions.pictureChanged {
                                SmallButton(id: prefix + "apply", label: "Apply", primary: true) { model.applyPicture() }
                            }
                            SmallButton(id: prefix + "reset", label: model.confirmingReset == page ? "Yes, reset this page" : "Reset this page") { model.resetPage(page) }
                        }
                        .padding(.top, Theme.Space.l).padding(.leading, 20)
                    }
                }
                Text(help).font(Theme.Text.body).foregroundStyle(Theme.quiet).lineSpacing(3)
                    .frame(maxWidth: .infinity, minHeight: 46, alignment: .topLeading).padding(.leading, 20)
            }
            .frame(width: 760)
            .padding(.top, 4)
        }
        .screenEdges()
    }

    private func tab(_ target: SFSettingPage, _ name: String) -> some View {
        let id = tabId(target), selected = focus.current == id
        return Text(name).font(Theme.Text.item)
            .foregroundStyle(selected ? Theme.ink : Theme.chalk)
            .padding(.leading, selected || target == page ? 20 : 0)
            .frame(width: 280, height: 52, alignment: .leading)
            .background(RampBar().fill(selected ? Theme.amber : Theme.chalk.opacity(target == page ? 0.12 : 0)))
            .animation(Theme.quick, value: selected)
            .focusItem(id, reveal: { model.show(page: target) }, click: {}) { focus.move(.right) }
    }

    private func tabId(_ page: SFSettingPage) -> String { "settings/tab/\(page.rawValue)" }

    private var bindings: some View {
        ForEach(model.actions.bindings, id: \.action) { binding in
            BindingRow(scope: prefix + "key/", binding: binding, maximumKeys: model.actions.maximumKeys)
        }
    }

    private var help: String {
        if model.listening != nil { return "Press a key or mouse button, or turn the wheel. Esc cancels." }
        if let note = model.bindingNote { return note }
        guard let id = focus.current, id.hasPrefix(prefix) else { return "" }
        if id.hasPrefix(prefix + "key/") {
            return focus.byKeyboard ? "Return changes the key. Delete removes it." : "Click a key to change it, or its cross to remove it."
        }
        guard let setting = settings.first(where: { prefix + $0.key == id }) else { return "" }
        let typing = setting.kind != .number ? "" : focus.byKeyboard ? "Type a number or use the arrow keys." : "Drag the bar or type a number."
        return [setting.help, model.actions.note(forSetting: setting.identifier) ?? "", typing].filter { !$0.isEmpty }.joined(separator: " ")
    }
}

/// Leaves the picture free, because that is what the question is about.
struct KeepScreen: View {
    @EnvironmentObject var model: MenuModel
    let seconds: Int

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Spacer()
            Text("Keep these settings?").font(Theme.Text.title).foregroundStyle(Theme.chalk)
            Text(model.actions.pictureText).font(Theme.Text.row).foregroundStyle(Theme.chalk).padding(.top, Theme.Space.s)
            Text("The last ones come back in \(seconds) \(seconds == 1 ? "second" : "seconds").")
                .font(Theme.Text.body.monospacedDigit()).foregroundStyle(Theme.quiet).padding(.top, Theme.Space.xs)
            Spacer().frame(height: Theme.Space.xl)
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                MenuItem(id: "keep/0", label: "Keep them") { model.keepPicture(true) }
                MenuItem(id: "keep/1", label: "Go back") { model.keepPicture(false) }
            }
            Spacer()
            Footer(hints: [("Return", "select"), ("Esc", "go back")])
        }
        .screenEdges()
    }
}
