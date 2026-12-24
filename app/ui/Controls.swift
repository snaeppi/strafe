import SwiftUI

/// A line in a menu. The selected one becomes a solid bar with a ramp-cut end.
struct MenuItem: View {
    @EnvironmentObject var focus: FocusStore
    let id: String
    let label: String
    var note: String?
    var width: CGFloat = 430
    let action: () -> Void

    private var selected: Bool { focus.current == id }

    var body: some View {
        HStack(spacing: Theme.Space.m) {
            Text(label).font(Theme.Text.item)
            if let note {
                Text(note).font(Theme.Text.row).opacity(0.75).lineLimit(1)
            }
            Spacer(minLength: 0)
        }
        .foregroundStyle(selected ? Theme.ink : Theme.chalk)
        .padding(.leading, selected ? 20 : 0)
        .padding(.trailing, 48)
        .frame(width: width, height: 52)
        .background(alignment: .leading) {
            RampBar().fill(Theme.amber).opacity(selected ? 1 : 0).scaleEffect(x: selected ? 1 : 0.94, anchor: .leading)
        }
        .animation(Theme.quick, value: selected)
        .focusItem(id, activate: action)
        .accessibilityLabel(label)
    }
}

/// An action next to what it acts on, sized to its text.
struct SmallButton: View {
    @EnvironmentObject var focus: FocusStore
    let id: String
    let label: String
    var primary = false
    let action: () -> Void

    private var selected: Bool { focus.current == id }

    var body: some View {
        Text(label)
            .font(Theme.Text.row)
            .foregroundStyle(selected || primary ? Theme.ink : Theme.chalk)
            .padding(.leading, 18).padding(.trailing, primary ? 48 : 32)
            .frame(height: 40)
            .background(RampBar().fill(selected ? Theme.amber : Theme.chalk.opacity(primary ? 1 : 0.12)))
            .animation(Theme.quick, value: selected)
            .focusItem(id, activate: action)
    }
}

/// The bottom line of a screen: the way back, and what the keys do for a player who uses them.
struct Footer: View {
    @EnvironmentObject var model: MenuModel
    @EnvironmentObject var focus: FocusStore
    var back: String?  // id of the button
    let hints: [(key: String, does: String)]

    var body: some View {
        HStack(spacing: Theme.Space.l) {
            if let back { SmallButton(id: back, label: "Back") { model.back() } }
            if focus.byKeyboard { KeyHints(hints: hints).transition(.opacity) }
        }
        .fixedSize()
        .frame(height: 40)
        .animation(Theme.quick, value: focus.byKeyboard)
    }
}

/// A list that scrolls with the wheel, follows the arrow keys, and fades out where there is more of it.
/// A ForEach over strings in it has to use the ids of its items, or SwiftUI does not find them.
struct ScrollingList<Content: View>: View {
    @EnvironmentObject var focus: FocusStore
    @ViewBuilder let content: Content
    @State private var more = More()

    private struct More: Equatable { var above = false, below = false }

    var body: some View {
        ScrollViewReader { scroll in
            ScrollView(showsIndicators: false) { content }
                .onScrollGeometryChange(for: More.self) { view in
                    More(above: view.contentOffset.y > 1, below: view.contentOffset.y + view.containerSize.height < view.contentSize.height - 1)
                } action: { more = $1 }
                .mask {
                    ZStack {
                        VStack {
                            LinearGradient(colors: [.black.opacity(more.above ? 0 : 1), .black], startPoint: .top, endPoint: .bottom).frame(height: 40)
                            Spacer()
                            LinearGradient(colors: [.black, .black.opacity(more.below ? 0 : 1)], startPoint: .top, endPoint: .bottom).frame(height: 40)
                        }
                        Rectangle().padding(.vertical, 38)  // overlaps, or a hairline shows where they meet between two pixels
                    }
                }
                .onChange(of: focus.current) { before, now in
                    guard focus.byKeyboard, let now, let to = focus.items[now]?.frame else { return }
                    let down = to.midY >= before.flatMap { focus.items[$0]?.frame.midY } ?? 0
                    withAnimation(Theme.quick) { scroll.scrollTo(now, anchor: UnitPoint(x: 0.5, y: down ? 0.85 : 0.15)) }
                }
        }
    }
}

