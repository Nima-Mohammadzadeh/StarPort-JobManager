# Rewind app for Zebra Android devices: design

Date: 2026-12-22 · Status: approved 2026-12-22

Builds on and replaces `2026-11-14-rewind-reprints-design.md` for marking and reprints. That design was never built.

## Intent and why

Rewind operators spin finished rolls through a rewinder and check them by eye and by scanning. Today `/rewind` tells them
what a tag is but saves nothing, so bad EPCs are written down by hand and someone retypes them to find them in BarTender.

They need a front end on an Android device where they pull the trigger, see whether the label belongs on this roll, mark bad
labels, send them for reprint and finish the roll. Job Manager must show the results to the encoding team.

The purpose (replace handwritten lists, catch wrong labels before a roll ships) is our reading. The user has not corrected it.

## Decided by the user

- An Android APK for DataWedge barcode and RFID scanning, tied to Job Manager.
- Trigger pulls on individual labels, not continuous reading while the roll spins.
- The APK wraps Job Manager's own screens (approach A below).
- The device is an Android with a pistol grip and a barcode scanner; the exact model is not known yet.
- A completed job waits up to 7 days for its rolls to be rewound before it archives itself.
- From the November design: single labels and from-to ranges, an optional reason, a file built in the background holding only
  the marked labels, no alerts, standard UPC jobs only, and two rewinders may work on one job at once.

## Goals

- Installing the app and scanning the rewind QR sign is all the setup a device needs.
- Every scan gives a clear answer by colour, text and sound.
- A mark survives a reload, a dead battery and a Wi-Fi drop.
- Encoders can see which jobs have reprints waiting and which rolls are rewound.
- Tablets using the fob get the same features in the browser.

## Non-goals (first version)

- Continuous reading, or claiming a label is bad because it was not read.
- Sequence checking (repeated or restarted data). It was in the November design and is the suggested next project.
- Reprints for GO2, CDO, Venture and Excelta jobs, or any roll without serial numbers.
- Opening without a connection to Job Manager.
- Replacing `/floor`, sign-in, printing, Google Play or automatic app updates.

## Anti-goals (failure even if it technically works)

- A reprint file containing a row that was not marked.
- Taking new serials, or changing a job's original data files.
- Green for a tag the server has not checked.
- A mark lost, or saved twice because it was retried.
- Scanning in a browser on `/rewind` getting worse than it is today.

## Approaches considered

- **A. Android app around Job Manager's screens (picked).** One set of screens, updated with Job Manager. Needs a connection to open.
- **B. Fully native.** Opens offline and suits continuous reading, but every screen exists twice and changes need a reinstall.
- **C. Better web page only.** Quickest, but DataWedge is set up by hand on each device and scans rely on a focused text box.

## Rewind screens (`/rewind`, app and browser)

The job list, job, roll and lookup screens stay. New parts:

**Name.** A `rewinders` setting, cleaned like `encoders`, edited in Settings, Tablets and handhelds. The operator picks a name
before starting; the device remembers it and the header shows it. Looking up tags needs no name. With no names set up, the
page says to add them in Settings.

**Rewinding a roll.** The roll screen gets **Rewind this roll**. That fixes the roll on this device until Finish or Leave, and
survives a reload. Without it, scans behave as they do today.

```
+--------------------------------+
| <  Roll 3 of 12        Dana    |
|    Acme · 40133        Live    |
+--------------------------------+
|  RIGHT ROLL             green  |
|  Label 204 of 2,500            |
|  ...0A3F7                      |
|  [ Mark bad ]  [ Range from ]  |
+--------------------------------+
|  Bad labels: 3 on this roll    |
|  204         No read        x  |
|  310 to 318  Bad print      x  |
+--------------------------------+
|  [ Finish roll ]               |
+--------------------------------+
```

| Scan while rewinding | Shown |
|---|---|
| Label on this roll | Green, label number, FIRST or LAST when it is |
| Same job, other roll | Red: "Label 40 is from roll 4", with a button to leave and open it |
| Other job, wrong product, not issued, invalid, TID | Red with the server's message |
| GO2 tag from this job | Amber: "Right job. A GO2 tag doesn't say which roll" |
| Two or more different tags in one pull | Red: move closer and pull again; none used |
| No connection | Grey: "Not checked" |

