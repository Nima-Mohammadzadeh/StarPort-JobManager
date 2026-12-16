# Label Spec Builder (V2.23, V2.24)

The Label Spec Builder lays out a new RFID label and produces a proof sheet for
the customer to approve. It is bundled with Proof Library as
`app/web/label-spec/label_spec_builder.html`, plus a small integration script
`app/web/label-spec/label_spec_bridge.js`.

## Where to open it

| From | How | Where specs are saved |
| --- | --- | --- |
| Shared browser host | Top menu **Label Spec Builder**, or `http://<host>:8765/label-spec` | On the host, in `<proof root>\_Label_Specs` (everyone sees them) |
| Proof details page | **Start label spec** | Same as above; customer, item and size are filled in |
| Launcher (desktop) | **Label Spec Builder** button | This PC only, unless you pick a shared folder in Saved specs (Edge or Chrome). Pick `Z:\Proofs\_Label_Specs` to share with the host. |

Both places use the same spec file format, so a spec saved from a desktop into
`Z:\Proofs\_Label_Specs` shows up on the host and the other way round.

## Using it with the Proof Template

1. Build the label in the builder and go to **Review and proof**.
2. Press **Proof template data**. It downloads an `.xfdf` file.
3. In Acrobat, open the fillable Proof Template, then
   **Prepare Form > More > Import Data** and pick the file.

The fields filled are: Customer, Part Description, UPC or Item Number, Label
Size (`W x H in`, the format the app reads), PO, Inlay, Barcode Type, Encoding
Scheme, Human Readable, Starting Serial, Item Type, Approved By and Approval
Date. Fill the rest of the template (photos, printer settings, signature) by
hand.

## Sending the proof to Proof Library (V2.24)

On the host, the proof sheet has a **Proof Library** section with the extra
proof details (printer settings, Replaces Proof ID) and
**Send to Proof Library**. The proof goes on hold until the customer
approves, then an administrator publishes it and it replaces the old proof.
See [PROOFS_ON_HOLD.md](PROOFS_ON_HOLD.md).

## Starting from a proof

`/label-spec#pl=1&customer=..&item=..&size=..&type=UPC&proof=PF-...`
starts a new spec. Since V2.24 the proof in `proof=` becomes the new
proof's Replaces Proof ID, and its printer settings are copied in.
`/label-spec#pl=1&open=<spec file>.json` opens a shared spec (Proofs on hold
links to the spec each proof was made from). If the open spec had unsaved changes, it is saved on this
PC first. A size within 0.03 in of a standard size (L 1.764 x 0.718,
Y 1.85 x 0.91, S 2.91 x 0.47, B 2.126 x 1.339, W 3 x 1) picks that size;
anything else becomes a custom size. Sizes in mm or cm are converted.

## Host storage and safety

- One `.json` file per spec in `<proof root>\_Label_Specs`; writes are atomic.
- Delete moves the file to `_Label_Specs\_Deleted\<time>_<name>.json`.
- Saves are accepted only from the host's own page (same-origin check), only
  as JSON from the Label Spec Builder, under 1 MB, with a plain file name.
- Only PCs already allowed to reach the host (`allowed_clients`) can save.
- Specs never publish proofs or change the registry workbook.
- To turn shared saving off, add `"label_specs_shared": false` to
  `Host_Configuration.json`. The builder still opens; specs then save on each PC.

## Editing items on the label (V2.26)

Click any item on the label preview to open the **Edit item** panel under it. You can change the
text, font size (pt), font, bold / italic / underline, size (%), the exact position in inches,
nudge it (buttons or arrow keys, Shift = 10x), center it or snap it to an edge, put it back, or
remove it. Styles are kept in the spec's `sty` field, and sizes and positions use the same
offsets as dragging, so they carry onto the spec sheet and the proof.

**Bogle (V3.3).** The Font list includes **Bogle** and **Bogle Black**. The six Bogle files (Regular, Bold, Black and
their italics) are bundled in `app/web/fonts` and loaded by the builder page, so every PC shows them without
installing anything. The label snippet on the filled proof PDF embeds the Bogle faces it uses. Bogle is a licensed
font: keep it inside the team's app. To add another font, put its `.otf` files in `app/web/fonts`, add `@font-face`
rules to the builder's first `<style>` block and an entry to `FONTS` in `label_spec_builder.html`.

## Label editor pop-out (V3.1)

On the **Label** step the builder shows the label as a preview. Click the label or **Edit label** to open the
label editor, which fills the whole window: quick layouts, label size, the add-item toolbar, the label itself with
the item editor, and the label text fields. Every change saves as you go. **Done, back to builder** (or Esc)
closes it and returns to the builder with the updated preview; **Next: encoding** carries on from there.
Opening Saved specs or the Spec sheet closes the editor first.
