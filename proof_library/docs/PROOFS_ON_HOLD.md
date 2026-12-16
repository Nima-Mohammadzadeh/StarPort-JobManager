# Sending proofs from the Label Spec Builder (V2.24)

The Label Spec Builder and Proof Library now work on the same proof. The
builder sends a finished proof to the library, the library gives it its
Proof ID and holds it until the customer approves, and the builder shows
what happened to it.

```
Label Spec Builder ──Send to Proof Library──▶ Proofs on hold ──Approve and publish──▶ QA search
        ▲                                         (hidden from QA)        replaces the old proof,
        └──── status, Proof ID, current proof and its printer settings ──  old PDF archived
```

## 1. Make the proof

Open the builder from the Proof Library host (top menu **Label Spec
Builder**, or **Start label spec** on a proof's details page). Sending only
works from the host, not from the copy the launcher opens on one PC.

On **Review and proof** there is a **Proof Library** section with the
details the label layout doesn't hold. Everything in it prints on the proof:

| Field | Notes |
| --- | --- |
| Replaces Proof ID | The PF-... proof this one updates. Filled in for you when you start from a proof's details page. **Find the current proof for this item** lists the active proofs for the item; pick one, or **New item**. If that proof is for a different item or type (e.g. `087958235302 LSC` vs `087958235302`), Send asks you to confirm it really supersedes it (V3.4.1); the new proof keeps its own item and type, and Proofs on hold shows the confirmation. |
| Font type and size, Print, Printer speed, Printer darkness, Rewind orientation | Copied from the proof being replaced when left blank. |
| Item type | UPC or Non-UPC. Worked out from the item when left on automatic. |

Notes typed in step 2 of the builder print as **Production Notes** on page 2
of the proof.

Under the fields the builder lists what the proof is still missing:

- **Needed before it can go to the library** (red): customer, item number /
  UPC, label size, item type, and anything the builder's own Review marks
  in red. Sending is blocked until these are fixed.
- **Still missing on the proof**: the other proof fields (part description,
  inlay, encoding scheme, printer settings, starting serial, ...). You can
  send without them and send again later, but a finished proof should have
  them all.

## 2. Send it

Press **Send to Proof Library**. The host:

1. saves the spec to the shared `_Label_Specs` folder,
2. gives the proof its Proof ID and prints it in the header, with
   Replaces Proof ID filled in at the bottom,
3. puts it on hold in `<proof root>\_Proofs_On_Hold\<Proof ID>\`,
4. downloads the same PDF to your PC to send to the customer.

The builder then shows the status, for example
*"PF-1A2B... is on hold in the Proof Library, waiting for customer approval"*.
It checks again while the proof sheet is open, and when you reopen the spec.

Customer asked for a change? Fix the label and press **Send updated proof**.
The proof keeps its Proof ID; the earlier version is kept in the job's
`versions` folder.

## 3. Customer approves: publish it

An administrator publishes held proofs. On the host desktop: **Proof
Monitor > Proofs on hold**. In the browser (management mode): **Proof
Management > Proofs on hold**.

For each proof you can open the PDF, open the spec in the builder, and:

- **Approve and publish**: enter the customer approval date (and who
  approved, optional), tick the confirmation, and publish. The approval is written onto the proof. If it names a proof in
  Replaces Proof ID, that proof is replaced and its PDF moves to
  `_Superseded_Proofs`; nothing is deleted.
- **Publish customer's signed copy** (desktop): publish the PDF the customer
  signed and sent back instead. It must show the same Proof ID.
- **Take off hold**: the customer doesn't want it. The files stay in the
  hold folder.

After publishing, QA finds the new proof straight away and the old one is
gone from search. The builder shows *"approved and published"*, and sending
again from the same spec makes a new proof that replaces this one.

## Safety

- Held proofs are in a folder starting with `_`, so QA search, the PDF links,
  the new-proof monitor and the duplicate cleanup never see them.
- Room PCs can send proofs and read their status, but only an administrator
  can publish, and only with the customer approval date and confirmation.
- Approval dates must be on or after the day the proof was made, and not in
  the future.
- If a replaced proof was already replaced by someone else, publishing stops
  and asks you to send the proof again with the current Proof ID.
- To turn sending off, add `"proof_handoff": false` to
  `Host_Configuration.json` and restart the host.

## Files

```
<proof root>\_Proofs_On_Hold\PF-1A2B3C4D5E6F7A8B\
    proof.pdf      the proof as sent (and given to the customer)
    job.json       customer, item, Replaces Proof ID, status and history
    versions\      earlier versions, if it was sent more than once
```
