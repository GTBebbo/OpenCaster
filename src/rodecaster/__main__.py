"""
Execution entrypoint when running `python3 -m rodecaster`.
"""

import sys
from rodecaster.cli import main

if __name__ == "__main__":
    sys.exit(main())
