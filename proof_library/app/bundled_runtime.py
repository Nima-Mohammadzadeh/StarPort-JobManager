"""Load private dependencies from the extracted application, never pip-install."""
import importlib
import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parent / '_vendor'

def bootstrap():
    if sys.version_info < (3, 10):
        raise RuntimeError('Python 3.10 or newer is required.')
    if not VENDOR.is_dir():
        raise RuntimeError('Missing app/_vendor. Extract the entire ZIP before launching.')
    sys.path.insert(0, str(VENDOR))
    packages = {}
    for name in ('typing_extensions', 'et_xmlfile', 'openpyxl', 'pypdf'):
        try:
            mod = importlib.import_module(name)
            if not Path(mod.__file__).resolve().is_relative_to(VENDOR.resolve()):
                raise RuntimeError(f'{name} was loaded outside the bundled folder')
        except Exception as exc:
            raise RuntimeError(f'Bundled package {name} failed: {exc}. Re-extract the full ZIP.') from exc
        packages[name] = getattr(mod, '__version__', 'bundled')
    return packages

if __name__ == '__main__':
    print('PASS: bundled dependencies', bootstrap(), flush=True)
