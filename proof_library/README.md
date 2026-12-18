# Proof Library (inside Job Manager)

The encoding team's Proof Library: find a customer's approved proof, build a new proof in the
Label Spec Builder, and (after the Admin sign-in) review new PDFs, publish proofs on hold and
follow up on customer approvals. It used to be its own app on port 8765 with its own updaters;
since Proof Library V3.5.0 / Job Manager 3.4 it runs inside Job Manager as the **Proofs** tab.

## How it fits together

- `../proof_engine.py` starts this app's web server inside Job Manager's process on a private
  loopback port (127.0.0.1, picked by Windows; nothing outside the host PC can reach it).
- Job Manager passes every `/proofs/...` request through to it and puts `/proofs` in front of the
  app's own links (`/api/...`, `/web/...`, `/manage/...`, `/label-spec...`, `/pdf/...`) on the way
  back, so the two apps never clash. The app's code still uses its original paths.
- Job Manager's job drawer asks `proof_engine.job_status()` for each job's proof: approved, on
  hold or missing, read straight from the registry and `<proof root>\_Proofs_On_Hold`.
- Settings are in Job Manager's `config.ini` under `[proofs]` (`registry`, `proof_root`,
  `admin_password`, `library`). `Host_Configuration.json` is not used here.

## Folders

| Path | What it is |
|---|---|
| `app/web/` | The browser app: `index.html`, `css/`, `js/` (one module per tab), `label-spec/` (Label Spec Builder), `fonts/` |
| `app/web_host.py` | The app's web server (the routes); `app/web_api.py` = the admin JSON API |
| `app/*.py` | Registry reading, proofs on hold, follow-ups, new PDF scanner, EPC engine, proof builder |
| `templates/Proof_Template.pdf` | The fillable proof template the builder fills |
| `tools/build_proof_template.py` | Rebuilds the template (dev only, needs reportlab): `python3 proof_library/tools/build_proof_template.py`. Keep field names; the app reads them |
| `docs/` | How the HTML app, the label spec builder and proofs on hold work |

## Where it came from

Copied from `Nima-Mohammadzadeh/Label-Spec-Builder` (`proof-library/`, V3.4.2, commit 551f535).
Changes made here: the app page may be shown in Job Manager's Proofs tab (frame-ancestors 'self');
`?build=` opens the builder pre-filled from a job; "Back to Job Manager" link; home links point at
`/proofs/`; the docs describe running it inside Job Manager.

Left out because they only belong to the stand-alone install: the launcher and `.bat` files, the
in-place updater, installers and setup dialogs, the bundled `_vendor` packages (Job Manager's
`requirements.txt` installs openpyxl and pypdf), the Proof Library's own tests (the Proofs tab tests are
in `../tests/test_proofs_tab.py`), and all Tk desktop windows (Proof Monitor, Customer control,
Proofs on hold, Hosted access, the desktop QA lookup). Everything they did is in the browser app, except
publishing a customer's signed PDF in place of a held proof, which `proof_handoff.release(signed_pdf=...)`
still supports but no browser screen offers yet.
