import SwiftUI

struct TitleScreen: View {
    @EnvironmentObject var model: MenuModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Spacer()
            HStack(alignment: .lastTextBaseline, spacing: 18) {
                Text(model.actions.appName).font(Theme.Text.mark).foregroundStyle(Theme.chalk)
                RampIcon(light: Theme.amber, dark: Theme.amber.mix(with: Theme.ink, by: 0.45)).frame(width: 74, height: 50)
            }
            .padding(.leading, -6)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(model.actions.appName)
            Spacer().frame(height: Theme.Space.xl)
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                if let map = model.map {
                    MenuItem(id: "title/0", label: "Play", note: map.title) { model.select { model.actions.playMap(map.name) } }
                }
                MenuItem(id: "title/1", label: "Maps") { model.open(.maps) }
                MenuItem(id: "title/2", label: "Settings") { model.open(.settings(.controls)) }
                MenuItem(id: "title/3", label: "Quit") { model.select { model.actions.quit() } }
            }
            Spacer()
            Footer(hints: [("↑ ↓", "choose"), ("Return", "select")])
        }
        .screenEdges()
    }
}

struct MapsScreen: View {
    @EnvironmentObject var model: MenuModel

    var body: some View {
        HStack(alignment: .top, spacing: Theme.Space.xxl) {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                Text("Maps").font(Theme.Text.title).foregroundStyle(Theme.chalk)
                if model.maps.isEmpty {
                    Text("There are no maps in this copy of the game. Install it again to get them back.")
                        .font(Theme.Text.body).foregroundStyle(Theme.quiet).frame(width: 380, alignment: .leading)
                }
                ScrollingList {
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        ForEach(model.maps.filter { !$0.community }, id: \.row) { map in MapRow(map: map) }
                        let community = model.maps.filter(\.community)
                        if !community.isEmpty {
                            Text("Community maps").font(Theme.Text.row).foregroundStyle(Theme.quiet)
                                .padding(.top, Theme.Space.l).padding(.bottom, Theme.Space.s).accessibilityAddTraits(.isHeader)
                        }
                        ForEach(community, id: \.row) { map in MapRow(map: map) }
                    }
                }
                Spacer(minLength: 0)
                Footer(back: "maps/back", hints: (model.maps.isEmpty ? [] : [("Return", "play"), ("→", "more")]) + [("Esc", "back")])
            }
            .frame(width: 440)
            if let map = model.map { MapDetail(map: map).id(map.name).transition(.opacity) }
        }
        .screenEdges()
    }
}

extension SFMap {
    var row: String { "maps/map/\(name)" }  // the id of its line in the list
}

private struct MapRow: View {
    @EnvironmentObject var model: MenuModel
    @EnvironmentObject var focus: FocusStore
    let map: SFMap

    var body: some View {
        let selected = focus.current == map.row, shown = model.map?.name == map.name
        HStack(spacing: Theme.Space.m) {
            VStack(alignment: .leading, spacing: 2) {
                Text(map.title).font(Theme.Text.item)
                Text(kind).font(Theme.Text.small).opacity(0.75)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(map.best ?? "Not finished").font(map.best == nil ? Theme.Text.small : Theme.Text.number).opacity(map.best == nil ? 0.6 : 1)
            }
        }
        .foregroundStyle(selected ? Theme.ink : Theme.chalk)
        .padding(.leading, selected || shown ? 20 : 0).padding(.trailing, 58)
        .frame(height: 68)
        .background(RampBar().fill(selected ? Theme.amber : Theme.chalk.opacity(shown ? 0.12 : 0)))
        .animation(Theme.quick, value: selected)
        .focusItem(map.row, reveal: { model.choose(map: map.name) }, click: { if shown { play() } }, activate: play)
    }

    private var kind: String {
        if map.training { return "\(map.movement), learn the basics" }
        return map.tier > 0 ? "\(map.movement), tier \(map.tier)" : map.movement
    }

    private func play() { model.select { model.actions.playMap(map.name) } }
}

private struct MapDetail: View {
    @EnvironmentObject var model: MenuModel
    let map: SFMap
    private let width: CGFloat = 800

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.l) {
            Group {
                if let image = map.thumbnail {
                    Image(nsImage: image).resizable().interpolation(.high).aspectRatio(contentMode: .fill)
                } else {
                    LinearGradient(colors: [Theme.chalk.opacity(0.16), Theme.chalk.opacity(0.05)], startPoint: .top, endPoint: .bottom)
                }
            }
            .frame(width: width, height: 450)
            .clipShape(RoundedRectangle(cornerRadius: 6))
            .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: Theme.Space.m) {
                Text(map.title).font(Theme.Text.title).foregroundStyle(Theme.chalk)
                if !map.detail.isEmpty {
                    Text(map.detail).font(Theme.Text.body).foregroundStyle(Theme.quiet).lineSpacing(3)
                        .lineLimit(3).fixedSize(horizontal: false, vertical: true)
                }
                if !map.credits.isEmpty {
                    Text(map.credits).font(Theme.Text.body).foregroundStyle(Theme.chalk).lineSpacing(3)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Text(facts).font(Theme.Text.body).foregroundStyle(Theme.quiet).lineSpacing(3)
            }
            .frame(width: 600, alignment: .leading)
            HStack(spacing: Theme.Space.m) {
                SmallButton(id: "maps/play", label: "Play", primary: true) { model.select { model.actions.playMap(map.name) } }
                if map.hasReplay { SmallButton(id: "maps/best", label: "Watch your best") { model.select { model.actions.watchBest(onMap: map.name) } } }
                if map.hasRoute { SmallButton(id: "maps/route", label: "Watch a clean run") { model.select { model.actions.watchRoute(onMap: map.name) } } }
            }
        }
        .frame(width: width, alignment: .leading)
    }

    private var facts: String {
        let finishes = map.finishes == 0 ? "" : map.finishes == 1 ? ", finished once" : ", finished \(map.finishes) times"
        let date = map.bestDate.map { "\nYour best is from \($0)." } ?? ""
        return map.stages + finishes + "." + date
    }
}

