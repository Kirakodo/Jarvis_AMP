"""Nur für CI (tests/ci_tests.py setzt PYTHONPATH + CI_BYTECODE_DIR): hud_server.py wird je Runner einmal übersetzt.

Python 3.12 braucht zum Übersetzen von hud_server.py (über 7 MB) auf Windows 80-90 s. Jeder Test kopiert die Datei in
einen eigenen Ordner und übersetzte sie dort neu: das war fast die ganze Laufzeit. Hier wird das Ergebnis nach Inhalt
gemerkt (gleiche Bytes = gleiches Ergebnis, wie bei __pycache__). Eine geänderte Datei wird normal neu übersetzt.
Mit "python -I" gestartete HUD-Prozesse (Starttest, Rollback) benutzen das nicht und laufen genau wie am PC.
"""
import os

if os.environ.get("CI_BYTECODE_DIR"):
    import _imp
    import hashlib
    import marshal
    import sys
    from importlib.machinery import SourceFileLoader
    from importlib.util import MAGIC_NUMBER

    _echt = SourceFileLoader.source_to_code

    def _source_to_code(self, data, path, **kw):
        if not isinstance(data, bytes) or len(data) < 1_000_000 or any(v != -1 for v in kw.values()):
            return _echt(self, data, path, **kw)
        art = MAGIC_NUMBER + bytes([sys.flags.optimize])
        datei = os.path.join(os.environ["CI_BYTECODE_DIR"], hashlib.sha256(art + data).hexdigest() + ".bin")
        try:
            with open(datei, "rb") as f:
                code = marshal.loads(f.read())
            _imp._fix_co_filename(code, path)
            return code
        except (OSError, ValueError, EOFError, TypeError):
            pass
        code = _echt(self, data, path, **kw)
        try:
            neu = f"{datei}.{os.getpid()}"
            with open(neu, "wb") as f:
                f.write(marshal.dumps(code))
            os.replace(neu, datei)
        except OSError:
            pass
        return code

    SourceFileLoader.source_to_code = _source_to_code
