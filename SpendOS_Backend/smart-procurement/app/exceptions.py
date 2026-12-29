"""
Custom exceptions for SpendOS.
"""

class VendorDiscoveryError(Exception):
    """Raised when vendor discovery permanently fails after retries."""
    pass


class AIBusyError(Exception):
    """Raised when Groq still refuses a call after the retries, or asks for a long wait."""

    def __init__(self):
        super().__init__("The AI service is busy or out of free quota. Please try again later.")