private struct KeyHints: View {
    let hints: [(key: String, does: String)]
    var body: some View {
        HStack(spacing: Theme.Space.l) {
            ForEach(hints, id: \.key) { hint in
                HStack(spacing: Theme.Space.s) {
                    Text(hint.key).font(Theme.Text.small.bold()).foregroundStyle(Theme.chalk)
                        .padding(.horizontal, 8).frame(height: 24)
                        .background(RoundedRectangle(cornerRadius: 5).fill(Theme.chalk.opacity(0.16)))
                    Text(hint.does).font(Theme.Text.small).foregroundStyle(Theme.quiet)
                }
            }
        }
    }
}

// MARK: Settings rows

private struct RowFrame<Trailing: View>: View {
    let label: String
    let selected: Bool
    @ViewBuilder let trailing: Trailing

    var body: some View {
        HStack(spacing: Theme.Space.l) {
            Text(label).font(Theme.Text.row).foregroundStyle(Theme.chalk)
            Spacer(minLength: Theme.Space.m)
            trailing
        }
        .padding(.leading, 20).padding(.trailing, 24)
        .frame(height: 46)
        .background(alignment: .leading) {
            RoundedRectangle(cornerRadius: 4).fill(Theme.chalk.opacity(selected ? 0.12 : 0))
                .overlay(alignment: .leading) { Rectangle().fill(Theme.amber).frame(width: 4).opacity(selected ? 1 : 0) }
        }
        .animation(Theme.quick, value: selected)
    }
}

struct SettingRow: View {
    @EnvironmentObject var model: MenuModel
    @EnvironmentObject var focus: FocusStore
    let id: String
    let setting: SFSetting

    private var selected: Bool { focus.current == id }
    private var value: Float { model.value(setting) }
    private var isBar: Bool { setting.kind == .number || setting.kind == .percent }

    var body: some View {
        RowFrame(label: setting.label, selected: selected) {
            switch setting.kind {
            case .toggle: toggle
            case .choice: choice
            default: number
            }
        }
        .focusItem(id, adjust: { model.adjust(setting, by: $0) }, click: isBar ? {} : nil) { model.adjust(setting, by: 1) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(setting.label)
        .accessibilityValue(shownValue)
    }

    private var shownValue: String {
        switch setting.kind {
        case .toggle: value == 0 ? "Off" : "On"
        case .choice: setting.choices[min(Int(value), setting.choices.count - 1)]
        case .percent: "\(Int((value * 100).rounded()))%"
        default: value.formatted(.number.precision(.fractionLength(setting.step >= 1 ? 0...0 : 1...3)).locale(Locale(identifier: "en_US")))
        }
    }

    private var toggle: some View {
        HStack(spacing: Theme.Space.m) {
            Text(shownValue).font(Theme.Text.row).foregroundStyle(value == 0 ? Theme.quiet : Theme.chalk)
            Capsule().fill(value == 0 ? Theme.chalk.opacity(0.2) : Theme.amber)
                .frame(width: 42, height: 22)
                .overlay(alignment: value == 0 ? .leading : .trailing) {
                    Circle().fill(value == 0 ? Theme.chalk : Theme.ink).padding(3)
                }
                .animation(Theme.quick, value: value)
        }
    }

    private var choice: some View {
        HStack(spacing: Theme.Space.m) {
            arrow(-1)
            Text(shownValue).font(Theme.Text.row.monospacedDigit()).foregroundStyle(Theme.chalk).lineLimit(1).frame(width: 190)
            arrow(1)
        }
    }

    private func arrow(_ steps: Int) -> some View {
        Image(systemName: steps < 0 ? "chevron.left" : "chevron.right")
            .font(.system(size: 13, weight: .bold)).foregroundStyle(selected ? Theme.amber : Theme.quiet)
            .frame(width: 28, height: 28).contentShape(Rectangle())
            .onTapGesture { model.adjust(setting, by: steps) }
    }

    private var number: some View {
        HStack(spacing: Theme.Space.l) {
            Slider(value: value, range: setting.minimum...setting.maximum, highlighted: selected) { raw in
                model.set(setting, (raw / setting.step).rounded() * setting.step)
            }
            Text(model.typedText(for: setting).map { $0 + "_" } ?? shownValue)
                .font(Theme.Text.number).foregroundStyle(model.typedText(for: setting) != nil ? Theme.amber : Theme.chalk)
                .frame(width: 84, alignment: .trailing)
        }
    }
}

private struct Slider: View {
    let value: Float
    let range: ClosedRange<Float>
    let highlighted: Bool
    let change: (Float) -> Void
    private let width: CGFloat = 240

