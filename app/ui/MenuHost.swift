import AppKit
import SwiftUI

private struct MenuRoot: View {
    @ObservedObject var model: MenuModel
    @ObservedObject var focus: FocusStore

    /// The size the screens are drawn for. Other sizes show the same layout, larger or smaller.
    private static let design = CGSize(width: 1512, height: 940)

    var body: some View {
        GeometryReader { window in
            let scale = min(max(min(window.size.width / Self.design.width, window.size.height / Self.design.height), 0.5), 3)
            screens
                .frame(width: window.size.width / scale, height: window.size.height / scale)
                .scaleEffect(scale, anchor: .topLeading)
        }
        .ignoresSafeArea()
        .environmentObject(model)
        .environmentObject(focus)
        .environment(\.colorScheme, .dark)
    }

    @ViewBuilder private var page: some View {
        switch model.page {
        case .maps: MapsScreen()
        case .settings(let page): SettingsScreen(page: page)
        case .root:
            switch model.root {
            case .title: TitleScreen()
            case .pause: PauseScreen(replay: false)
            case .replayPause: PauseScreen(replay: true)
            case .finish: if let result = model.result { FinishScreen(result: result) }
            default: EmptyView()
            }
        }
    }

    private var screens: some View {
        ZStack {
            if model.root == .loading {
                LoadingScreen().transition(.opacity)
            } else if model.root != .none {
                Scrim(full: model.page != .root && model.secondsToKeep == nil).transition(.opacity)
                Group {
                    if let seconds = model.secondsToKeep { KeepScreen(seconds: seconds) } else { page }
                }
                .transition(.opacity)
            }
            if let notice = model.notice { NoticeBar(text: notice).transition(.move(edge: .top).combined(with: .opacity)) }
        }
    }
}

/// One sentence at the top of the screen that goes away by itself.
private struct NoticeBar: View {
    let text: String
    var body: some View {
        VStack {
            Text(text).font(Theme.Text.row).foregroundStyle(Theme.ink)
                .padding(.horizontal, Theme.Space.l).frame(minHeight: 44)
                .background(RoundedRectangle(cornerRadius: 6).fill(Theme.chalk))
                .padding(.top, 56)
            Spacer()
        }
    }
}

private final class MenuView: NSHostingView<MenuRoot> {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }  // the click that activates the app counts
    override var acceptsFirstResponder: Bool { false }  // the game view handles all keys

    /// While a binding waits for a key, every button and the wheel belong to it. The game view reads
    /// them. Only the button that cancels stays.
    override func hitTest(_ point: NSPoint) -> NSView? {
        let model = rootView.model
        if model.listening != nil, !model.cancelFrame.contains(convert(point, from: superview)) { return nil }
        return super.hitTest(point)
    }

    override func rightMouseDown(with event: NSEvent) { goBack() }
    override func otherMouseDown(with event: NSEvent) { if event.buttonNumber == 3 { goBack() } }

    /// Not from the screens that open by themselves, where "back" would start or end a run.
    private func goBack() {
        if rootView.model.page != .root { rootView.model.back() }
    }
}

@objc(SFMenu)
public final class Menu: NSObject {
    let model: MenuModel
    private let host: MenuView

    @objc public init(actions: any SFActions) {
        model = MenuModel(actions: actions)
        host = MenuView(rootView: MenuRoot(model: model, focus: model.focus))
        host.sizingOptions = []
        host.isHidden = true
    }

    @objc public var view: NSView { host }
    @objc public var isListening: Bool { model.listening != nil }

    @objc public func show(_ root: SFRoot, map: String?, progress: String, result: SFResult?) {
        host.isHidden = false
        model.show(root, map: map, progress: progress, result: result)
    }

    @objc public func hide() {
        model.show(.none, map: nil, progress: "", result: nil)
        leaveWhenEmpty()
    }

    /// Lets everything fade out, then leaves the picture to the game alone, so that nothing is composited over it.
    private func leaveWhenEmpty() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.28) { [self] in
            if model.root == .none, model.notice == nil { host.isHidden = true }
        }
    }

    @objc public func openPage(_ name: String) { model.openPage(name) }
    @objc public func handleKey(_ code: Int, characters: String) -> Bool { model.handleKey(code: code, characters: characters) }
    @objc public func capture(_ code: Int) -> Bool { model.captured(code: code) }
    @objc public func refresh() { model.refreshMaps() }

    @objc public func say(_ text: String) {
        withAnimation(Theme.screen) { model.notice = text }
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [self] in
            withAnimation(Theme.screen) { if model.notice == text { model.notice = nil } }
            leaveWhenEmpty()
        }
    }
}
