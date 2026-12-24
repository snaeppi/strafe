// Draws the app icon and writes resources/AppIcon.icns.
//
//     swift app/tools/make_icon.swift app/resources/AppIcon.icns
import AppKit

func color(_ hex: UInt32, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: CGColorSpace(name: CGColorSpace.displayP3)!,
            components: [CGFloat(hex >> 16 & 255) / 255, CGFloat(hex >> 8 & 255) / 255, CGFloat(hex & 255) / 255, alpha])!
}

func gradient(_ stops: [(CGFloat, CGColor)]) -> CGGradient {
    CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.displayP3)!, colors: stops.map(\.1) as CFArray, locations: stops.map(\.0))!
}

/// A surf ramp running to the horizon at dusk, and the line of someone riding it.
func draw(_ c: CGContext, size: CGFloat) {
    c.scaleBy(x: size / 1024, y: size / 1024)
    let plate = CGPath(roundedRect: CGRect(x: 100, y: 100, width: 824, height: 824), cornerWidth: 186, cornerHeight: 186, transform: nil)
    c.saveGState()
    c.setShadow(offset: CGSize(width: 0, height: -12 * size / 1024), blur: 28 * size / 1024, color: color(0x000000, 0.35))
    c.addPath(plate); c.setFillColor(color(0x0D1B2A)); c.fillPath()
    c.restoreGState()
    c.addPath(plate); c.clip()

    let horizon: CGFloat = 470
    c.drawLinearGradient(gradient([(0, color(0xFFC765)), (0.22, color(0xF0905A)), (0.55, color(0x3B5478)), (1, color(0x12263C))]),
                         start: CGPoint(x: 0, y: horizon), end: CGPoint(x: 0, y: 924), options: [])
    c.drawLinearGradient(gradient([(0, color(0x0A1522)), (1, color(0x2A4560))]), start: CGPoint(x: 0, y: 100), end: CGPoint(x: 0, y: horizon), options: [])

    c.saveGState()
    c.addEllipse(in: CGRect(x: 640 - 84, y: horizon - 30, width: 168, height: 168))
    c.addRect(CGRect(x: 0, y: 0, width: 1024, height: horizon))
    c.clip(using: .evenOdd)
    c.addEllipse(in: CGRect(x: 640 - 84, y: horizon - 30, width: 168, height: 168))
    c.clip()
    c.setFillColor(color(0xFFF1CF)); c.fill(CGRect(x: 0, y: horizon, width: 1024, height: 600))
    c.restoreGState()

    func face(_ points: [(CGFloat, CGFloat)], _ from: CGColor, _ to: CGColor, _ a: CGPoint, _ b: CGPoint) {
        c.saveGState()
        c.beginPath(); c.addLines(between: points.map { CGPoint(x: $0.0, y: $0.1) }); c.closePath(); c.clip()
        c.drawLinearGradient(gradient([(0, from), (1, to)]), start: a, end: b, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        c.restoreGState()
    }
    // The ridge runs from the near end to a point below the sun. The side face is lit, the end in shade.
    let far = (CGFloat(640), horizon + 2), near = (CGFloat(352), CGFloat(700)), foot = CGFloat(470)
    face([near, far, (1060, 60), (foot, 60)], color(0xFFBC33), color(0xD46A28), CGPoint(x: 600, y: 560), CGPoint(x: 700, y: 90))
    face([near, (foot, 60), (-60, 60)], color(0x34587C), color(0x14283D), CGPoint(x: 352, y: 700), CGPoint(x: 200, y: 100))

    // The ridden line: enters low, climbs towards the crest and leaves into the light.
    c.beginPath()
    // Thinner with distance, so it lies on the face.
    c.move(to: CGPoint(x: 590, y: 60))
    c.addCurve(to: CGPoint(x: 640, y: horizon + 2), control1: CGPoint(x: 470, y: 330), control2: CGPoint(x: 520, y: 500))
    c.addCurve(to: CGPoint(x: 682, y: 60), control1: CGPoint(x: 545, y: 480), control2: CGPoint(x: 530, y: 330))
    c.closePath()
    c.setFillColor(color(0xFFFFFF)); c.fillPath()
}

let output = CommandLine.arguments[1]
let folder = NSTemporaryDirectory() + "AppIcon-\(getpid()).iconset"
try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
for points in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = points * scale
        let context = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8, bytesPerRow: 0,
                                space: CGColorSpace(name: CGColorSpace.displayP3)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.interpolationQuality = .high
        draw(context, size: CGFloat(pixels))
        let png = NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!
        try png.write(to: URL(fileURLWithPath: "\(folder)/icon_\(points)x\(points)\(scale == 2 ? "@2x" : "").png"))
    }
}
let tool = Process()
tool.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
tool.arguments = ["-c", "icns", folder, "-o", output]
try tool.run()
tool.waitUntilExit()
if CommandLine.arguments.count > 2 { try FileManager.default.copyItem(atPath: "\(folder)/icon_512x512.png", toPath: CommandLine.arguments[2]) }
try FileManager.default.removeItem(atPath: folder)
exit(tool.terminationStatus)
