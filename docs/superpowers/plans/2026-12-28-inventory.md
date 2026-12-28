# Inventory: what is built

**Spec:** `docs/superpowers/specs/2026-12-28-inventory-design.md`

| Part | Where |
|---|---|
| Sections, counts, history, export | `jobmanager/inventory.py` (tables `inventory_stock`, `inventory_log`, made on first use) |
| Routes | `GET /api/inventory`, `POST /api/inventory/<section>`, `GET /api/inventory/export` in `app.py` |
| Page | view `inventory` in `templates/index.html`; one renderer for every section |
| Restore | `_restore_inventory` in `tools/restore_backup.py` |
| Suggestions box | `jobmanager/suggestions.py`, Settings section |
| Fill from ticket # | `/api/tools/from-ticket`, Tools forms |
| Tests | `tests/test_inventory.py`, `inventory_test.js`, `test_backup_downloads.py`, `test_suggestions.py`, `test_tool_fill.py` |

## Adding a section
Add one `Section` to `SECTIONS` in `jobmanager/inventory.py`: key, names, a function listing what it stocks, and
its usual reorder point if it has one. The page, routes, export and restore pick it up.