struct PauseScreen: View {
    @EnvironmentObject var model: MenuModel
    let replay: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Spacer()
            Text(replay ? "Replay paused" : "Paused").font(Theme.Text.title).foregroundStyle(Theme.chalk)
            Text(model.progress).font(Theme.Text.body.monospacedDigit()).foregroundStyle(Theme.quiet).padding(.top, Theme.Space.s)
            Spacer().frame(height: Theme.Space.xl)
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                MenuItem(id: "pause/0", label: "Resume") { model.select { model.actions.resume() } }
                MenuItem(id: "pause/1", label: replay ? "Watch from the start" : "Restart run") { model.select { model.actions.restart() } }
                MenuItem(id: "pause/2", label: "Maps") { model.open(.maps) }
                MenuItem(id: "pause/3", label: "Settings") { model.open(.settings(.controls)) }
                MenuItem(id: "pause/4", label: "Leave to title") { model.select { model.actions.leaveToTitle() } }
            }
            Spacer()
            Footer(hints: [("Return", "select"), ("Esc", "resume")])
        }
        .screenEdges()
    }
}

struct FinishScreen: View {
    @EnvironmentObject var model: MenuModel
    let result: SFResult

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Spacer()
            Text(result.mapTitle).font(Theme.Text.title).foregroundStyle(Theme.chalk)
            Text(result.movement).font(Theme.Text.body).foregroundStyle(Theme.quiet).padding(.top, Theme.Space.xs)
            Text(result.time).font(Theme.Text.time).foregroundStyle(result.isBest ? Theme.amber : Theme.chalk).padding(.top, Theme.Space.l)
            HStack(spacing: Theme.Space.m) {
                if let difference = result.difference {
                    Text(difference).font(Theme.Text.item.monospacedDigit()).foregroundStyle(result.pace == .ahead ? Theme.ahead : result.pace == .behind ? Theme.behind : Theme.chalk)
                }
                Text(verdict).font(Theme.Text.row).foregroundStyle(Theme.chalk)
            }
            Spacer().frame(height: Theme.Space.xl)
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                MenuItem(id: "finish/0", label: "Try again") { model.select { model.actions.restart() } }
                if let next = result.nextMapTitle { MenuItem(id: "finish/1", label: "Next map", note: next) { model.select { model.actions.playNextMap() } } }
                MenuItem(id: "finish/2", label: "Watch this run") { model.select { model.actions.watchLastRun() } }
                MenuItem(id: "finish/3", label: "Maps") { model.open(.maps) }
                MenuItem(id: "finish/4", label: "Leave to title") { model.select { model.actions.leaveToTitle() } }
            }
            Spacer()
            Footer(hints: [("Return", "select"), ("Esc", "maps")])
        }
        .screenEdges()
    }

    private var verdict: String {
        if result.isBest { return result.difference == nil ? "Your first finish here" : "New personal best" }
        if result.pace == .equal, result.difference != nil { return "Exactly your best" }
        return result.best.map { "Your best is \($0)" } ?? ""
    }
}

/// Leaves a line at the bottom see-through on purpose. If something opaque covers the whole game, macOS leaves the
/// game out of the picture and stops asking it for frames, often for good. Even 99.9% opaque counts as opaque.
struct LoadingScreen: View {
    @EnvironmentObject var model: MenuModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var moving = false

    var body: some View {
        ZStack(alignment: .bottomLeading) {
            Theme.ink
            if let image = model.map?.thumbnail {
                Image(nsImage: image).resizable().interpolation(.high).aspectRatio(contentMode: .fill)
                    .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity).clipped()
                    .overlay(LinearGradient(colors: [Theme.ink.opacity(0.25), Theme.ink.opacity(0.9)], startPoint: .center, endPoint: .bottom))
            }
            VStack(alignment: .leading, spacing: Theme.Space.m) {
                Text(model.map?.title ?? "").font(Theme.Text.title).foregroundStyle(Theme.chalk)
                Capsule().fill(Theme.chalk.opacity(0.2)).frame(width: 320, height: 4)
                    .overlay(alignment: .leading) {
                        Capsule().fill(Theme.amber).frame(width: 90).offset(x: moving ? 230 : 0)
                    }
                    .onAppear {
                        guard !reduceMotion else { return }
                        withAnimation(.easeInOut(duration: 0.9).repeatForever(autoreverses: true)) { moving = true }
                    }
                    .accessibilityLabel("Loading")
            }
            .padding(Theme.Space.edge)
        }
        .padding(.bottom, 1)
        .background(Theme.ink.opacity(0.9))
        .ignoresSafeArea()
    }
}

extension View {
    func screenEdges() -> some View {
        padding(.horizontal, Theme.Space.edge).padding(.top, 72).padding(.bottom, 48)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}
