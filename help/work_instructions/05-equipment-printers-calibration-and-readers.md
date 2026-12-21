# 5. Equipment: printers, calibration and readers

Choose the printer by tag type. Printronix T6000e and T4000 handle on-metal and specialty tags. Every RFID setup follows the same order: load, calibrate the media, then profile the RFID tag. Printronix and TSC printers use different tools and languages, so never apply one's commands or settings to the other.

#### Safety at the printer

- The printhead gets hot. After printing, let it cool at least one minute before touching it. If PRINT HEAD HOT appears, let it cool 5 minutes, then press PAUSE.
- Keep fingers clear of moving parts and away from cutter blades, which are sharp.
- Turn the power switch off before cleaning. For routine cleaning the manuals say to leave the cord plugged in so the printer stays grounded. Unplug it before a printhead change or any service work.
- Discharge static before handling smart labels or the printhead: touch an unpainted metal part of the printer frame, or wear a wrist strap grounded to the frame.
- Take off rings and other metal before reaching inside. Never touch the printhead's brown heating elements; if you do, clean them with 99% isopropyl alcohol.
- Keep the printer's air vents clear and its power socket within easy reach.

### 5.1 Our printers

| Printer | Key specs | RFID antenna | Managed with |
|---|---|---|---|
| Printronix T6000e (incl. T6304e) | T6304e: 4.1" print width, 300 dpi, up to 12 ips. The family also has 203 and 600 dpi and 6" models. 512 MB DRAM, 256 MB flash | 4-inch: adjustable internal antenna behind the printhead plus a fixed external antenna at the exit; RFID > Tag Calibration > Antenna Setting picks one (default Internal). 6-inch: fixed external only | PrintNet Enterprise (PNE); PGL or ZGL emulation |
| Printronix T4000 | 4.1" print width; 203 dpi at up to 10 ips or 300 dpi at up to 8 ips; 128 MB RAM, 128 MB flash | Fixed external antenna at the exit, no adjustment; regular and on-metal tags up to 1.2 mm thick | PNE; PGL or ZGL |
| Printronix T800 | Supports RFID tag profiling | Internal antenna with 7 slide positions | PNE |
| TSC MH241 | 203 dpi, up to 14 ips, 4.09" print width; 600 m ribbon; darkness 0–15 in the driver; label preview needs firmware 2.13 or newer | Depends on the installed option; confirm before an RFID job | TSC Console, Diag Tool, Comm Tool; TSPL |
| TSC TX210 | Desktop; 203 dpi at up to 8 ips (300 dpi at 6 ips); 4.25" print width; 300 m ribbon | No RFID encoder | TSC Console; TSPL |
| TSC Alpha-30L / 40L | Mobile and battery powered, direct thermal only; 203 dpi, up to 5 ips; 2.83" or 4.09" print width | No RFID encoder | TSC Console; TSPL |
| Zebra (e.g. ZT610R) | Compatible with our systems after specific setup | Per model | Zebra Setup Utility |

**Our workstations.** The encoding workstations are 106-501 through 106-512 and 106-523, 13 stations in all. Most run a Printronix T6304e with Seagull driver v2025.1 and printer firmware P302337.

**Firmware.** RFID printers run the vendor's RFID "Point Release" firmware, requested from Chris Brown or PTX Support. It is usually newer than the download on the website. Full Manufacturer Releases come out only about twice a year. Send the printer model and current firmware version with the request. Firmware changes are made by or with the Encoding Lead, after saving the printer's configuration.

**Chip table.** Printronix printers keep a chip table of supported RFID chips. New or unknown chips are tested and added before live use. If a new inlay won't profile, ask the vendor whether the firmware supports that chip.

### 5.2 WI-ENC-502: Set up a new printer

| Purpose | Get a new or replacement printer from the box to a calibrated, saved baseline before it runs any job. |
|---|---|
| Who | Encoding Lead. IT owns network settings; CCM packages are loaded by the Encoding Lead or the vendor. |
| When | A new or replacement printer arrives. |
| Tools and materials | The printer and power cord; approved media and ribbon; network settings from IT; the Seagull driver package (WI-ENC-508); the CCM package on an SD/micro SD card or USB drive, if one is used. |
| Safety and cautions | Discharge static before handling the printhead or smart labels, and keep fingers clear of moving parts. Never copy an old SSID or IP into a new printer, and never put the Reset command in a CCM file. |

