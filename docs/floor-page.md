# Floor page (Zebra RFID handhelds)

For encoders, at `http://<host-ip>:5050/floor`, opened from its own QR sign
(Settings, Tablets and handhelds, Print QR sign). Names come from the **Encoders** box in Settings; an encoder picks
their name once and it is recorded on every roll action.

- Pull the trigger on any tag and its roll appears (job, roll, state, label number with FIRST or LAST) with one big
  button for the next step (**Start**, **Complete**, **Resume** or **Reopen**), plus Pause and Change printer.
  A new scan replaces the card. An unusable scan (unknown tag, two tags together) clears the card and shows red,
  so no button can act on the wrong roll.
- A job on hold shows why and who it is waiting on. Starting, resuming or reopening one of its rolls shows the reason
  again with **Go back** and **Start anyway**. The job stays on hold.
- A new job can't start until its Ready to run checklist is closed. The job page and roll card show what is still open.
  Tap it to close the lines a person checks; proof, layout and template are fixed on a PC.
- **Browse jobs** is for when there is no tag. Scanning the traveler's barcode (job ticket) opens that job's rolls;
  this needs Barcode Input on in the DataWedge profile (Keystroke Output and Enter, as for tags).
- A complete 24-character EPC submits by itself after 150 ms (Enter optional). One tag per pull; the same tag is ignored
  for 1.5 s (held trigger), a different tag is accepted at once. The gear icon opens a **Scan test** showing what the
  Zebra sent.
- DataWedge profile: RFID Input on, memory bank **EPC** only, hex-to-ASCII off, RSSI off, trigger mode Immediate, short
  tag read duration; Keystroke Output on with a 50 ms inter-character delay (Append ENTER optional). If scans are refused
  or stack, tune `AUTO_MS`, `BURST_MS` and `COOLDOWN_MS` at the top of `templates/floor.html`.