    var body: some View {
        let share = CGFloat((value - range.lowerBound) / (range.upperBound - range.lowerBound))
        ZStack(alignment: .leading) {
            Capsule().fill(Theme.chalk.opacity(0.2)).frame(height: 4)
            Capsule().fill(highlighted ? Theme.amber : Theme.chalk.opacity(0.75)).frame(width: max(4, width * share), height: 4)
            Circle().fill(Theme.chalk).frame(width: 16, height: 16).offset(x: (width - 16) * share)
        }
        .frame(width: width, height: 30)
        .contentShape(Rectangle())
        .gesture(DragGesture(minimumDistance: 0).onChanged { drag in
            let x = min(max((drag.location.x - 8) / (width - 16), 0), 1)
            change(range.lowerBound + Float(x) * (range.upperBound - range.lowerBound))
        })
    }
}

struct BindingRow: View {
    @EnvironmentObject var model: MenuModel
    @EnvironmentObject var focus: FocusStore
    let scope: String
    let binding: SFBinding
    let maximumKeys: Int

    private var ids: [String] { (0...binding.keyCodes.count).map { "\(scope)\(binding.action)/\($0)" } }
    private var selected: Bool { ids.contains(focus.current ?? "") }

    var body: some View {
        RowFrame(label: binding.label, selected: selected) {
            HStack(spacing: Theme.Space.s) {
                if binding.keyCodes.isEmpty, model.listening?.action != binding.action {
                    Text("No key").font(Theme.Text.row).foregroundStyle(Theme.quiet)
                }
                ForEach(Array(binding.keyCodes.enumerated()), id: \.offset) { index, code in
                    chip(ids[index], text: binding.keyNames[index], code: code.intValue)
                }
                if binding.keyCodes.count < maximumKeys { chip(ids.last!, text: "Add", code: -1) }
            }
        }
    }

    private func chip(_ id: String, text: String, code: Int) -> some View {
        let listens = model.listening == .init(action: binding.action, replacing: code)
        let current = focus.current == id
        return HStack(spacing: Theme.Space.s) {
            HStack(spacing: 0) {
                Text(listens ? "Press a key" : text).padding(.leading, 12).padding(.trailing, code < 0 || listens ? 12 : 4)
                if code >= 0, !listens { cross(code) }
            }
            .font(Theme.Text.small.weight(.semibold))
            .foregroundStyle(listens || current ? Theme.ink : code < 0 ? Theme.quiet : Theme.chalk)
            .frame(minWidth: 40).frame(height: 28)
            .background(RoundedRectangle(cornerRadius: 5).fill(listens || current ? Theme.amber : Theme.chalk.opacity(code < 0 ? 0.06 : 0.16)))
            .animation(Theme.quick, value: current)
            .focusItem(id, remove: code < 0 ? nil : { model.removeKey(code, from: binding.action) }) {
                model.listen(action: binding.action, replacing: code)
            }
            if listens { cancel }
        }
    }

    private func cross(_ code: Int) -> some View {
        Image(systemName: "xmark").font(.system(size: 9, weight: .bold)).opacity(0.55)
            .frame(width: 24, height: 28).contentShape(Rectangle())
            .onTapGesture { model.removeKey(code, from: binding.action) }
            .accessibilityLabel("Remove")
    }

    private var cancel: some View {
        Text("Cancel").font(Theme.Text.small.weight(.semibold)).foregroundStyle(Theme.chalk)
            .padding(.horizontal, 12).frame(height: 28)
            .background(RoundedRectangle(cornerRadius: 5).fill(Theme.chalk.opacity(0.16)))
            .contentShape(Rectangle())
            .onGeometryChange(for: CGRect.self, of: { $0.frame(in: .global) }) { model.cancelFrame = $0 }
            .onTapGesture { model.stopListening() }
    }
}
