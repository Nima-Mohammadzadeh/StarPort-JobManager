# Customer encoding schemes

One Word doc per customer data sheet: `<Customer> - Encoding Scheme.docx`, using the exact customer name.
Each doc explains how the customer's EPCs are built and checked, for the encoding floor. The
**customer-encoding-scheme-doc** skill writes them. The **add-customer-data-sheet** skill
(`.claude/skills/`) creates or updates the customer's doc whenever it adds or changes a data sheet,
in the same pull request.

Copy a doc to the customer's folder on the Z: drive when the floor needs it there. The copy here is the
master.

| Customer | Sheet key | Doc |
|---|---|---|
| GO2 | `go2_rand` | not written yet |
| CDO | `cdo_seq` | not written yet |
| Venture Research | `venture_seq` | not written yet |
| Excelta Corporation | `excelta_seq` | not written yet |
