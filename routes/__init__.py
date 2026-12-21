"""HTTP routes, one Flask blueprint per area. Each module reads the request, calls services/ and
answers JSON (or a page). Routes never talk to each other; shared work goes in services/."""
from routes import (archive, batch, data_files, db_changes, help, jobs, lookups, pages, priority,
                    proof_library, rewind, ribbon, rolls, serials, settings, sheets, stock, suggestions, templates, tools)

BLUEPRINTS = (pages.bp, lookups.bp, jobs.bp, archive.bp, batch.bp, rolls.bp, db_changes.bp,
              data_files.bp, rewind.bp, proof_library.bp, ribbon.bp, stock.bp, priority.bp, templates.bp, sheets.bp, suggestions.bp,
              help.bp, settings.bp, serials.bp, tools.bp)


def register(app):
    for bp in BLUEPRINTS:
        app.register_blueprint(bp)
