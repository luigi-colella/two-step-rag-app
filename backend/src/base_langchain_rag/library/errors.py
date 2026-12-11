"""Why a Library operation was refused; every message is written for the user."""

import uuid
from datetime import datetime


class LibraryError(Exception):
    """A refused operation with a machine-readable `code` and a user-facing `message`."""

    code: str = "library_error"

    def __init__(self, message: str) -> None:
        """Keep the message shown to the user."""
        super().__init__(message)
        self.message = message


class ExistingDocumentError(LibraryError):
    """Refused because of another Document, which the user may want to open or replace."""

    def __init__(
        self, message: str, document_id: uuid.UUID, title: str, uploaded_at: datetime
    ) -> None:
        """Keep the other Document's identity next to the message."""
        super().__init__(message)
        self.document_id = document_id
        self.title = title
        self.uploaded_at = uploaded_at


class DuplicateDocumentError(ExistingDocumentError):
    """The upload has the same Fingerprint as an existing Document (ADR-0012)."""

    code = "duplicate"

    def __init__(self, document_id: uuid.UUID, title: str, uploaded_at: datetime) -> None:
        """Name the Document with the same content and its upload date."""
        super().__init__(
            f"Same content as {title}, uploaded on {uploaded_at.date().isoformat()}",
            document_id,
            title,
            uploaded_at,
        )


class NameConflictError(ExistingDocumentError):
    """A Document with the same file name exists; the user chooses Replace or Keep both."""

    code = "name_conflict"

    def __init__(
        self, file_name: str, document_id: uuid.UUID, title: str, uploaded_at: datetime
    ) -> None:
        """Ask whether to replace the Document with the same name (ADR-0011)."""
        super().__init__(
            f"A document named {file_name} already exists. Replace it?",
            document_id,
            title,
            uploaded_at,
        )


class DocumentNotFoundError(LibraryError):
    """No Document has this id."""

    code = "document_not_found"

    def __init__(self) -> None:
        """Explain that the Document is gone."""
        super().__init__("This document does not exist. It may have been deleted.")


class PassageNotFoundError(LibraryError):
    """The Document has no Chunk with this id, or its text no longer contains the Chunk."""

    code = "passage_not_found"

    def __init__(self) -> None:
        """Explain that the cited passage cannot be shown."""
        super().__init__("The cited passage could not be found in this document.")


class PendingUploadNotFoundError(LibraryError):
    """No Pending Upload has this id: it was confirmed, cancelled or purged."""

    code = "pending_upload_not_found"

    def __init__(self) -> None:
        """Explain that the upload is gone."""
        super().__init__("This upload no longer exists, please upload again")


class PendingUploadExpiredError(LibraryError):
    """The Pending Upload was confirmed after its expiry (ADR-0013)."""

    code = "pending_upload_expired"

    def __init__(self) -> None:
        """Ask for a new upload."""
        super().__init__("Upload expired, please upload again")


class NotRetryableError(LibraryError):
    """Retry was asked for a Document that is neither failed nor stuck."""

    code = "not_retryable"

    def __init__(self) -> None:
        """Explain which Documents can be retried."""
        super().__init__("Only failed documents, or documents stuck in ingestion, can be retried")


class IngestNotQueuedError(LibraryError):
    """The ingest job was not confirmed by the broker, so nothing was saved (ADR-0015)."""

    code = "ingest_not_queued"

    def __init__(self) -> None:
        """Ask the user to try again."""
        super().__init__("The document could not be queued for indexing, please try again")
