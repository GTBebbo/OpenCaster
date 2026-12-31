"""
Execution entrypoint when running `python3 -m rodecaster`.
"""

import sys
from opencaster.cli import main

if __name__ == "__main__":
    sys.exit(main())
