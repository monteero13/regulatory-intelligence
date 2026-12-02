"""Entry point: python -m dashboard (Streamlit server on :8501)."""

import sys
from pathlib import Path

from streamlit.web import cli


def main() -> None:
    sys.argv = [
        "streamlit",
        "run",
        str(Path(__file__).with_name("app.py")),
        "--server.port=8501",
        "--server.address=0.0.0.0",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
    ]
    cli.main()


if __name__ == "__main__":
    main()
