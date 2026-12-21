# 7. Daily workflow: from job ticket to shipment

Every job moves through nine stages and two gates: proof approval and in-run quality checks. A job moves to the next stage only when the evidence for the current one is in hand.

![](img/wi-page-53.png)

*encoding job flow · 9 stages, 2 gates*

A rejected proof loops back to setup. A failed QC check stops the run until the Encoding Lead approves a restart.

### 7.1 WI-ENC-701: Start the shift

| Purpose | Log on, see what is scheduled and pick up open work before touching a printer. |
|---|---|
| Who | Operators. |
| When | The start of every shift. |
| Tools and materials | The Radius DCU, schedule and Work List; the whiteboard; Job Manager (Priority card and roll notes); the previous shift's handoff (Card C). |
| Safety and cautions | Quarantined rolls stay segregated until the Encoding Lead releases them. |

1. Log on to the Radius DCU at your work center (WI-ENC-607). Your status shows N01 Lack of Work/No Job until you start a job.
2. Check the Radius schedule, which is built into Radius, and the DCU Work List for the jobs at your work center. Check the whiteboard and the Job Manager Priority card for rush and high-priority jobs.
3. Read the previous shift's handoff and the roll notes in Job Manager for open jobs, last accepted serials and any quarantined rolls.
4. Run Card A (section 11.2) on each printer you will use.

**Check and record.** You are logged on to the DCU in N01, you know your jobs and their priority, and you have run Card A on each printer you will use.

### 7.2 WI-ENC-702: Read the job ticket

| Purpose | Pull everything the job needs from the ticket before any setup. |
|---|---|
| Who | Operators. |
| When | Before pre-checking each job. |
| Tools and materials | The job ticket; the job ticket walkthrough; the customer's folder; the Chip Data Matrix. |
| Safety and cautions | Don't guess at anything the ticket leaves unclear. |

1. Find each field in the table below on the ticket, and note what it tells you.
2. Check that the material and inlay suit the read range, environment and surface.
3. Look up the chip's memory size, protocols and programming parameters in the Chip Data Matrix.
4. Take any unclear item to Dawn Williams or Customer Service before setup.

