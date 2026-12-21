# 4. Encoding schemes and standards

The job ticket and customer spec set the scheme. Most retail jobs are GS1 SGTIN-96 built from the customer's UPC. Every encoding we produce must follow a GS1 or ISO standard, so each tag is unique and readable across the supply chain.

#### Schemes you will see

| Scheme | What it is | When we use it | Watch for |
|---|---|---|---|
| GS1 SGTIN-96 (EPC) | Serialized GTIN: the product's UPC plus a unique serial number | Retail item tags; generated with UPC2EPC | Correct company-prefix length and serial range. Never guess a scheme from a sample hex string |
| GS1 SSCC-96 | Serial Shipping Container Code | Pallets, cases and other shipping units | Build from the customer's SSCC spec, never from a copied SGTIN template |
| DoD | Department of Defense tag format | Military and government jobs | Follow the customer's DoD spec field by field |
| Decimal | Base-10 numbers (0–9) | Customer-requested numeric sequences and simple serials | Tags store binary, so a decimal serial is not the full EPC |
| Hexadecimal | Base-16 (0–9, A–F); each digit is 4 bits | How raw EPCs are written and read back | Leading zeros and fixed length matter when comparing values |
| ASCII | Characters stored as numbers: digits 48–57, A–Z 65–90, a–z 97–122 | Human-readable or custom text fields | ASCII text is not the same as GS1 binary encoding |

Two customers have their own formats, built by Job Manager (WI-ENC-605). GO2 uses random EPCs: `E2004` plus 19 random hex digits. CDO uses one running serial series, with each EPC being the serial written as 8 hex digits.

#### How an SGTIN-96 is built (96 bits = 24 hex characters)

| Field | Bits | What it carries |
|---|---|---|
| Header | 8 | Always 0x30, meaning SGTIN-96 |
| Filter | 3 | Item type; 1 = point-of-sale item |
| Partition | 3 | How the next 44 bits split between company prefix and item reference |
| Company prefix | 20–40 | The GS1 prefix taken from the UPC/GTIN |
| Item reference | 24–4 | Indicator digit plus the product number |
| Serial number | 38 | Unique to each tag |

Worked example: GTIN 00614141007349 with company prefix 0614141, filter 1 and serial 1234 encodes as **3034257BF400B780000004D2**. The old training guide showed 3034257BF400B78000000A1E for this example. That value actually carries serial 2590 (hex A1E), not 1234, so use the corrected value.

SSCC-96 follows the same pattern: header 0x31 (8 bits), filter (3), partition (3), company prefix (20–40) and serial reference (38–18). The last 24 bits are unallocated.

#### Converting decimal to hex

1. Divide the number by 16 and note the remainder (10–15 become A–F).
2. Divide the result by 16 again; repeat until the result is 0.
3. Read the remainders from bottom to top.

Example: 2748 ÷ 16 = 171 r 12 (C); 171 ÷ 16 = 10 r 11 (B); 10 ÷ 16 = 0 r 10 (A). So 2748 = ABC. Likewise 255 = FF.

#### Why standards matter: tag clutter

Tag populations are growing fast. Non-standard encodings cause "tag clutter", also called "tag pollution": duplicate or meaningless IDs that slow readers and confuse inventory systems. GS1 and ISO standards guarantee uniqueness and let readers be set up efficiently. They also make tags work between companies. Each standard defines the required and optional data elements, their order, and the allowed characters and bit conversion for each one.

Standards to know:

- [GS1 EPC Tag Data Standard](https://www.gs1.org/standards/epc-rfid): SGTIN, SSCC and other EPC schemes
- ISO/IEC 18000-63: UHF air interface, 860–960 MHz
- ISO/IEC 15962: data encoding rules and tag memory functions

Before release, verify the company prefix, item reference, filter, partition and serial with an approved decoder. Also check the barcode and the EPC point to the same item.
