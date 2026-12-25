"""Run an Omblepy script in a separate bundled process."""

import runpy
import sys
from pathlib import Path


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Expected the path to omblepy.py.")
    script = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(script.parent))
    sys.path.insert(0, str(script.parent / "deviceSpecific"))
    sys.argv = [str(script), *sys.argv[2:]]
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main()
