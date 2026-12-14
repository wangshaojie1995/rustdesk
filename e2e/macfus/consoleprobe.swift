// Reads every macOS "who is on the console" source side by side, for rustdesk/rustdesk#17489.
// usage: consoleprobe sample <seconds> <interval> | once | fus | writetest
import Foundation
import IOKit
import SystemConfiguration

setvbuf(stdout, nil, _IOLBF, 0)

func ts() -> String {
    let f = DateFormatter()
    f.dateFormat = "HH:mm:ss.SSS"
    return f.string(from: Date())
}

func consoleOwner() -> String {
    let attrs = try? FileManager.default.attributesOfItem(atPath: "/dev/console")
    return (attrs?[.ownerAccountID] as? NSNumber).map { "\($0)" } ?? "err"
}

func scConsole() -> String {
    var uid: uid_t = 99999
    var gid: gid_t = 99999
    let name = SCDynamicStoreCopyConsoleUser(nil, &uid, &gid) as String?
    return "sc_name=\(name.map { $0.isEmpty ? "<empty>" : $0 } ?? "NULL") sc_uid=\(uid)"
}

func flag(_ v: Any?) -> String {
    guard let b = v as? Bool else { return "-" }
    return b ? "Y" : "N"
}

func ioConsole() -> String {
    let root = IORegistryGetRootEntry(kIOMainPortDefault)
    defer { IOObjectRelease(root) }
    var parts: [String] = []
    let users = IORegistryEntryCreateCFProperty(root, "IOConsoleUsers" as CFString, kCFAllocatorDefault, 0)?
        .takeRetainedValue() as? [[String: Any]]
    for s in users ?? [] {
        let uid = (s["kCGSSessionUserIDKey"] as? NSNumber).map { "\($0)" } ?? "?"
        let name = s["kCGSSessionUserNameKey"] as? String ?? "?"
        parts.append(
            "\(uid)/\(name):on=\(flag(s["kCGSSessionOnConsoleKey"])):done=\(flag(s["kCGSessionLoginDoneKey"])):lk=\(flag(s["CGSSessionScreenIsLocked"]))"
        )
    }
    if users == nil { parts.append("absent") }
    let locked = IORegistryEntryCreateCFProperty(root, "IOConsoleLocked" as CFString, kCFAllocatorDefault, 0)?
        .takeRetainedValue()
    return "io_users=[\(parts.joined(separator: ","))] io_locked=\(locked.map { "\($0)" } ?? "absent")"
}

func line() -> String {
    "owner=\(consoleOwner()) \(scConsole()) \(ioConsole())"
}

let args = CommandLine.arguments
switch args.count > 1 ? args[1] : "once" {
case "sample":
    let secs = Double(args[2]) ?? 30
    let interval = Double(args[3]) ?? 1
    let end = Date().addingTimeInterval(secs)
    var last = ""
    while Date() < end {
        let now = line()
        if now != last {
            print("\(ts()) \(now)")
            last = now
        }
        Thread.sleep(forTimeInterval: interval)
    }
    print("\(ts()) (sampling done, last state unchanged)")
case "fus":
    let path = "/System/Library/PrivateFrameworks/login.framework/Versions/A/login"
    guard let h = dlopen(path, RTLD_NOW) else {
        print("dlopen failed: \(String(cString: dlerror()))")
        exit(1)
    }
    guard let sym = dlsym(h, "SACSwitchToLoginWindow") else {
        print("dlsym failed")
        exit(1)
    }
    typealias Fn = @convention(c) () -> Int32
    let rc = unsafeBitCast(sym, to: Fn.self)()
    print("\(ts()) SACSwitchToLoginWindow returned \(rc)")
case "writetest":
    print("\(ts()) euid=\(geteuid()) before: \(line())")
    let store = SCDynamicStoreCreate(nil, "consoleprobe" as CFString, nil, nil)
    let fake: [String: Any] = ["Name": "mallory", "UID": 502, "GID": 20]
    let ok = store.map { SCDynamicStoreSetValue($0, "State:/Users/ConsoleUser" as CFString, fake as CFDictionary) } ?? false
    let err = SCError()
    print("\(ts()) SCDynamicStoreSetValue(State:/Users/ConsoleUser) ok=\(ok) err=\(err) \(String(cString: SCErrorString(err)))")
    let root = IORegistryGetRootEntry(kIOMainPortDefault)
    let fakeUsers: [[String: Any]] = [["kCGSSessionUserIDKey": 502, "kCGSSessionOnConsoleKey": true]]
    let kr = IORegistryEntrySetCFProperty(root, "IOConsoleUsers" as CFString, fakeUsers as CFArray)
    print("\(ts()) IORegistryEntrySetCFProperty(IOConsoleUsers) kr=0x\(String(kr, radix: 16))")
    IOObjectRelease(root)
    print("\(ts()) after: \(line())")
default:
    print("\(ts()) \(line())")
}
