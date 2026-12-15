// hands-ek: hands' way into Reminders, through EventKit. AppleScript was the way before, and it is slow on this Mac
// (tens of seconds a call, minutes when two overlap) and blind to repeat rules; EventKit answers in well under a second.
//
//   hands-ek auth                          ask for access to Reminders (macOS shows its prompt once); prints the status
//   hands-ek open <list>                   every open reminder as JSON lines: {"id","uuid","title","due","repeat"}
//
// The rest mirror the AppleScript scripts in hands/applescript byte for byte, so hands parses both the same way
// (records split by character 30, fields by character 31, dates as "Y M D h m s" without padding):
//   hands-ek raw-open <list>                       = fetch_reminders.applescript
//   hands-ek raw-completed <list> <days>           = fetch_completed.applescript
//   hands-ek op <list> <op> <id> [arg]             = reminder_op.applescript (get / complete / reopen / rename / defer /
//                                                    delete / append)
//   hands-ek add <list> <name> <y> <m> <d> <h> <mi> = reminder_add.applescript
// Ids are AppleScript's: "x-apple-reminder://" + calendarItemExternalIdentifier.
// Exit 3: no access to Reminders, 4: no such list. hands then falls back to AppleScript; nothing was changed.
import EventKit
import Foundation

let store = EKEventStore()

func authorized() -> Bool {
    return EKEventStore.authorizationStatus(for: .reminder) == .fullAccess  // macOS 14+
}

func requestAccess() -> Bool {
    if authorized() { return true }
    let sem = DispatchSemaphore(value: 0)
    var ok = false
    store.requestFullAccessToReminders { granted, _ in ok = granted; sem.signal() }
    _ = sem.wait(timeout: .now() + 120)
    return ok
}

let weekdays = ["", "周日", "周一", "周二", "周三", "周四", "周五", "周六"]

func describe(_ r: EKRecurrenceRule) -> String {
    let n = r.interval
    var s: String
    switch r.frequency {
    case .daily: s = n == 1 ? "每天" : "每 \(n) 天"
    case .weekly: s = n == 1 ? "每周" : "每 \(n) 周"
    case .monthly: s = n == 1 ? "每月" : "每 \(n) 个月"
    case .yearly: s = n == 1 ? "每年" : "每 \(n) 年"
    @unknown default: s = "重复"
    }
    if let days = r.daysOfTheWeek, !days.isEmpty {
        let names = days.map { weekdays[$0.dayOfTheWeek.rawValue] }
        if r.frequency == .weekly && n == 1 && names.count == 5 && !names.contains("周六") && !names.contains("周日") {
            s = "工作日"
        } else if r.frequency == .weekly && n == 1 {
            s = "每" + names.joined(separator: "、")  // 每周五、周六
        } else {
            s += "的" + names.joined(separator: "、")
        }
    }
    if let md = r.daysOfTheMonth, !md.isEmpty { s += md.map { "\($0) 号" }.joined(separator: "、") }
    if let end = r.recurrenceEnd {
        if let d = end.endDate {
            let f = DateFormatter(); f.dateFormat = "M月d日"
            s += "，到 \(f.string(from: d))"
        } else if end.occurrenceCount > 0 { s += "，共 \(end.occurrenceCount) 次" }
    }
    return s
}

func fmt(_ c: DateComponents?) -> String {
    guard let c = c, let d = Calendar.current.date(from: c) else { return "" }
    let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"; f.locale = Locale(identifier: "en_US_POSIX")
    return f.string(from: d)
}

func out(_ obj: [String: Any]) {
    let data = try! JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys])
    print(String(data: data, encoding: .utf8)!)
}

let RS = "\u{1e}", US = "\u{1f}"
let args = CommandLine.arguments

func fail(_ msg: String, _ code: Int32) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(code)
}

func raw(_ d: Date?) -> String {
    guard let d = d else { return "" }
    let c = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: d)
    return "\(c.year!) \(c.month!) \(c.day!) \(c.hour!) \(c.minute!) \(c.second!)"
}

func dueDate(_ r: EKReminder) -> Date? {
    guard var c = r.dueDateComponents else { return nil }
    if c.hour == nil { c.hour = 0 }
    return Calendar.current.date(from: c)
}

func rid(_ r: EKReminder) -> String {
    return "x-apple-reminder://" + (r.calendarItemExternalIdentifier ?? r.calendarItemIdentifier)
}

func lists(_ name: String) -> [EKCalendar] {
    let cals = store.calendars(for: .reminder).filter { $0.title == name }
    if cals.isEmpty { fail("no list named \(name)", 4) }
    return cals
}

func fetch(_ pred: NSPredicate) -> [EKReminder] {
    let sem = DispatchSemaphore(value: 0)
    var found: [EKReminder] = []
    store.fetchReminders(matching: pred) { rs in found = rs ?? []; sem.signal() }
    _ = sem.wait(timeout: .now() + 60)
    return found
}