1. Unpack, remove all packing material and connect power.
2. Load media and ribbon (WI-ENC-503).
3. Connect to the network. Wireless Printronix printers get their settings from an NPSH command file loaded through the CCM utility (below). IT owns network settings; never copy an old SSID or IP into a new printer.
4. Install the printer driver and BarTender or NiceLabel on the workstation ([software install guide](https://tinyurl.com/5f9usfuf)).
5. Calibrate the media, then the RFID (WI-ENC-504 and WI-ENC-505).
6. Print a configuration page and save the baseline configuration before any job.

Example NIC setup file (Printronix NPSH commands, saved with a .ncg extension). Change the SSID and parameters for our network:

```
!PTX_SETUP
NIC_SETUP
store net tcp opts -zeroiparp
store ifc from default
store ifc 2 wlan ssid ap1231_vl1_open
store pping opts enable
store pping packet 2
store pping period 2
END_NIC_SETUP
PTX_END
```

#### Loading a configuration package with CCM (Encoding Lead or vendor only)

1. Turn the printer off.
2. Insert the SD/micro SD card or USB drive holding the CCM package (CCMLOAD files).
3. Hold the Up-arrow key and turn the printer on. You will hear a beep and see the status LED flash.
4. At "Config Module Detected to Continue Press the Enter Key", press Enter.
5. If the printer says the CCM is empty, turn it off and check the files and how the card or drive is seated.
6. Turn the printer off and remove the card or drive. Repeat for each printer that needs the same setup.

Never put the "Reset" command in a CCM file. It can send the printer into a boot loop.

**Save the printer settings (Printronix).** Menu changes live only in the current configuration and are lost at power-off until saved. A printer holds up to eight saved configurations plus Factory.

1. Save with Configs > Control > Save Config, or accept the Auto Save prompt when going back online.
2. Name the configuration (up to 15 characters) under Configs > Custom.
3. Set Power-Up Config so the right configuration loads at start-up. Load Config switches between saved ones.
4. Print every saved configuration with Configs > Control > Print Config and keep the printouts on file.

**Check and record.** A configuration page prints, the media and RFID calibrations pass, and the baseline configuration is saved and printed. Record the driver version and port name for the workstation (WI-ENC-508).

### 5.3 WI-ENC-503: Load media and ribbon (T6000e family)

| Purpose | Load label stock and ribbon so labels feed straight, one per FEED, with the inlays lined up with the encoding antenna. |
|---|---|
| Who | Operators. Printhead pressure, burn line and ribbon tension adjustments are for trained technicians only. |
| When | Starting a job, at every roll change, and when changing ribbon. |
| Tools and materials | The roll and ribbon named on the job ticket (ribbon only for thermal-transfer jobs); cleaning supplies (WI-ENC-511). |
| Safety and cautions | Pause the printer first so no job feeds. The printhead gets hot. Discharge static before touching media or tags, and take off rings and other metal before reaching inside. |

1. Pause the printer and make sure no job will feed.
2. Open the media cover and the print mechanism.
3. Slide the hanger guide out, seat the roll flush against the side wall, and slide the guide back without binding.
4. Thread the stock above the guide bar, under the damper, and through the sensor and guides shown on the loading decal. Thick specialty tags may use a different path.
5. Set the edge guides lightly against the stock, with no bowing or wrinkling.
6. Position the sensor so its triangle sits over a real gap, notch or black mark, not over the inlay.
7. Close and lock the mechanism. Press FEED and check that exactly one label advances, tracking straight.

Ribbon is for thermal-transfer jobs only; direct-thermal stock uses none.

1. Confirm the ticket calls for thermal transfer and the ribbon matches the material.
2. Mount the supply roll flush with its flange.
3. Thread it between the printhead and platen to the take-up core.
4. Wind the take-up clockwise until flat and taut. Don't press the ribbon release while loading.
5. Close the mechanism and check a short sample for smears, wrinkles or gaps.

Clean the printhead, platen and sensors when you change ribbon (schedule in WI-ENC-511). Printhead pressure, burn line and ribbon tension adjustments are for trained technicians only.

Handling tips: the roll should unwind from the bottom and feed smoothly without pulling. Line the RFID inlays up with the encoding antenna zone. Store label stock in a climate-controlled area, and discharge static before touching media or tags.

**Check and record.** One label advances per FEED, tracking straight, and a short sample shows no smears, wrinkles or gaps. Note the media, ribbon and inlay lots for the first-article record.

### 5.4 WI-ENC-504: Calibrate the media

| Purpose | Set the printer to find the start of each label, so print and RFID land in the right place. |
|---|---|
| Who | Operators after training. Threshold changes, Manual Calibrate and Media Profile review are for the Encoding Lead. |
| When | After any stock change, before RFID tag profiling, and whenever labels skip or drift. |
| Tools and materials | The loaded stock and its spec (gap, mark or continuous, and the label length); PrintNet Enterprise for a Media Profile capture. |
| Safety and cautions | Keep fingers clear of the media path while the printer feeds. Keep calibration labels apart from good stock, and don't guess at thresholds. |

The optical sensor finds the start of each label by measuring light. A label on liner lets the least light through. The liner alone (the gap) lets through more, and no media at all lets through the most, which reads as paper out. Transmissive sensing finds gaps; reflective sensing finds black marks.

| Media | Sensor mode | What to check |
|---|---|---|
| Die-cut labels with a liner gap | Gap (transmissive) | Sensor sees the gap, not the inlay or print; one label per FEED |
| Stock with a black mark on the back | Mark (reflective) | Sensor crosses the real mark shown on the stock spec |
| Continuous stock | Continuous | Page length set correctly; no gap detection |

#### Auto calibration (Printronix)

1. Confirm the stock type and sensor mode from the job setup.
2. Check the media path, guides and sensor position before touching menus.
3. Press PAUSE, then run Auto Calibrate: select the Calibration icon on the Home screen and press ENTER, or go to Sensors > Calibrate > Auto Calibrate.
4. Let the printer feed. Keep calibration labels apart from good stock.
5. Check the sensed distance and thresholds in Sensors > Control. They must match the label pitch.
6. Press FEED a few times to confirm one label per press, then print a test label.
7. If it fails, recheck sensor position and material and retry once. Still failing: run the Media Profiler and call your Encoding Lead. Don't guess at thresholds.

#### On the T6000e and T4000

- Unlock the panel first: press the UP and DOWN arrows together until ENTER SWITCH UNLOCKED appears.
- Set the sensor type in Sensors > Control > Gap/Mark Sensor: Gap, Mark, or Disable for continuous stock. Mark is preferred for RFID media because the inlay can be mistaken for a gap, and it becomes the default when RFID is enabled.
- Keep the sensor's ▽ mark away from dark preprint, rounded label corners and the vertical gap between side-by-side labels.
- Set Media > Image > Label Length to the real label length before calibrating.
- Auto Calibrate won't run in Peel-Off handling; the panel shows CANNOT CALIBRATE.
- Check the Sensed Distance shown after calibrating. For Gap it is one label plus one gap; for Mark it is the leading edge of one black mark to the next. Press FEED a few times to confirm one label per press, then save the configuration.
- If the Media Profile shows the RFID antenna close to the gap threshold, an Encoding Lead raises Sensors > Control > Gap/Mark Thresh to 60–70% (default 50%) and re-runs Auto Calibrate.
- When Auto Calibrate keeps failing, run Sensors > Diagnostics > Manual Calibrate and follow the screen. A Media Profile needs labels at least 2 inches wide; press ENTER to stop it.

**Media Profiler.** It graphs the light level the sensor sees as stock moves, showing label, gap and any false peaks from an inlay or preprint. Print it from the printer's diagnostics menu, or capture it in PNE:

1. Open PrintNet Enterprise and add the printer by IP address.
2. Select the printer, then Applications > Media Profiler.
3. Press the green Start button with a run time of 5–10 seconds (0 means you stop it manually).
4. Save the profile with a note naming the media tested.

**Check and record.** The Sensed Distance matches the label pitch, each FEED advances exactly one label, a test label prints correctly, and the configuration is saved. Record the calibration result on the first-article record.

### 5.5 WI-ENC-505: Calibrate RFID (tag profiling)

| Purpose | Find where the chip sits in the label and set read and write power, so every tag encodes without writing its neighbors. |
|---|---|
| Who | RFID-qualified operators and Encoding Leads. RFID settings and manual power changes are for the Encoding Lead only. |
| When | After media calibration passes, each time a new RFID label goes in, and when the inlay lot changes. |
| Tools and materials | The calibrated printer loaded with the job's RFID stock; a separate RFID reader (Scan Fob or MC3300R) to check the test labels. |
| Safety and cautions | Never raise RFID power to make a weak tag read; extra power can write the tags next to it. The printhead under the pivoting deck gets hot. Discharge static before handling tags. |

Tag profiling finds the chip's position in the label and sets read and write power automatically. Media calibration must pass first, because profiling depends on accurate label position.

1. Find the chip or antenna loop on the label.
2. On the 4-inch T6000e, RFID > Tag Calibration > Antenna Setting chooses the antenna: Internal (default, behind the printhead) or External (fixed, at the exit). For the internal antenna, open the pivoting deck and slide it to the tag's loop every time a new RFID label goes in. The T4000 and 6-inch T6000e use only the fixed external antenna; the T800 has an internal slide with 7 positions.
3. Go to Settings > RFID > Tag Calibration > RFID Calibrate and press Enter. It can take several minutes and uses labels; keep them separate.
4. A green window means pass. A red window means fail: press Pause or Enter to clear it. The usual fix is repositioning the antenna slide. Otherwise the tag may not suit the reader, or power needs manual adjustment (Encoding Lead only).
5. Record pass or fail, the tag position and the configuration used.
6. Print and encode a few test labels. Read the EPCs with a separate reader and confirm no neighboring tag was written.

Never raise RFID power just to make a weak tag read. Extra power can write to the tags next to it.

For Zebra printers, use the Zebra Setup Utility: connect to the printer, open RFID calibration and follow the wizard.

**Printronix RFID settings** (Settings > RFID; the Encoding Lead changes these)

| Setting | Default | What it does |
|---|---|---|
| Control > RFID Active | Enable on the Factory configuration | Must be Enable. A grey RFID icon means the encoder wasn't detected at power-up |
| Control > Error Handling | Overstrike | Overstrike marks a failed label and retries on the next. Stop halts with RFID TAG FAILED. None takes no action, so never use it |
| Control > Label Retry | 10 (range 1–10) | Labels tried before an error is declared; Overstrike mode only |
| Control > Max Retry Error | Enable | Declares RFID MAX RETRY when the retries run out |
| Control > Overstrike Style | Fine Grid | Grey, Checkerboard, Fine Grid, or Error Type Msg (prints which error happened) |
| Calibration Params > Operation Order | Set by calibration | Encode before, during or after printing. If encoding during print breaks the printed image, switch to before or after |
| Calibration Params > Read / Write Power | Set by calibration | Leave as calibrated |
| Statistics | — | Tags passed, and write, read and lock failures, since the last Clear Tag Stats |

**RFID report for each job.** Clear the counters at job start with RFID > Statistics > Clear Tag Stats. At the end, print the report from Tools > Print Tests > Run Tests > Valid. Report and file it with the job.

- Save the configuration after every RFID calibration, or the values are lost at power-off.
- Peel-Off can't be used with the external antenna (T4000, T6000e).
- Inlays must sit at least 0.5–0.625 inch apart, centered and in the same place on every label. Closer than that, the printer can talk to two tags at once. Test new RFID media on our printers before buying large quantities.

**Check and record.** The calibration window shows green, the test EPCs read correctly on a separate reader, and no neighboring tag was written. Save the configuration, or the values are lost at power-off. The result, tag position and configuration are recorded in step 5.

### 5.6 WI-ENC-506: Set up and calibrate TSC printers (MH241, TX210, Alpha-30L/40L)

| Purpose | Set up, calibrate and keep running the TSC printers, which use their own tools and the TSPL language. |
|---|---|
| Who | Operators. Factory defaults and ribbon tension adjustments are for the Encoding Lead; part replacement is for technicians. |
| When | A media change, a calibration fault, or a status LED showing an error. |
| Tools and materials | TSC Console on the workstation; the job's stock; a charged battery for the Alpha-30L/40L. |
| Safety and cautions | Never apply Printronix commands or settings to a TSC printer. The printhead gets hot. Charge Alpha batteries only between 0 and 40 °C. |

- Use **TSC Console** for status, settings, file management, firmware and error logs across printers. After calibrating in Console, press Get to confirm the new settings took.
- Don't use the TSC Mobile Utility; the class trainer called it broken.
- Serial numbers decode as model, year, week, unit: MH223070139 = MH22, 2023, week 07, unit 0139.
- Status counters show ribbon remaining (approximate), label count, mileage in km, and printhead serial and odometer.

| Setting | What it does |
|---|---|
| Speed | Label travel speed; up to 14 ips on the MH241 |
| Density | Darkness |
| Paper width / height | Label size across and along the web |
| Media sensor | Gap, black mark or manual |
| Post-print action | Off, tear, peel, cutter, rewind or applicator |
| Reference, Direction, Shift X / Y | Where printing starts, print orientation, and left-right or up-down position |
| Max length | Must be larger than the label height; set too high, it disrupts calibration |
| Gap / Bline intensity, threshold | Calibration values; threshold can be fixed when a gap is hard to find |

**TSC manual calibration** (when auto calibration can't find the gap):

1. Run an auto calibration first.
2. Set the label height and the expected gap size.
3. Peel a label so only liner sits over the sensor and note the light reading in Console. Then do the same with a label on liner. On our class stock the liner read about 700 and the label about 200.
4. Set the threshold between the two readings. On clear-liner RFID stock, make sure light passes the inlay area, not the label edge.
5. Run a media profile to confirm the gap. Don't re-run calibration afterwards; it overwrites the manual values.

Those 700/200 readings are TSC classroom examples, not values to copy to another printer or stock.

#### Status LED (MH241 and Alpha)

| LED | Meaning |
|---|---|
| Green, solid | Ready |
| Green, flashing | Downloading data, or paused |
| Amber | Clearing data |
| Red, solid | Printhead open or cutter error |
| Red, flashing | Printing error: paper empty, paper jam, ribbon empty or memory error |

The TX210 has separate LEDs. A solid paper LED means out of paper and a flashing one means a jam; a solid ribbon LED means out of ribbon and a flashing one means ribbon near end.

#### Power-on utilities (MH241 and TX210)

1. Turn the printer off.
2. Hold the key: the right-hand select key on the MH241, or FEED on the TX210.
3. Turn the printer on while holding the key.
4. Watch the LED. Each stage blinks 5 times. Release the key when it reaches the function you want in the table below.

| Function | MH241: release at | TX210: release at |
|---|---|---|
| Sensor calibration (gap or black mark) | Red | First red (warning) LED |
| Self-test, then dump mode | Second amber | Red paper LED |
| Factory default (Encoding Lead only) | Green | Red ribbon LED |
| Black-mark (Bline) calibration | Green/amber | Red printhead LED |
| Gap calibration | Red/amber | Green power LED, blinking |
| Ready, skipping AUTO.BAS | Solid green | Green power LED, solid |

On the Alpha-30L/40L, calibrate from Menu > Sensor > Auto Calibration whenever the media changes. If that fails, use Manual Calibration with the label and gap size.

#### Alpha-30L/40L battery

- Hold the power key 2–3 seconds to turn the printer on or off.
- A full charge takes 3.5–5 hours on the 30L (3,030 mAh) and 4.5–6.5 hours on the 40L (6,200 mAh). Charge between 0 and 40 °C.
- The manual rates the battery Good up to 550 charge cycles or 70% capacity, Replace at 551–600 cycles or 67–70%, and Unusable past 600 cycles or below 67%.
- A flashing amber charging LED means the battery is too hot or cold, over voltage, timed out or missing.

#### Common TSC fixes

| Problem | Fix |
|---|---|
| Carriage Open | Close the print carriage until it latches |
| No Paper or Paper Jam | Reload the media, set the correct label size, calibrate the sensor and clear any stuck labels |
| Skipped labels | Check the label size, recalibrate (auto or manual gap) and blow dust off the sensor |
| Labels feed crooked | Move the media guide until it just touches the media edge |
| Print starts in the wrong place | Menu > Setting > Shift X or Shift Y; in BarTender, check the driver's vertical offset |
| Ribbon wrinkles | Ribbon tension knob and fine adjustment per the MH241 manual (Encoding Lead) |
| Not printing | Correct port in the driver, a working cable or wireless link, and a job that ends with PRINT |
| Gray line on blank labels | Clean the printhead and platen roller |
| Irregular printing | The printer is in hex dump mode; turn it off and on |

The TSC service manuals (MH241, TX210, Alpha-40L) cover part replacement such as the printhead, platen roller, sensor module and main board. That work is for technicians only.

**Check and record.** After calibrating in TSC Console, press Get to confirm the new settings took. A media profile confirms the gap, and each feed advances one label. Record the calibration result on the first-article record.

### 5.7 WI-ENC-507: Check tags and barcodes with readers and verifiers

| Purpose | Confirm RFID data and barcodes independently of the printer that made them. |
|---|---|
| Who | Operators. |
| When | First article, roll cross-checks, end-of-job verification, and whenever a tag or barcode is in doubt. |
| Tools and materials | Scan Fob, Zebra Wedge, Zebra MC3300R with 123RFID Mobile, or a barcode verifier; the expected EPC and barcode values from the job's data. |
| Safety and cautions | Use only Zebra-approved chargers. On a handheld, start at low power so you read only the tags you mean to check. |

| Tool | Use it for | Tips |
|---|---|---|
| Scan Fob | Quick check of single tags | Hold within about 6 inches and pull the trigger; a beep or light means a read. Connect by USB to view EPC, TID and user memory. Check battery and frequency if it won't read |
| Zebra Wedge | Typing tag data straight into Excel or other apps | Connect by USB and set keyboard emulation. Put the cursor where the data should land, then scan |
| Zebra MC3300R handheld (WI-ENC-509) | Roll checks and bulk reads | Start at low power and raise only as needed; sweep in an S pattern |
| Barcode verifier | Grading barcodes | Pass is ANSI grade B or better |

1. Pick the tool for the check you need from the table.
2. Read the tag or scan the barcode, following the tips for that tool.
3. Compare the result with the expected EPC or barcode value for that label in the job's data.

**Check and record.** Barcodes grade ANSI B or better, and each EPC read matches the expected value. Log the result in the QA log. Any mismatch is a hard stop (Card B, section 11.3).

### 5.8 WI-ENC-508: Install, upgrade or remove printer drivers

| Purpose | Install, upgrade and remove Windows printer drivers without corrupting them. |
|---|---|
| Who | Encoding Lead, who approves and records every driver change. IT provides admin rights. |
| When | A new workstation or printer, a new driver package, or a driver that has gone bad. |
| Tools and materials | Admin rights on the PC; the Seagull driver package (DriverWizard.exe) from the driver folder below; the printer's IP address and port for network printers. |
| Safety and cautions | Use only the Seagull Driver Wizard, never Windows Add a Device. Change drivers away from a live serialized job, and restart the PC after an upgrade or removal. |

Install, upgrade and remove Windows printer drivers only with the Seagull Driver Wizard (DriverWizard.exe in the driver package). The Windows Add a Device wizard doesn't always upgrade drivers correctly and can leave a driver corrupted. The current Printronix Auto ID driver package is version 2025.1, dated 31 March 2025; the 2024.2 package is also on file. Both are kept in Z:\\3 Encoding and Printing Files\\RFID Printer - Reader Files\\Printronix\\Seagull Driver. It covers the T6000e family, including the T6304, with PGL.

#### Install

1. Turn off the printer, connect the cable (USB or network) and turn it back on.
2. If the Windows Add a Device wizard pops up, click Cancel.
3. Open the driver package folder and double-click DriverWizard.exe.
4. Choose Install printer drivers, then Next.
5. Choose the connection type, then follow the wizard to set the printer name, port and model.
6. If Windows warns that the driver isn't digitally signed, continue; Seagull tests the drivers on all current Windows versions.

**TLS or non-standard ports.** Some printers need the Seagull Scientific Port Monitor. In the wizard, tick Seagull Scientific Port on the Install Components page, then choose Create Port > Seagull Scientific Port > New Port. Enter a port name, the printer's IP address or host name and the port number, and tick Enable TLS. It can also be installed from Control Panel: Print Server Properties > Ports > Add Port > New Port Type, then browse to the driver package's .inf file.

**Upgrade** (keeps current settings)

1. Double-click DriverWizard.exe.
2. Choose Upgrade printer drivers and select the printers.
3. Click Finish, then restart the PC.

#### Remove

1. Double-click DriverWizard.exe.
2. Choose Remove printer drivers and the removal method.
3. Click Finish, then restart the PC.

| Problem | Check |
|---|---|
| Install fails or stops | Admin rights on the PC, the cable or network link, a fresh copy of the driver package, and antivirus or firewall blocking it |
| Printer not detected | Cable seated, another USB port, reboot printer and PC, Device Manager showing an "Unknown device" |
| TLS connection fails | Port settings (IP, port number, TLS on), firewall, printer firmware supports TLS |
| General print errors | Printer uses the correct port; print a test page; Help in Printing Preferences opens the driver's troubleshooting guide |

**Check and record.** Print a test page through the new driver. Record the driver version and port names for each workstation.

### 5.9 WI-ENC-509: Set up and use the Zebra MC3300R handheld reader

| Purpose | Set up the handheld reader and use it to check rolls, count unique tags and find single tags. |
|---|---|
| Who | Operators. IT handles app installs and updates. |
| When | Roll checks, rewind and replacement work, and finding a tag. |
| Tools and materials | The MC3300R with its battery and charging cradle; the 123RFID Mobile app; Wi-Fi. |
| Safety and cautions | Use only Zebra-approved chargers. Use a wrist strap or protective case to prevent drops. |

The Zebra MC3300R is a rugged Android handheld with a built-in UHF RFID reader and a 1D/2D barcode scanner, on a 5,200 mAh battery. We use it with the 123RFID Mobile app to check rolls and find tags.

#### Setup

1. Install the battery: slide the cover latch to unlock, seat the battery, refit the cover and lock it.
2. Charge it in the cradle before first use, about 4 hours. Use only Zebra-approved chargers.
3. Hold the power button until the screen lights, then follow the prompts for language and Wi-Fi.

**DataWedge RFID profile** (sends tag reads into another app as keystrokes)

1. Open Apps > DataWedge > Profiles > New Profile and name it, for example RFID_Profile.
2. Turn on RFID Input. Select the internal reader and enable the hardware trigger.
3. Set antenna transmit power (5–30 dBm) for the read range you need and a tag read duration (for example 500 ms). Turn on Filter Duplicate Tags.
4. Turn on Keystroke Output, add the target app under Associated Apps, and save.

Pull and hold the trigger to read; the reader beeps or lights up on each read. Barcode Input is turned on in a DataWedge profile the same way.

#### 123RFID Mobile app

- **Install:** download the APK from Zebra's 123RFID Mobile support page, on the device over Wi-Fi or on a PC and copied over USB. Allow Settings > Security > Unknown Sources, then open the APK in the File Manager.
- **First launch:** set Settings > Regulatory to our region, then connect to the MC3300R under Readers if it doesn't connect by itself.
- **Settings:** antenna power under Settings > RFID > Advanced Reader Options > Antenna (more power reaches farther but drains the battery). Also set beeper volume, the LED, and a profile: Fastest Read, Cycle Count, Dense Readers, Optimal Battery, Balanced Performance or User Defined.

| Tab | Use it to |
|---|---|
| Rapid Read | Read a roll or batch and see total reads and unique tags. Compare unique tags with the labels you scanned: fewer means unread tags or duplicate EPCs |
| Inventory | List the EPC of every tag read, with details |
| Locate Tag | Find one tag by its EPC using a signal-strength meter |

To keep the results, turn on Settings > Application > Export Data; each inventory is then saved as a CSV file.

TagMatiks AT Lite is also documented for the MC3300R. It is an asset-tracking app (asset records, cycle counts, check-in and check-out), not part of the daily encoding flow.

**Check and record.** The unique-tag count matches the number of labels scanned; fewer means unread tags or duplicate EPCs. Export the inventory as a CSV when the result must be kept with the job.

### 5.10 WI-ENC-510: Monitor and back up printers in PrintNet Enterprise

| Purpose | Watch the Printronix printers over the network, get alerts and keep configuration backups. |
|---|---|
| Who | Encoding Leads and IT. |
| When | At setup, for daily status checks, for the weekly RFID success review, and for a backup after every calibration or change. |
| Tools and materials | PrintNet Enterprise 4.0 or later; printers with SNMP and port 9100 enabled; TCP ports 80, 9100 and 161 open; the correct .prg file for firmware updates. |
| Safety and cautions | Never power off a printer during a firmware upload. Print an Ethernet test page before any network change. Settings changes are for the Encoding Lead only. |

PrintNet Enterprise (PNE, version 4.0 or later) lets Encoding Leads and IT watch, configure and back up the Printronix printers over the network. Printers need SNMP and port 9100 enabled, and TCP ports 80, 9100 and 161 must be open in the firewall.

1. Download PNE from [printronixautoid.com](https://printronixautoid.com/) and install it, standalone or server-based. A tray icon shows the service is running.
2. Open http://localhost, or the server's IP, in a browser. Go to System Configuration > Printer Discovery and use Auto Discovery, or Manual Add by IP.
3. Give each printer a Location and a Nickname under Devices > Printers.

| Task | Where | Notes |
|---|---|---|
| Check status | Devices > Printers > the printer's dashboard | Online state, media and ribbon levels, printhead wear, faults |
| Email alerts | Alerts > Email Settings, then Alerts > Rules | Alert on Media Out, Ribbon Out, RFID encoding failures and Head Too Hot |
| Change settings | Configuration > Edit Configuration | Speed, print mode, RFID calibration or write power; Encoding Lead only |
| Update firmware | Tools > Firmware Upload (.prg file) | Never power off a printer during the upload |
| Back up or restore settings | Tools > Configuration Management | Download a .cfg after every successful calibration or change |
| Reports | Reports > Printer Statistics | Labels printed, errors, print hours and RFID success rates, as CSV or PDF |

Review RFID write success rates weekly to catch encoding problems early.

| Problem | Fix |
|---|---|
| Printer not discovered | Check the IP, SNMP enabled and firewall ports open |
| No alert emails | Check the SMTP login and send a test |
| Settings won't save | Admin rights; network not blocking ports |
| Firmware update fails | Use the correct .prg file for the model |
| RFID status missing | RFID Active enabled on the printer; latest firmware |

**Printer web page.** Each Printronix printer has its own web page at http://(printer IP address), with status, a virtual front panel and the full configuration. Print an Ethernet test page before any network change, and reboot the printer after submitting network settings. Printers ship without a web-page password, so IT should set the root and guest passwords.

**Check and record.** A .cfg backup is downloaded after every successful calibration or change, and RFID write success rates are reviewed weekly.

### 5.11 WI-ENC-511: Clean the printer

| Purpose | Keep the printhead, platen and sensors clean so print quality and media sensing stay reliable. |
|---|---|
| Who | Operators. Printhead replacement and mechanical adjustments are for technicians. |
| When | On the schedule in the table below, and before any mechanical adjustment. |
| Tools and materials | 99% or stronger isopropyl alcohol; lint-free cloths, swabs or wipes, or a printhead cleaning pen; a soft non-metallic brush or grounded vacuum; a thermal printer cleaning card (Printronix PN TSCCC-4-15) for baked-on residue. |
| Safety and cautions | Switch the printer off first; for routine cleaning leave the cord plugged in so it stays grounded. Let the printhead cool. Never spray liquid into the printer, never use canned air inside it, and never use alcohol on the lower sensor. |

Clean with 99% or stronger isopropyl alcohol on a lint-free cloth, swab or wipe, or with a printhead cleaning pen. Never spray liquid into the printer and never use canned air inside it.

#### Steps

1. Turn the power switch off and let the printhead cool for at least one minute.
2. Open the cover and the print mechanism.
3. Rub an alcohol wipe or cleaning pen across the printhead's brown heating elements. Don't touch them with bare fingers.
4. Peel label bits off the platen roller by hand, then wipe it with alcohol while turning it by hand.
5. Brush or vacuum the media sensors. Use an alcohol wipe only to lift adhesive from the upper sensor.
6. Wipe adhesive off the media damper and guides (Printronix) or the peel bar (TSC).
7. Let everything dry for 1 minute, reload, close the printer and press FEED.

#### What to clean, when and how

| Part | When | How | Never |
|---|---|---|---|
| Printhead | Printronix: each new ribbon roll (thermal transfer) or media roll (direct thermal). TSC: each new label roll | Rub an alcohol wipe or cleaning pen across the brown heating elements; let it dry 1 minute before reloading | Hard, sharp or abrasive tools; bare fingers on the elements |
| Platen roller | Every time you clean the printhead | Peel off label bits by hand, then wipe with alcohol while turning the roller by hand. Replace it if it has cuts or gouges | Sharp objects |
| Media sensors | Printronix: every printhead cleaning. TSC: monthly | Soft non-metallic brush or a grounded vacuum; an alcohol wipe only to lift adhesive from the upper sensor | Alcohol or solvents on the lower sensor |
| Media damper and guides (Printronix) | Every printhead cleaning | Alcohol wipe; remove all adhesive so labels don't peel off the liner | — |
| Peel bar (TSC) | As needed | Alcohol on a lint-free cloth | — |
| Cutter | When dust or adhesive builds up | Vacuum, then a cloth with a little WD-40 on the blade and guides; wipe dry | Alcohol on the blade |
| Exterior and interior | As needed | Damp lint-free cloth or mild detergent outside; grounded vacuum or soft brush inside; 75% ethanol to disinfect (TSC) | Canned air inside |

If streaks or voids remain after cleaning, baked-on ribbon residue may need a thermal printer cleaning card (Printronix PN TSCCC-4-15). Fixed vertical streaks in the same place mean a worn printhead. Clean it, inspect it, then try another media roll and another ribbon before replacing it.

**Check and record.** A sample label prints with no streaks or voids. Tell the Encoding Lead about any printhead that still streaks after the checks above.
