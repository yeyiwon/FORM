import AppKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
for n in [16, 32, 128, 256, 512] {
  for s in [1, 2] {
    let side = n * s
    let rep = NSBitmapImageRep(
      bitmapDataPlanes: nil, pixelsWide: side, pixelsHigh: side, bitsPerSample: 8,
      samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
      bytesPerRow: 0, bitsPerPixel: 0)!
    let g = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = g
    let c = g.cgContext
    c.scaleBy(x: CGFloat(side) / 1024, y: CGFloat(side) / 1024)
    let exterior = NSBezierPath(
      roundedRect: NSRect(x: 98, y: 98, width: 828, height: 828), xRadius: 190, yRadius: 190)
    NSGradient(
      starting: NSColor(srgbRed: 0.12, green: 0.34, blue: 0.31, alpha: 1),
      ending: NSColor(srgbRed: 0.03, green: 0.13, blue: 0.13, alpha: 1))!.draw(
        in: exterior, angle: -65)
    func plane(_ points: [CGPoint], _ tone: CGFloat) {
      c.beginPath()
      c.addLines(between: points)
      c.closePath()
      c.setFillColor(red: tone * 0.95, green: tone, blue: tone * 0.94, alpha: 1)
      c.fillPath()
    }
    plane(
      [
        CGPoint(x: 278, y: 318), CGPoint(x: 278, y: 693), CGPoint(x: 441, y: 621),
        CGPoint(x: 441, y: 226),
      ], 0.68)
    plane(
      [
        CGPoint(x: 278, y: 693), CGPoint(x: 586, y: 825), CGPoint(x: 754, y: 752),
        CGPoint(x: 441, y: 621),
      ], 1)
    plane(
      [
        CGPoint(x: 441, y: 621), CGPoint(x: 754, y: 752), CGPoint(x: 754, y: 645),
        CGPoint(x: 441, y: 514),
      ], 0.87)
    plane(
      [
        CGPoint(x: 441, y: 446), CGPoint(x: 677, y: 545), CGPoint(x: 677, y: 445),
        CGPoint(x: 441, y: 346),
      ], 0.96)
    g.flushGraphics()
    let name = "icon_\(n)x\(n)" + (s == 1 ? "" : "@2x") + ".png"
    try rep.representation(using: .png, properties: [:])!.write(
      to: folder.appendingPathComponent(name))
  }
}
