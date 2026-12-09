"""
Domain exceptions for TranscriberApp (copied from legacy).
"""


class DomainError(Exception):
    """Base domain exception."""

    pass


class AudioValidationError(DomainError):
    """Raised when audio file fails validation."""

    def __init__(self, message: str, validation_result: dict | None = None):
        super().__init__(message)
        self.validation_result = validation_result


class JobNotFoundError(DomainError):
    """Raised when a job is not found."""

    pass


class InvalidRequestError(DomainError):
    """Raised when a request is well-formed but not acceptable (e.g. blank name)."""

    pass


class TranscriptionError(DomainError):
    """Raised when transcription fails."""

    pass


class SummarizationError(DomainError):
    """The summary failed after a successful transcription: the transcription is kept so it is not paid for twice."""

    def __init__(self, message: str, transcription_text: str | None = None):
        super().__init__(message)
        self.transcription_text = transcription_text


class AuthenticationError(DomainError):
    """Raised when authentication fails."""

    pass


class AuthorizationError(DomainError):
    """Raised when authorization fails."""

    pass


class UploadNotFoundError(DomainError):
    """The chunked upload does not exist (or belongs to someone else)."""


class PayloadTooLargeError(DomainError):
    """An upload (or one of its chunks) exceeds the allowed size."""
