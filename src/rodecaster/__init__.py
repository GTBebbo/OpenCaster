"""
RØDECaster Linux Companion.
A professional Linux control and configuration companion app for RØDECaster Duo and Pro II.
MIT License.
"""

__version__ = "1.0.0"

from rodecaster.core.client import RodecasterClient

__all__ = ["RodecasterClient", "__version__"]