See the [job ticket walkthrough](https://tinyurl.com/3yscy6bp).

| Ticket field | What to look for |
|---|---|
| Customer | Usually highlighted. Use it to find the customer's folder and previous jobs |
| Part number | Identifies the label; often includes size and material |
| Specifications | Label size (e.g. 4" × 6"), inlay type (e.g. Alien Squiggle, Impinj M730) and quantity |
| Special instructions | Customer-specific requirements and encoding scheme details |

Know the material:

- **Paper** is economical and suits short-term use.
- **Synthetics** such as polyester and polypropylene are durable and weather-resistant.
- **On-metal** labels are built for metal surfaces.

The inlay must suit the read range, the environment (temperature, humidity) and the surface (plastic, metal, liquid). The Chip Data Matrix lists memory size, protocols and programming parameters for each chip.

**Check and record.** You can state the customer, part number, label size, inlay, quantity, encoding scheme and special instructions before moving on to WI-ENC-703.

### 7.3 WI-ENC-703: Pre-check the job

| Purpose | Catch ticket, data and quantity mismatches before any setup. |
|---|---|
| Who | Operators. |
| When | After reading the ticket, before building the data. |
| Tools and materials | The job ticket; the Radius schedule; the encoding checklist; the customer's folder and UPC information. |
| Safety and cautions | If the customer's data doesn't match the ticket, hold the job. |

Use the [encoding checklist](https://tinyurl.com/yhc5c5vh).

1. Customer name matches the ticket; job number and PO confirmed.
2. Label size, inlay type and inlay placement match the ticket.
3. Quantity matches between the ticket and the schedule. Resolve any difference before you start.
4. Overrun added: **2% for retail, 7% for insertion**.
5. Encoding scheme confirmed (SGTIN, SSCC, or custom such as DoD), and the data structure matches the customer's requirement.
6. UPC double-checked against the customer's information; item description complete.
7. Special instructions noted, and any unusual encoding or print steps highlighted.
8. Customer folder checked for previous jobs, recurring issues and preferences.

If the customer's data doesn't match the ticket, hold the job. Escalate and get a revised proof before production.

**Check and record.** Every line of the encoding checklist is complete, and any difference has been resolved or escalated before setup.

### 7.4 WI-ENC-704: Build the data and set up

| Purpose | Start the job in Radius, build its data in Job Manager, connect BarTender and prepare the printer. |
|---|---|
| Who | Operators. RFID tag profiling needs RFID qualification. |
| When | After the pre-check passes. |
| Tools and materials | The Radius DCU; Job Manager; BarTender; the job's media, ribbon and RFID stock. |
| Safety and cautions | Follow the printer safety rules in section 5. Never save changes to the production template. |

1. Start the job in the Radius DCU (Work List, select the job, Start). It opens in 100 Make Ready; use that status for all setup, and check the process step.
2. Create the job in Job Manager (WI-ENC-605). It builds the job folder and data files, takes the serial range and copies the BarTender template into the job's Print folder.
3. Check the data files (WI-ENC-601).
4. Open the template in BarTender with the job's Copy path buttons, and connect the data (WI-ENC-602).
5. Load media and ribbon, calibrate the media, and run RFID tag profiling (WI-ENC-503 to WI-ENC-505).

**Check and record.** The job is in 100 Make Ready, the data files are checked, the template is connected to the job's data, and the printer is calibrated and profiled with its configuration saved.

### 7.5 WI-ENC-705: Run the first article and send the proof

| Purpose | Prove the print, barcode and RFID data on a small sample, then get customer approval before any volume. |
|---|---|
| Who | Operators build the sample and proof; the Customer Service team handles approval. |
| When | Every job, after setup and before production. Issue a new proof after any significant change. |
| Tools and materials | A small sample of labels; a separate RFID reader; a barcode scanner or verifier; a ruler; the Proof V3.docx template. |
| Safety and cautions | Never pass a label on looks alone. A proof is not production approval until the required signatures are in. |

Print a small sample and check all three outputs before any volume:

1. Correct customer, job, part number, template revision and label stock.
2. Size, orientation, margins and text correct, with nothing clipped.
3. Barcode scans to the expected value, at the required verifier grade if one is specified.
4. Print is clean: no smears, ribbon wrinkles, missing dots or damage over the inlay.
5. EPC read with a separate reader matches the expected EPC and serial.
6. Serial start value, expected count and uniqueness rule are approved.
7. For variable data, check several records: shortest and longest values, leading zeros and special characters.

Record every result. Never pass a label on looks alone.

**Build the proof** on the template at **Z:\\3 Encoding and Printing Files\\Checklists & Spreadsheets\\Proof V3.docx**.

| Proof section | Example |
|---|---|
| Customer details | Starport Tech; contact Sanders Roth; PO SP468135 |
| Part description | 2.126" × 1.339"; TT paper; adhesive TA |
| UPC and inlay | 12-digit UPC 123412341234; EOS-300 (Tageos 300 inlay) |
| Encoding scheme | SGTIN, SSCC or custom, with its data structure |
| Fonts | Every font used and its size |
| Printer settings | Speed, darkness and any special configuration |

Attach a printed sample with a ruler for scale, plus the barcode scan result and the RFID read result. Add a diagram showing how the label sits on the product.

**Get approval.** Send the digital proof to the Customer Service team (customerservice@starporttech.com), and keep the physical sample ready. Record every customer comment and make changes promptly. Issue a new proof for any significant change. Keep every version, record approval dates and conditions, and file the approved proof with the job ticket. A proof is not production approval until the required signatures are in.

**Check and record.** Fill in the first-article record (Records to keep, section 8) and file the approved proof with the job ticket.

### 7.6 WI-ENC-706: Run production

| Purpose | Print and encode the job with in-run checks, so any bad label is caught early. |
|---|---|
| Who | Operators. |
| When | After first-article and proof approval. |
| Tools and materials | The approved sample; roll IDs; blank stock; the QA log; a barcode scanner and separate RFID reader; the Radius DCU; Job Manager, with the rewind page and Scan Fob for the roll cross-check. |
| Safety and cautions | Stop safely at roll changes. Keep failed labels separate, and never put an unverified label back on the roll. |

1. Before starting, confirm approval, the known-good sample, the roll ID, the first serial and the blank stock on hand. On Printronix RFID printers, clear the RFID counters (RFID > Statistics > Clear Tag Stats).
2. Run the job. Watch for faults and print quality, and keep failed labels separate.
3. **Every roll:** cross-check it on the Job Manager rewind page (WI-ENC-707). Scan tags with the fob and confirm each one shows on the right roll and label, including the FIRST and LAST tags. Any tag that doesn't match or doesn't read goes to your Encoding Lead.
4. **At a roll change:** stop safely, select Bad and the Roll Change code in the DCU, and record the last accepted serial and roll ID. Re-check the new media, ribbon or inlay lot, and re-profile RFID if the lot changed.
5. In the Radius DCU, record good and bad quantities as you go and print a trace tag for each output roll (WI-ENC-607). Mark each finished roll Complete in Job Manager. At the end of your shift, mark unfinished rolls Left in progress with a note.

**Full verification** means four checks. The barcode verifies at ANSI grade B or better, and a full RFID read matches the job spec. The print has no defects and every element is in place. The encoded data matches the database, including serial sequence.

**End of job:** run full verification on the last 10 labels, confirm the total matches the order, and confirm every roll was cross-checked on the rewind page.

**If any check fails:** stop and pull the suspect labels aside. Record the last good serial, the time and the roll position, and call your Encoding Lead. Record the failed labels as Bad in the DCU with the closest status code. Never put an unverified label back on the roll. Restart only through WI-ENC-905.

**Check and record.** End-of-job verification passes, the total matches the order, every roll has been cross-checked on the rewind page, and every roll shows in the DCU and in Job Manager.

### 7.7 WI-ENC-707: Rewind and replace labels

| Purpose | Rewind the finished rolls, replace failed labels with authorized serials, and track every roll and box. |
|---|---|
| Who | Rewind operators. The Encoding Lead authorizes replacement serials and adds data in Job Manager. |
| When | After production, before close-out. |
| Tools and materials | The job ticket number, customer name and PO, quantity encoded, and start and stop serials; the rewind tablet with the Job Manager rewind page; the Scan Fob; the original job settings. |
| Safety and cautions | Never edit data files or reuse serials. Never assume a quantity from a nominal roll size. |

Before rewinding, gather the job ticket number, customer name and PO, total quantity encoded, and start and stop serials. Cross-check the encoded data against the job spec.

1. Identify the range of labels that need replacing.
2. Recreate them with the original job settings and the authorized serial numbers. A replacement is not automatically the next serial in sequence.
3. Inspect each replacement, read-test its RFID, and compare it with the originals.

At the rewind station, open the Job Manager rewind page on the tablet and pick the job. Scan a tag with the fob to see which roll and label it is; the page calls out the FIRST and LAST tags. If the job needs more labels than it was created with, use **Add data** in Job Manager. Never edit data files or reuse serials. If finished rolls go back for rework, update their trace tags in Radius first (WI-ENC-608).

Track each roll by roll ID, Radius trace tag, quantity, and first and last verified EPC. Track each box by box ID, the roll IDs inside and the actual quantity. Never assume quantity from a nominal roll size. If a customer wants four rolls per box, check those four roll IDs and counts before making the box label.

**Check and record.** Every replacement is inspected, read-tested and matches the originals. Each roll is recorded by roll ID, trace tag, quantity and first and last verified EPC, and each box by box ID, roll IDs and actual quantity.

### 7.8 WI-ENC-708: Close out the job

| Purpose | Reconcile every label and serial, close the job in Job Manager and Radius, and report to Customer Service. |
|---|---|
| Who | Operators. |
| When | The job is finished at your work center, or the shift ends with the job still open. |
| Tools and materials | Job Manager (with serial lookup); the printer's RFID report; the Radius DCU; the closeout report. |
| Safety and cautions | Serial ranges are recorded in Job Manager, not Radius. Account for every label before the job closes. |

1. Check that every roll shows Complete in Job Manager, and print the printer's RFID report (Tools > Print Tests > Run Tests > Valid. Report) for the job file.
2. Record the first and last serial numbers for the whole job in Job Manager; serial tracking lives there, not in Radius. Include any gaps from replacements and the ranges of any added data, which may not sit next to the original range. Job Manager's serial lookup helps confirm them.
3. End the task in the Radius DCU and confirm the final quantity. Choose Suspend instead if the job isn't finished at this work center.
4. Send Stacie the closeout report: customer PO, job ticket number, original start and stop numbers, replacement details and any special notes.
5. File a copy with the job ticket and update the job record with final quantities and serial ranges.
6. Reconcile: authorized quantity = accepted + rejected or calibration + not produced.
7. If the job carries over, mark open rolls Left in progress in Job Manager and fill in the shift handoff (Card C, section 11.4).

**Check and record.** The reconciliation in step 6 balances, the closeout report has gone to Stacie, and a copy is filed with the job ticket.