- A scan never marks a label. **Mark bad** does, so spot checks cannot create reprints.
- **Range from** takes the shown label as one end. The next scan on this roll is the other end, in either order, inclusive. The
  operator confirms "Mark labels 310 to 318 (9 labels)". A wrong scan leaves the range open; Cancel ends it.
- Reasons are optional chips: No read, Bad print, Damaged, Other with short text.
- A label already in this rewinder's draft is refused. One in someone else's draft or a sent, unprinted request is accepted
  with a warning naming it.
- Marking needs a standard UPC job and a roll whose serial span equals its quantity; otherwise label numbers would be wrong (a
  customer's file can have gaps). On other rolls marking is hidden and only Finish is offered.
- Main buttons are at least 44px high and on screen at 360x640 and 320x533.

**Send.** Marks collect in one draft per rewinder per job, which can cover several rolls. **Finish roll** offers **Finish and send**
or **Finish, send later** when the draft has marks. The job screen also has **Send reprint request (N labels)**.

**Finish roll** records who and when. If encoding has not marked the roll done, the app says so and asks once more; it never
changes the encoding status. Finish can be undone from the rewind screen or the desktop.

**Lost connection.** Marks made on labels already checked go into an outbox on the device and send by themselves on reconnect.
Scans made offline are not checked, and their raw EPC can be marked bad. The server checks it on reconnect; a refused mark
stays on the device in red until dismissed. In the app the outbox is kept by the app, not the web page, so changing the address
cannot strand it. Each Job Manager database has an ID, and marks go only to the one they were made on: a new address for the same
host works, and trial marks can never reach the real one. A range needs a connection. Send and Finish wait until the outbox is empty.

## Job Manager

**Database.** One migration step at the next free number (11 today). It leaves the old app's `rewind_scans` table alone.

- `job_rolls`: `rewound_at`, `rewound_by`.
- `reprint_requests`: job, number within the job (given at Send), status, created by/at, sent by/at, file paths, error, printed by/at.
  Status: `draft`, `building`, `ready`, `printed`, `failed` or `cancelled`. At most one draft per job and rewinder.
- `reprint_items`: request, roll, serial from/to, reason, marked by/at, and a unique ID made on the device. Repeating a
  mark with the same ID returns the first result, so retries cannot duplicate it.

**Rules.** The server repeats every check; the page is never trusted. Marks use the existing tag lookup, and the serial must lie on
the stated roll. Archived and cancelled jobs refuse changes and say to restore the job first. Auto-archive waits until every
roll is rewound, or 7 days after completion if that comes first (never sooner than the existing setting; off stays off). It also
skips a job with any draft or unprinted request. The Completed tab lists every job still waiting for rewind, beyond today's limit of 40. Rolls cannot be replaced from a data file once they have marks or are rewound. Reopening or
resetting a roll in encoding clears its rewound mark and logs it. Reopening keeps its reprint marks. Resetting means the whole
roll is made again, so it first says how many labels are waiting for reprint; going ahead removes that roll's marks from drafts and
unprinted requests and rebuilds their files, so nothing is printed twice. A request left with no marks is closed as cancelled. Sends, finishes, undos, file results and prints go in the
activity log; single marks do not. The change marker other PCs poll covers all of these.

**Reprint file.** Send returns at once and a background worker builds the file.

- It reads the job's files in `Data`, including `_ADD<n>`, and finds each marked label by its full EPC.
- It copies the header and those rows, values unchanged, in label order, to `<job folder>\Reprints\Reprint <n> - roll 4` for one roll or `Reprint <n> - rolls 4, 5` for several,
  in the source's file type. Sources with different columns give one file each.
- It writes to a temporary name, reads the result back, checks the EPCs are exactly the marked ones, then renames it.
- A missing label, conflicting rows for one EPC, an unreachable folder or a locked file gives `failed`, a plain reason and Retry.
- Requests left at `building` by a restart are picked up again. Building never blocks other users.

**Desktop.** Jobs list and Roll tracking show "N reprints waiting" (building, ready or failed). The job gets a **Reprints**
section with number, rolls, labels, reasons, who and when, **Copy path**, **Open folder**, **Mark printed** (asks who) and
**Retry**. Drafts show as "Dana collecting: 4 labels". Each roll shows "Rewound" with name, time and bad-label count. There are
no pop-ups or sounds.

## Android app

- Kotlin, one activity, in `android/` in this repo. Runs on Android 8 and later. Named "Rewind".
- **First start:** asks for the Job Manager address. Pull the trigger on the rewind QR sign, or type it. It is tested before
  saving and can be changed later.
- **Screen:** `/rewind` full screen, kept awake, with Back moving through the page. It loads only the saved address; any other
  link is refused. Plain HTTP is allowed because Job Manager uses it on the shop network.
- **No connection at start:** a native "Can't reach Job Manager" screen with the address, Retry and Change address. It says
  saved marks are safe.
- **DataWedge:** on start the app creates or updates its own profile, tied only to this app: barcode and RFID input on, EPC memory
  bank, trigger mode Immediate, keystroke output off, intent output on. Other apps' profiles are not touched. If DataWedge is
  missing or refuses a setting, the app names the problem.
- **Scans** go straight to the page, so no text box needs focus. The page has one entry point for scans, used by the app, the
  fob and typing. Only the saved address can use the connection between page and app.
- **One label per pull:** the floor page's rule applies: different tags within a short burst are refused, and a held trigger
  does not repeat. This is new for `/rewind`: it applies to every app scan, and to browser scans only while rewinding a roll. RFID power is adjustable in the app, since neighbouring labels are close on a roll.
- **Scan test** shows the raw text, length and result as `/floor` does, plus the source (barcode or RFID) and tag count.
- Installed by copying the APK to the device. Updates install over it and keep the address and saved marks. The signing key stays
  outside the repo and must be backed up: without it, updates need an uninstall.

## Security

Like the rest of Job Manager, nobody signs in: anyone on the shop network can use these screens, and names are a record, not
proof. The app adds no internet access or outside services.

## To confirm on a real device

Zebra's documentation does not settle these, and they cannot be tested on this PC:

1. The exact device and reader. Zebra lists RFID through DataWedge for MC3300R, RFD40, RFD90, TC53E, EM45 and ET6X only.
   The description fits the MC3300R, but also similar models with no RFID. The November floor page notes say a shop Zebra already
   sends EPCs through DataWedge, which is a good sign if it is the same model.
2. Barcode and RFID both working from one trigger in one profile. If not, the app gets a Barcode/RFID switch.
3. How several tags from one pull arrive. The app must handle both one message and many.
4. The hex-to-ASCII option, which has no documented automatic setting. If tags arrive as text, the app says which option to turn off.
5. Another RFID app, such as TagMatiks, holding the reader.
6. A power level that reads one label on a wound roll.

## Order of work

1. **Job Manager:** database, marks, reprint file, finish, rewind screens, desktop. Useful by itself on the fob tablets.
2. **Scanner check:** a small APK holding only the DataWedge setup and Scan test, run on the real device. It settles most of the
   list above. If RFID does not work through DataWedge, stop and agree a new approach before going on.
3. **Android app:** address, scans to the page, outbox, on top of the scanner check.
4. **Device trial** against the sandbox, using the list above, before any real job. The sandbox answers only its own PC today, so it
   gets an opt-in setting to accept devices on the shop network.

The Job Manager part and the Android part are separate pull requests, each with a changelog line and Help update.

## Testing

- **pytest:** migration and backup/restore; marks, ranges, refusals and repeated IDs; two rewinders on one job; file contents for
  Excel, CSV, several files and `_ADD`; every failure and Retry; restart while building; source files unchanged; no serials taken;
  finish, undo and reopen; archive rules.
- **Node:** scan entry, burst rule, range steps and outbox, including a reply lost after the server saved the mark.
- **Sandbox:** the full flow at 360x640, 320x533 and tablet size, and `/floor` and fob scanning unchanged.
- **Android:** unit tests for reading DataWedge messages and address rules, and an emulator run with simulated DataWedge messages.
- An emulator pass is not a scanner pass. Only the device trial proves the trigger.

## My calls (please check)

- Marking takes a tap after the scan. The November design marked on every scan in a separate mode.
- Sequence checking waits until after this.
- Rewinder names are a separate list from encoder names.
- "Rewound" is separate from the encoding status and does not hold up completing a job.
- The app opens only the rewind page; encoders keep using `/floor` in the browser.

## Left to the builder

Layout details, wording, endpoint names, the worker mechanism, Android library versions and burst timings.
