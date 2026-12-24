import SwiftUI

enum Direction { case up, down, left, right }

/// Picks the item to move to when the player presses an arrow key. Items that overlap the current
/// one across the direction of travel win over nearer ones that are off to the side.
func nextFocus(from: CGRect, among items: [(id: String, frame: CGRect)], towards direction: Direction) -> String? {
    func score(_ r: CGRect) -> CGFloat? {
        let ahead: CGFloat, near: ClosedRange<CGFloat>, other: ClosedRange<CGFloat>
        switch direction {
        case .up: ahead = from.midY - r.midY
        case .down: ahead = r.midY - from.midY
        case .left: ahead = from.midX - r.midX
        case .right: ahead = r.midX - from.midX
        }
        guard ahead > 1 else { return nil }
        if direction == .up || direction == .down {
            // Items on the same row are beside, not above or below.
            guard r.maxY <= from.minY + from.height / 2 || r.minY >= from.maxY - from.height / 2 else { return nil }
            near = from.minX...from.maxX
            other = r.minX...r.maxX
        } else {
            guard r.maxX <= from.minX + 1 || r.minX >= from.maxX - 1 else { return nil }
            near = from.minY...from.maxY
            other = r.minY...r.maxY
        }
        let gap = max(0, near.lowerBound - other.upperBound, other.lowerBound - near.upperBound)
        return ahead + (near.overlaps(other) ? 0 : 200 + 3 * gap)
    }
    return items.compactMap { item in score(item.frame).map { (item.id, $0) } }.min { $0.1 < $1.1 }?.0
}

/// Which control is selected. Keyboard and mouse share it, so there is only ever one highlight.
final class FocusStore: ObservableObject {
    /// A view on its way out may share its id with the one that replaces it, and may still be drawn
    /// again. The younger one owns the item.
    final class Owner {
        private static var count = 0
        let born: Int
        init() {
            Self.count += 1
            born = Self.count
        }
    }

    struct Item {
        weak var owner: Owner?
        var frame: CGRect = .zero
        var does = Actions()
    }

    /// What an item does. The pointer passes over many items on its way to one, so passing does nothing.
    struct Actions {
        var reveal: () -> Void = {}  // when the arrow keys arrive, and with every press
        var click: () -> Void = {}
        var activate: () -> Void = {}  // Return
        var adjust: ((Int) -> Void)?
        var remove: (() -> Void)?
    }

    @Published private(set) var current: String?
    /// What the player used last. Hints about keys are only shown to someone who uses them.
    @Published private(set) var byKeyboard = false
    var onMove: () -> Void = {}
    /// Lets a screen decide where the player arrives when crossing between its columns.
    var arrival: (_ from: String, _ to: String) -> String = { $1 }
    var pointer: () -> CGPoint = { NSEvent.mouseLocation }
    private(set) var items: [String: Item] = [:]
    private var scope = ""
    private var remembered: [String: String] = [:]
    private var restingPointer: CGPoint?  // where it was when a key was pressed

    var item: Item? { current.flatMap { items[$0] } }

    /// Only items whose id starts with the scope take part. Going back to a screen returns to the
    /// item that was selected there.
    func enter(scope: String, first: String) {
        if let current { remembered[self.scope] = current }
        self.scope = scope
        current = remembered[scope] ?? scope + first
    }

    func forget(scope: String) { remembered[scope] = nil }

    func register(_ id: String, owner: Owner, does actions: Actions) {
        if let other = items[id]?.owner, other.born > owner.born { return }
        items[id, default: Item()].owner = owner
        items[id]?.does = actions
    }
    func place(_ id: String, owner: Owner, frame: CGRect) {
        if items[id]?.owner === owner { items[id]?.frame = frame }
    }
    func unregister(_ id: String, owner: Owner) {
        if items[id]?.owner === owner { items[id] = nil }
    }

    // MARK: Mouse

    func hover(_ id: String) {
        // Lists scroll and screens change under a pointer that lies still. Only a hand that moves it
        // takes the highlight from the keyboard.
        guard pointer() != restingPointer else { return }
        restingPointer = nil
        if byKeyboard { byKeyboard = false }
        guard id.hasPrefix(scope), id != current else { return }
        current = id
        onMove()
    }

    func click(_ id: String, _ does: Actions) {
        guard id.hasPrefix(scope) else { return }
        restingPointer = nil
        hover(id)
        does.reveal()
        does.click()
    }

    // MARK: Keyboard

    func usesKeyboard() {
        restingPointer = pointer()
        if !byKeyboard { byKeyboard = true }
    }

    func select(_ id: String) {
        current = id
        items[id]?.does.reveal()
    }

    func activate() {
        item?.does.reveal()
        item?.does.activate()
    }

    func move(_ direction: Direction) {
        let candidates = items.filter { $0.key.hasPrefix(scope) }.map { (id: $0.key, frame: $0.value.frame) }.sorted { $0.id < $1.id }
        guard let current, let from = items[current]?.frame else {
            self.current = candidates.min { ($0.frame.minY, $0.frame.minX) < ($1.frame.minY, $1.frame.minX) }?.id
            return
        }
        guard let next = nextFocus(from: from, among: candidates.filter { $0.id != current }, towards: direction) else { return }
        select(arrival(current, next))
        onMove()
    }
}

private struct FocusItem: ViewModifier {
    @EnvironmentObject var focus: FocusStore
    let id: String
    let does: FocusStore.Actions
    @State private var owner = FocusStore.Owner()

    func body(content: Content) -> some View {
        let _ = focus.register(id, owner: owner, does: does)
        content
            .contentShape(Rectangle())
            .onGeometryChange(for: CGRect.self, of: { $0.frame(in: .global) }) { focus.place(id, owner: owner, frame: $0) }
            .onContinuousHover { if case .active = $0 { focus.hover(id) } }
            .onTapGesture { focus.click(id, does) }
            .onDisappear { focus.unregister(id, owner: owner) }
            .id(id)
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { focus.click(id, does) }
    }
}

extension View {
    /// Makes the view selectable with arrow keys and the mouse. A click does the same as Return, unless `click` is given.
    func focusItem(_ id: String, reveal: @escaping () -> Void = {}, adjust: ((Int) -> Void)? = nil, remove: (() -> Void)? = nil,
                   click: (() -> Void)? = nil, activate: @escaping () -> Void) -> some View {
        modifier(FocusItem(id: id, does: .init(reveal: reveal, click: click ?? activate, activate: activate, adjust: adjust, remove: remove)))
    }
}