func find(_ id: String) -> EKReminder? {
    let key = id.hasPrefix("x-apple-reminder://") ? String(id.dropFirst("x-apple-reminder://".count)) : id
    if let r = store.calendarItems(withExternalIdentifier: key).compactMap({ $0 as? EKReminder }).first { return r }
    return store.calendarItem(withIdentifier: key) as? EKReminder
}

func save(_ r: EKReminder) {
    do { try store.save(r, commit: true) } catch { fail("save failed: \(error.localizedDescription)", 1) }
}

func dayAt(_ base: Date, hour: Int, minute: Int) -> DateComponents {
    var c = Calendar.current.dateComponents([.year, .month, .day], from: base)
    c.hour = hour; c.minute = minute; c.second = 0
    return c
}

guard args.count >= 2 else { fail("usage: see the head of hands-ek.swift", 2) }
let cmd = args[1]
if cmd == "auth" {
    print(requestAccess() ? "granted" : "denied")
    exit(authorized() ? 0 : 1)
}
guard requestAccess() else { fail("no access to Reminders", 3) }

switch cmd {
case "open" where args.count >= 3:
    for r in fetch(store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: lists(args[2]))) {
        out(["id": r.calendarItemExternalIdentifier ?? "", "uuid": r.calendarItemIdentifier, "title": r.title ?? "",
             "due": fmt(r.dueDateComponents), "repeat": (r.recurrenceRules ?? []).map(describe).joined(separator: "；")])
    }
case "raw-open" where args.count >= 3:
    var s = ""
    for r in fetch(store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: lists(args[2]))) {
        s += rid(r) + US + (r.title ?? "") + US + raw(dueDate(r)) + US + (r.notes ?? "") + RS
    }
    print(s)
case "raw-completed" where args.count >= 4:
    let days = Double(Int(args[3]) ?? 7)
    var s = ""
    let rs = fetch(store.predicateForCompletedReminders(withCompletionDateStarting: Date().addingTimeInterval(-days * 86400),
                                                        ending: Date().addingTimeInterval(60), calendars: lists(args[2])))
    for r in rs {
        s += rid(r) + US + (r.title ?? "") + US + raw(dueDate(r)) + US + raw(r.completionDate) + US + (r.notes ?? "") + RS
    }
    print(s)
case "add" where args.count >= 9:
    let cal = lists(args[2])[0]
    guard let y = Int(args[4]), let m = Int(args[5]), let d = Int(args[6]), let h = Int(args[7]), let mi = Int(args[8]) else { fail("bad date", 2) }
    let r = EKReminder(eventStore: store)
    r.calendar = cal
    r.title = args[3]
    var c = DateComponents(); c.year = y; c.month = m; c.day = d; c.hour = h; c.minute = mi; c.second = 0
    r.dueDateComponents = c
    if let at = Calendar.current.date(from: c) { r.addAlarm(EKAlarm(absoluteDate: at)) }
    save(r)
    print(rid(r) + US + raw(dueDate(r)))
case "op" where args.count >= 5:
    _ = lists(args[2])
    let op = args[3]
    guard let r = find(args[4]) else { print("MISSING"); exit(0) }
    switch op {
    case "get":
        print((r.isCompleted ? "true" : "false") + US + (r.title ?? "") + US + raw(dueDate(r)))
    case "complete":
        let d0 = dueDate(r), key = args[4]
        r.isCompleted = true
        save(r)
        store.reset()  // read back what Reminders made of it: a repeating one stays open and moves to its next date
        guard let back = find(key) else { print("true"); exit(0) }
        if back.isCompleted { print("true"); exit(0) }
        if let d = dueDate(back), let d0 = d0, d > d0 { print("next" + US + raw(d)); exit(0) }
        print("false")
    case "reopen":
        r.isCompleted = false
        save(r)
        print(r.isCompleted ? "true" : "false")
    case "rename" where args.count >= 6:
        r.title = args[5]
        save(r)
        print(r.title ?? "")
    case "defer" where args.count >= 6:
        let n = Int(args[5]) ?? 1
        let old = r.dueDateComponents
        let base = Calendar.current.date(byAdding: .day, value: n, to: Date())!
        let c = dayAt(base, hour: old?.hour ?? 10, minute: old?.hour == nil ? 30 : (old?.minute ?? 0))
        r.dueDateComponents = c
        if let at = Calendar.current.date(from: c), let alarms = r.alarms, alarms.contains(where: { $0.absoluteDate != nil }) {
            for a in alarms where a.absoluteDate != nil { r.removeAlarm(a) }
            r.addAlarm(EKAlarm(absoluteDate: at))
        }
        save(r)
        print(raw(dueDate(r)))
    case "delete":
        do { try store.remove(r, commit: true) } catch { fail("delete failed: \(error.localizedDescription)", 1) }
        print("ok")
    case "append" where args.count >= 6:
        let line = args[5], b = r.notes ?? ""
        if b.isEmpty { r.notes = line } else if !b.contains(line) { r.notes = b + "\n" + line }
        save(r)
        print("ok")
    default:
        print("BADOP")
    }
default:
    fail("usage: see the head of hands-ek.swift", 2)
}
exit(0)
