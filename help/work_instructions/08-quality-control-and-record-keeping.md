# 8. Quality control and record keeping

Quality is checked at five points on every job, and every check is written down. Release decisions rest on scan and read evidence, never on a "job complete" screen.

| When | What is checked | Labels checked | Pass criteria |
|---|---|---|---|
| Setup | Printer settings match the job; correct media and ribbon; test print and encode | Test labels | Matches the ticket |
| First article | Print, barcode, RFID and serials (WI-ENC-705) | Small sample | Every check passes and is recorded |
| Every roll | Cross-check on the Job Manager rewind page (WI-ENC-706, WI-ENC-707) | Tags scanned with the fob, including the FIRST and LAST tags | Each tag shows on the right roll and label; any mismatch goes to the Encoding Lead |
| End of job | Full verification and total count | Last 10 labels | All pass; total matches the order; all checks logged |
| Replacements | Visual, RFID read, comparison with originals | Every replacement | Matches the originals and the authorized serials |

#### Records to keep

| Record | What it holds | Filed with |
|---|---|---|
| First-article record | Job, operator, printer, material, inlay and ribbon lots, template revision, data file, serial range, calibration result, barcode result, expected vs actual EPC, approver | Job ticket |
| Proofs | Every version, customer comments, approval dates and conditions | Job ticket |
| QA log | Verification checks and their results, including any failed check | Job |
| Closeout report | Customer PO, ticket number, start and stop numbers, replacements, notes | Sent to Stacie; copy with the job ticket |
| Quality issue log | Problem, root cause, corrective action and follow-up | Encoding Leads |
| Shift handoff | Open jobs, last accepted serial, counts, quarantined rolls, next action | Next shift |
| Technical change record | Before and after settings, the one variable changed, test results, approver, rollback | Encoding Leads |

Related forms: the RFID Encoding Checklist, Job Ticket Template, Calibration Guide, Quality Inspection Form and the Encoding Schedule team spreadsheet.

#### Standards compliance checks

- Use GS1-compliant structures (SGTIN, SSCC) and confirm the company prefix, item reference and serial allocation.
- Validate barcodes with the [GS1 check digit calculator](https://www.gs1.org/services/check-digit-calculator) and EPCs with an approved decoder.
- Test with certified RFID readers against ISO/IEC 18000-63 and record the results.

#### Keeping tags clean in our own process

- Use the lowest RFID power that reads reliably.
- Shield or separate tags where many sit close together.
- Place tags to reduce interference with each other.
- Keep tag databases audited so retired or failed serials are never reused by mistake.

### 8.1 WI-ENC-801: Contain a quality problem in finished labels

| Purpose | Stop suspect labels from shipping, find the cause and decide what happens to them. |
|---|---|
| Who | The Encoding Lead leads; operators help find and segregate labels; the Quality team joins as needed. |
| When | A defect is found in finished labels or rolls. |
| Tools and materials | A separate RFID reader and barcode scanner; the QA log and job records; Card D (serial reconciliation). |
| Safety and cautions | Contain first, then investigate. Nothing affected ships until the release is approved. |

The Encoding Lead leads this; contain first, then investigate.

1. Define the impact: job, rolls, time window, first and last serial or EPC, media and inlay lot, and printer, driver and template revisions.
2. Pull aside everything that could be affected and stop it from shipping.
3. Find the last verified-good and first verified-bad label by scanning and reading.
4. Investigate the data, BarTender and queue, printer, consumables and QA records.
5. Decide what happens to the labels: 100% inspection, rework, scrap or replacement.
6. Assign replacement serials with no collisions, and record each one.
7. Validate the fix and document the root cause. Approve release, and add a preventive action if it could happen again.

**Check and record.** The problem, root cause, corrective action and follow-up are in the quality issue log, and every replacement serial is recorded.

### 8.2 Measures for the Encoding Leads

| Measure | How it is calculated | What it tells you |
|---|---|---|
| RFID first-pass yield | Tags accepted on the first pass ÷ tags attempted | Trends by inlay lot, printer and profile |
| Media scrap rate | Calibration + failed + rejected labels ÷ labels issued | Where setup waste is too high |
| Printer downtime | Minutes stopped for printer or host faults | Which repeat failures to fix first |
| Repeat incident rate | Incidents with the same confirmed cause per period | Whether corrective actions are holding |

### 8.3 WI-ENC-803: Verify a roll on the GlueLogix machine

| Purpose | Read every tag on a roll and act on failed, duplicate or untested tags before the roll is released. |
|---|---|
| Who | Operators trained on the GlueLogix machine. |
| When | A UHF or HF roll needs verification. |
| Tools and materials | The GlueLogix machine with LineLogixPC and its reader; the test job (for the UHF read test, RSSI_UHF_READ in the "Larry V3" job file); the roll. |
| Safety and cautions | The 2025 results below show what normal looked like; they are not a pass standard. |

The GlueLogix machine is a verification station: it reads every tag on a roll and can run different tests on UHF and HF tag rolls. The logs below come from its UHF read test, run in LineLogixPC (version 4.252) with a ThingMagic M5e reader. That job is RSSI_UHF_READ, saved as the "Larry V3" job file. Each run writes a log, as CSV or TXT, with one line per label and a summary at the end.

1. Load the roll on the GlueLogix machine.
2. In LineLogixPC, open the job for the test you need.
3. Run the roll. The machine writes a log, as CSV or TXT, with one line per label and a summary at the end.
4. Go through the log and act on every entry as the table below says.
5. Record the SUMMARY GOOD and BAD totals with the roll.

| Log entry | Meaning | Action |
|---|---|---|
| OK, with EPC, RSSI and FREQ | Tag read. RSSI is signal strength in dBm (closer to 0 is stronger); FREQ is the channel in kHz | None |
| BAD, NoTagId | No tag answered at that label | Treat it as a failed tag: mark it and replace it |
| ERROR, DUPLICATE TagId | The same EPC was read again | Check whether two labels carry the same EPC before releasing the roll |
| BAD, ReaderFailed | The reader itself failed | Stop and check the reader; those labels were not tested |
| SUMMARY GOOD / BAD | Totals for the run | Record them with the roll |

Reference results from the 2025 test runs:

| Test set | Runs | Tags per roll | Tags read | Overall pass rate | Pass rate per full roll | Median RSSI |
|---|---|---|---|---|---|---|
| Larry V3 job, Jun 11–19, 2025 | 50 (46 full rolls) | About 7,700 | 354,417 | 98.0% | Median 98.7%; range 92.0–99.9% | −40 dBm |
| All-Tag RMA 25-49, Jun 20–23, 2025 | 12 | About 4,900 | 58,317 | 99.0% | Median 99.5%; range 95.5–99.9% | −52 dBm |

These results show what normal looked like for that test; they are not a pass standard. Of the 50 Larry V3 runs, 34 logged at least one DUPLICATE TagId, so check duplicates whenever you verify a roll.

**Check and record.** No BAD, DUPLICATE TagId or ReaderFailed entry is left unresolved before the roll is released, and the totals are recorded with the roll.
