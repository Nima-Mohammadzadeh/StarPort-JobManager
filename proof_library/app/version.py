"""Single source of the Proof Library version. Change only this file when releasing."""
from __future__ import annotations
import csv, os, platform
from datetime import datetime
from pathlib import Path

VERSION = '3.5.0'
RELEASE_DATE = '2026-12-16'
RELEASE_NAME = 'Runs inside Job Manager as the Proofs tab'
LABEL = f'V{VERSION}'
STARTED = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
HISTORY_HEADERS = ['Started At', 'Version', 'Component', 'Computer', 'App Folder']


def title(component=''):
    return f'Proof Library {LABEL}' + (f' | {component}' if component else '')


def history_path():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Proof_Library' / 'Version_History.csv'


def record_start(component):
    """Append one line per start so you can see which version ran when. Best effort only."""
    try:
        path = history_path(); path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with path.open('a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new:
                w.writerow(HISTORY_HEADERS)
            w.writerow([datetime.now().strftime('%Y-%m-%d %H:%M:%S'), VERSION, component, platform.node(), str(Path(__file__).resolve().parent)])
        return path
    except OSError:
        return None


if __name__ == '__main__':
    print(f'Proof Library {LABEL} ({RELEASE_DATE}) - {RELEASE_NAME}')
