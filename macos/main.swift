import AppKit
import Darwin

private let engine = Bundle.main.resourceURL!.appendingPathComponent("Studio")
private let testing = CommandLine.arguments.contains("--self-test")
private let home =
  testing ? ProcessInfo.processInfo.environment["HOME"] ?? NSHomeDirectory() : NSHomeDirectory()
private let root = URL(fileURLWithPath: home).appendingPathComponent(
  "Library/Application Support/FORM")
private let green = NSColor(name: nil) { appearance in
  appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
    ? NSColor(srgbRed: 0.43, green: 0.84, blue: 0.72, alpha: 1)
    : NSColor(srgbRed: 0.03, green: 0.39, blue: 0.31, alpha: 1)
}
private enum Phase: String {
  case engine = "Blender 설치"
  case ai = "로컬 AI 준비"
  case studio = "스튜디오 실행"
}
private struct Problem: Error { let detail: String }

private final class Launcher: NSObject, NSApplicationDelegate, NSWindowDelegate {
  let window = NSWindow(
    contentRect: NSRect(x: 0, y: 0, width: 502, height: 306),
    styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
  let heading = NSTextField(labelWithString: "")
  let detail = NSTextField(wrappingLabelWithString: "")
  let bar = NSProgressIndicator()
  let primary = NSButton(), secondary = NSButton()
  private var address: URL?
  private var process: Process?
  private var input: Pipe?
  private var closing = false
  private var basic = false
  private var retrying = false
  private var transfer: Timer?
  private var lockFD: Int32 = -1

  func applicationDidFinishLaunching(_ notification: Notification) {
    let menu = NSMenu()
    let appMenu = NSMenu()
    let item = NSMenuItem()
    item.submenu = appMenu
    menu.addItem(item)
    appMenu.addItem(
      withTitle: "FORM 가리기", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
    appMenu.addItem(.separator())
    appMenu.addItem(
      withTitle: "FORM 종료", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    NSApp.mainMenu = menu
    window.title = "FORM Studio"
    window.isReleasedWhenClosed = false
    window.delegate = self
    let view = window.contentView!
    let title = NSTextField(labelWithString: "FORM")
    title.font = .systemFont(ofSize: 21, weight: .bold)
    let subtitle = NSTextField(labelWithString: "ARCHITECTURAL STUDIO")
    subtitle.font = .systemFont(ofSize: 10, weight: .medium)
    subtitle.textColor = .secondaryLabelColor
    let icon = NSImageView(image: NSApp.applicationIconImage)
    icon.frame = NSRect(x: 20, y: 227, width: 62, height: 62)
    title.frame = NSRect(x: 88, y: 255, width: 340, height: 28)
    subtitle.frame = NSRect(x: 89, y: 237, width: 340, height: 16)
    heading.font = .systemFont(ofSize: 19, weight: .semibold)
    heading.frame = NSRect(x: 30, y: 176, width: 445, height: 30)
    detail.frame = NSRect(x: 30, y: 81, width: 445, height: 65)
    detail.textColor = .secondaryLabelColor
    detail.font = .systemFont(ofSize: 13)
    bar.style = .bar
    bar.frame = NSRect(x: 32, y: 149, width: 438, height: 18)
    for element in [icon, title, subtitle, heading, detail, bar, primary, secondary] as [NSView] {
      view.addSubview(element)
    }
    for button in [primary, secondary] {
      button.bezelStyle = .rounded
      button.target = self
    }
    primary.frame = NSRect(x: 322, y: 23, width: 160, height: 36)
    secondary.frame = NSRect(x: 16, y: 23, width: 160, height: 36)
    primary.keyEquivalent = "\r"
    primary.action = #selector(primaryAction)
    secondary.action = #selector(secondaryAction)
    window.center()
    window.makeKeyAndOrderFront(nil)
    if !testing { NSApp.activate(ignoringOtherApps: true) }
    do {
      try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
      lockFD = open(root.appendingPathComponent("launch.lock").path, O_RDWR | O_CREAT, 0o600)
      guard lockFD >= 0 && flock(lockFD, LOCK_EX | LOCK_NB) == 0 else {
        throw Problem(detail: "이미 실행 중인 FORM 창을 확인해 주세요.")
      }
      start(ai: true)
    } catch { fail(.engine, error, canRetry: false) }
  }

  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
    window.makeKeyAndOrderFront(nil)
    if address != nil { showBrowser() }
    return true
  }

  private func status(_ title: String, _ text: String, active: Bool = true) {
    transfer?.invalidate()
    transfer = nil
    bar.isIndeterminate = true
    heading.stringValue = title
    detail.stringValue = text
    bar.isHidden = !active
    if active { bar.startAnimation(nil) } else { bar.stopAnimation(nil) }
    if testing { print(title) }
  }

  private func trackModel(_ line: String) {
    let fields = line.split(separator: " ")
    guard fields.count >= 4, let total = Double(fields[2].dropFirst()), total > 0 else { return }
    let part = URL(fileURLWithPath: home).appendingPathComponent(".form-local/sdxl-v1/")
      .appendingPathComponent(String(fields[1]) + ".partial")
    transfer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
      guard let self, let bytes = try? part.resourceValues(forKeys: [.fileSizeKey]).fileSize else {
        return
      }
      let received = min(total, Double(bytes) / 1_000_000)
      self.bar.isIndeterminate = false
      self.bar.doubleValue = 100 * received / total
      self.detail.stringValue =
        "모델 파일 " + fields[0] + "    " + String(Int(received)) + " / " + String(Int(total))
        + " MB\n중단된 다운로드는 다음 실행에서 이어받습니다."
    }
  }

  private func start(ai: Bool) {
    retrying = false
    basic = !ai
    address = nil
    primary.isHidden = true
    secondary.title = "취소"
    heading.textColor = .labelColor
    status("렌더링 환경 확인 중", "첫 실행 시 Blender와 전용 Python, 로컬 AI를 준비합니다.\n모델 약 7.3 GB와 추가 실행 파일을 받습니다.")
    DispatchQueue.global(qos: .userInitiated).async { self.run(ai: ai) }
  }

  // Read both streams off the main thread. Never persist a local session URL.
  private func execute(
    _ executable: URL, _ arguments: [String], blender: URL? = nil,
    onLine: @escaping (String) -> Void
  ) throws {
    let proc = Process()
    let stdinPipe = Pipe()
    let output = Pipe()
    proc.executableURL = executable
    proc.arguments = arguments
    proc.currentDirectoryURL = engine
    proc.standardInput = stdinPipe
    proc.standardOutput = output
    proc.standardError = output
    var env = [
      "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
      "HOME": home, "USER": NSUserName(), "LANG": "en_US.UTF-8",
      "TMPDIR": NSTemporaryDirectory(), "PYTHONDONTWRITEBYTECODE": "1",
    ]
    if let blender { env["FORM_BLENDER"] = blender.path }
    proc.environment = env
    try DispatchQueue.main.sync {
      guard !closing else { throw Problem(detail: "종료 중") }
      try proc.run()
      self.process = proc
      self.input = stdinPipe
    }
    var pending = Data()
    while true {
      let chunk = output.fileHandleForReading.availableData
      if chunk.isEmpty { break }
      pending.append(chunk)
      while let end = pending.firstIndex(of: 10) {
        onLine(String(decoding: pending[..<end], as: UTF8.self).trimmingCharacters(in: .newlines))
        pending.removeSubrange(...end)
      }
      if pending.count > 65536 { pending.removeAll(keepingCapacity: true) }
    }
    if !pending.isEmpty { onLine(String(decoding: pending, as: UTF8.self)) }
    proc.waitUntilExit()
    DispatchQueue.main.sync {
      self.process = nil
      self.input = nil
    }
    guard proc.terminationStatus == 0 else {
      throw Problem(detail: "인터넷 연결과 디스크 여유 공간을 확인한 뒤 다시 시도하세요. (오류 \(proc.terminationStatus))")
    }
  }

  private func run(ai: Bool) {
    var phase = Phase.engine
    var issue: String?
    func update(_ title: String, _ text: String) {
      DispatchQueue.main.async { self.status(title, text) }
    }
    do {
      var bundle: URL?
      try execute(URL(fileURLWithPath: "/bin/bash"), ["blender.sh"]) { line in
        switch line {
        case "FORM_BLENDER_DOWNLOAD":
          update("Blender 다운로드 중", "공식 Apple Silicon 버전을 받습니다. 약 346 MB")
        case "FORM_BLENDER_INSTALL": update("Blender 설치 중", "파일 무결성과 Blender 개발사 서명을 확인하고 있습니다.")
        case "FORM_BLENDER_DAMAGED", "FORM_BLENDER_SIGNATURE", "FORM_CHECKSUM_ERROR":
          issue = "Blender 파일이나 개발사 서명을 확인할 수 없어 설치를 중단했습니다."
        default:
          if line.hasPrefix("/"), line.hasSuffix("/Blender.app") {
            bundle = URL(fileURLWithPath: line)
          }
        }
      }
      guard let bundle else { throw Problem(detail: "Blender 위치를 확인하지 못했습니다.") }
      let python = bundle.appendingPathComponent("Contents/Resources/5.2/python/bin/python3.13")
      let blender = bundle.appendingPathComponent("Contents/MacOS/Blender")
      let flags = ["-EsB", "-X", "utf8", "-u"]
      if ai {
        phase = .ai
        update("로컬 AI 확인 중", "기존 모델은 파일 무결성을 확인한 뒤 다시 사용합니다.")
        try execute(python, flags + ["setup_ai.py", "--accept", "--reuse"]) { line in
          if line.contains("Installing Python") {
            update("AI 실행 환경 설치 중", "전용 Python과 로컬 렌더링에 필요한 패키지를 준비합니다.")
          } else if line.range(of: #"^\[\d+/\d+\]"#, options: .regularExpression) != nil {
            DispatchQueue.main.async {
              self.status("로컬 AI 모델 준비 중", line + "\n중단된 다운로드는 다음 실행에서 이어받습니다.")
              self.trackModel(line)
            }
          } else if line.hasPrefix("Checking offline") {
            update("로컬 AI 테스트 중", "작은 테스트 이미지로 이 Mac에서 추론이 가능한지 확인합니다.")
          } else if line == "FORM_AI_READY" && testing {
            print("PASS verified model reuse")
          } else if line.contains("Insufficient space") {
            issue = "디스크에 25 GB 이상 여유 공간을 확보하세요."
          } else if line.contains("Insufficient memory") {
            issue = "이 로컬 AI 설정에는 메모리 16 GB 이상이 필요합니다."
          } else if line.contains("unmanaged folder") {
            issue = "기존 AI 폴더를 덮어쓰지 않았습니다. 설치 상태를 확인하세요."
          } else if line.contains("mismatch") || line.contains("unexpected contents") {
            issue = "모델 무결성 검사를 통과하지 못했습니다."
          }
        }
      }
      phase = .studio
      update("스튜디오 여는 중", "이 Mac에서만 접속할 수 있는 화면을 준비합니다.")
      var started = false
      try execute(python, flags + ["start.py", "--headless"], blender: blender) { line in
        guard !started,
          line.range(
            of: #"^http://127\.0\.0\.1:\d{1,5}/[0-9a-f]{48}$"#, options: .regularExpression) != nil,
          let url = URL(string: line + (ai ? "#studio-ai" : ""))
        else { return }
        started = true
        DispatchQueue.main.async { self.ready(url) }
      }
      if testing && started {
        print("PASS local viewer and shutdown")
        exit(0)
      }
      throw Problem(detail: "실행 창이 종료됐습니다. 다시 시도하세요.")
    } catch {
      let failed = phase
      let cause: Error = issue.map { Problem(detail: $0) } ?? error
      DispatchQueue.main.async { self.fail(failed, cause) }
    }
  }

  private func ready(_ url: URL) {
    guard !closing else { return }
    address = url
    if testing {
      try? input?.fileHandleForWriting.write(contentsOf: Data("q\n".utf8))
      return
    }
    heading.textColor = green
    status(
      basic ? "기본 렌더 준비 완료" : "로컬 AI 준비 완료",
      "브라우저에서 ‘내 모델 선택’을 눌러 SKP를 여세요.\n렌더링 중에는 이 창을 열어 두세요.", active: false)
    primary.title = "브라우저 열기"
    primary.isHidden = false
    secondary.title = "FORM 종료"
    showBrowser()
  }

  private func showBrowser() {
    if let address, !NSWorkspace.shared.open(address) {
      detail.stringValue = "기본 브라우저를 열지 못했습니다. 브라우저 설정을 확인하고 다시 시도하세요."
    }
  }

  private func fail(_ stage: Phase, _ error: Error, canRetry: Bool = true) {
    if closing { return }
    let message = (error as? Problem)?.detail ?? error.localizedDescription
    if testing {
      print(stage.rawValue, message)
      exit(1)
    }
    address = nil
    status(stage.rawValue + " 중단", message, active: false)
    retrying = stage == .ai
    secondary.title = retrying ? "AI 없이 열기" : "종료"
    primary.title = "다시 시도"
    primary.isHidden = !canRetry
  }
  @objc private func primaryAction() {
    if address != nil { showBrowser() } else { start(ai: true) }
  }
  @objc private func secondaryAction() {
    if retrying { start(ai: false) } else { NSApp.terminate(nil) }
  }
  func windowShouldClose(_ sender: NSWindow) -> Bool {
    NSApp.terminate(nil)
    return false
  }
  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    if closing { return .terminateLater }
    guard let proc = process, proc.isRunning else { return .terminateNow }
    let ask = NSAlert()
    ask.messageText = address == nil ? "설치를 중지할까요?" : "FORM을 종료할까요?"
    ask.informativeText = address == nil ? "다시 실행하면 설치를 이어갑니다." : "진행 중인 렌더링이 중지됩니다."
    ask.addButton(withTitle: "계속 사용")
    ask.addButton(withTitle: "종료")
    guard ask.runModal() == .alertSecondButtonReturn else { return .terminateCancel }
    closing = true
    if address != nil { try? input?.fileHandleForWriting.write(contentsOf: Data("q\n".utf8)) }
    DispatchQueue.global().async {
      for _ in 0..<25 where proc.isRunning { usleep(100000) }
      if proc.isRunning {
        let pid = proc.processIdentifier
        if getpgid(pid) == pid { kill(-pid, SIGTERM) } else { proc.terminate() }
      }
      DispatchQueue.main.async { NSApp.reply(toApplicationShouldTerminate: true) }
    }
    return .terminateLater
  }
}

let app = NSApplication.shared
private let launcher = Launcher()
app.setActivationPolicy(testing ? .accessory : .regular)
app.delegate = launcher
app.run()
