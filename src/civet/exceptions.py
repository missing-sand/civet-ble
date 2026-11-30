class CivetError(Exception):
    """Base exception for Civet-related errors."""

class CivetNotFoundError(CivetError):
    """Raised when the Civet cannot be found."""
