# 3. RFID fundamentals

An RFID tag is a chip and an antenna, together called the inlay. It answers a reader's radio signal with the data stored in its memory. Our retail work is almost all UHF (860–960 MHz), which reads many tags at once at long range.

#### The parts

- **Tag or inlay:** chip plus antenna, built into the label. Inlays you will see on tickets include Alien Squiggle, Impinj M730 and Tageos EOS-300.
- **Reader:** sends out radio waves and receives the tag's reply. Examples are handheld readers, the Scan Fob and the encoder inside an RFID printer.
- **Antenna:** attached to the reader; it broadcasts the signal to the tags.

RFID runs in three frequency bands: LF at 125–134 kHz (pet microchips, security badges), HF at 13.56 MHz (NFC) and UHF at 860–960 MHz (retail, logistics, warehouses). We use UHF because it gives the longest read range and fastest data transfer.

#### RFID compared with barcodes

|  | RFID | Barcode |
|---|---|---|
| Items read at once | Many | One |
| Line of sight | Not needed | Required |
| Can be rewritten | Yes, on most tag types | No |
| Read range | Up to several meters (UHF) | A few inches |
| Cost per label | Higher | Lower |

Most of our labels carry both: RFID for the customer's inventory counts, and a barcode for scanning at the point of sale.

#### Tag memory banks

| Bank | What it holds | What we do with it |
|---|---|---|
| EPC | The item's unique identifier | Encoded on nearly every job; must match the job's target exactly |
| TID | Chip maker's ID, written at the factory | Read only. It identifies the chip family; it never replaces the EPC |
| User | Optional customer data | Write only when the customer spec calls for it |
| Reserved | Access and kill passwords | Write only when the spec calls for it; keep lock states as specified |

#### Every job produces three things, and each is checked on its own

| Output | What it is | How we confirm it |
|---|---|---|
| Visible print | Text, graphics and barcodes on the label | Visual check, then a barcode scan or verifier grade |
| RFID memory | The EPC stored on the chip | An independent RFID read, compared with the expected EPC |
| Production record | Serial numbers, counts, rejects and roll IDs | Reconciling the record against the physical labels, not the print-queue count |

The inlay and antenna leave small bumps on the label surface. Print directly over the inlay can show light spots or lines, so keep barcodes off the chip. Make sure the customer accepts any print over the inlay.
