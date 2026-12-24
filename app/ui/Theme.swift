import SwiftUI

/// Colours, type and spacing of every menu. The HUD uses the same colours.
enum Theme {
    static let ink = Color(.displayP3, red: 0.051, green: 0.106, blue: 0.165)
    static let chalk = Color(.displayP3, red: 0.961, green: 0.969, blue: 0.973)
    static let amber = Color(.displayP3, red: 1.0, green: 0.698, blue: 0.102)
    static let ahead = Color(.displayP3, red: 0.42, green: 0.88, blue: 0.67)
    static let behind = Color(.displayP3, red: 1.0, green: 0.51, blue: 0.44)
    static let quiet = chalk.opacity(0.66)
    static let line = chalk.opacity(0.16)

    enum Space {
        static let xs: CGFloat = 4, s: CGFloat = 8, m: CGFloat = 16, l: CGFloat = 24, xl: CGFloat = 40, xxl: CGFloat = 64
        static let edge: CGFloat = 96
    }

    enum Text {
        static let mark = Font.system(size: 116, weight: .heavy).width(.expanded)
        static let time = Font.system(size: 92, weight: .bold).width(.expanded)
        static let title = Font.system(size: 40, weight: .bold).width(.expanded)
        static let item = Font.system(size: 22, weight: .semibold).width(.expanded)
        static let number = Font.system(size: 17, weight: .semibold).width(.expanded).monospacedDigit()
        static let row = Font.system(size: 17, weight: .medium)
        static let body = Font.system(size: 16, weight: .regular)
        static let small = Font.system(size: 13, weight: .medium)
    }

    static let quick = Animation.easeOut(duration: 0.12)
    static let screen = Animation.easeOut(duration: 0.24)
}

/// A bar whose end is cut at the angle of a surf ramp. Marks what is selected, everywhere.
struct RampBar: Shape {
    static let slope = tan(Angle.degrees(55).radians)
    func path(in r: CGRect) -> Path {
        let cut = r.height / Self.slope
        return Path { p in
            p.move(to: CGPoint(x: r.minX, y: r.minY))
            p.addLine(to: CGPoint(x: r.maxX - cut, y: r.minY))
            p.addLine(to: CGPoint(x: r.maxX, y: r.maxY))
            p.addLine(to: CGPoint(x: r.minX, y: r.maxY))
            p.closeSubpath()
        }
    }
}

/// A surf ramp seen from its end: one lit face, one in shade.
struct RampIcon: View {
    var light: Color
    var dark: Color
    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            Path { p in p.addLines([CGPoint(x: 0, y: h), CGPoint(x: w * 0.42, y: 0), CGPoint(x: w * 0.58, y: h)]) }.fill(light)
            Path { p in p.addLines([CGPoint(x: w * 0.42, y: 0), CGPoint(x: w, y: h), CGPoint(x: w * 0.58, y: h)]) }.fill(dark)
        }
    }
}

/// Darkens the live picture just enough for text on top of it.
struct Scrim: View {
    var full: Bool

    // Eased at both ends. A straight ramp shows an edge where it starts and stops.
    private static let fade: [Gradient.Stop] = (0...16).map { i in
        let x = Double(i) / 16
        return .init(color: Theme.ink.opacity(0.92 * (1 - x * x * (3 - 2 * x))), location: 0.14 + 0.66 * x)
    }

    var body: some View {
        ZStack {
            Theme.ink.opacity(full ? 0.86 : 0.12)
            LinearGradient(stops: Self.fade, startPoint: .leading, endPoint: .trailing)
                .opacity(full ? 0 : 1)
        }
        .ignoresSafeArea()
    }
}
