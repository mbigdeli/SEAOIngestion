"""Console entry: `python -m app.main` or `seao-ingest`."""

from __future__ import annotations

import sys


def main() -> None:
    try:
        from app.bootstrap import run_application
    except ImportError as e:
        msg = (
            "Required packages are missing (for example PySide6).\n\n"
            "From the project folder run:\n"
            "  pip install -r requirements.txt\n\n"
            f"Detail: {e}"
        )
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.user32.MessageBoxW(0, msg, "SEAO Ingestion — missing dependencies", 0x10)
            except Exception:
                print(msg, file=sys.stderr)
        else:
            print(msg, file=sys.stderr)
        sys.exit(1)

    sys.exit(run_application())


if __name__ == "__main__":
    main()
