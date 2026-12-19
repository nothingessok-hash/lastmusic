"""Application errors that are safe to show to the user."""

from __future__ import annotations


class AppError(Exception):
    """An expected error with an HTTP status and a machine-readable code."""

    def __init__(self, message: str, status_code: int = 400, code: str = "bad_request"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(AppError):
    def __init__(self, message: str = "Not found.", code: str = "not_found"):
        super().__init__(message, status_code=404, code=code)


class ConflictError(AppError):
    def __init__(self, message: str, code: str = "conflict"):
        super().__init__(message, status_code=409, code=code)


class ImportFailure(AppError):
    """An import could not be completed. The message explains why."""

    def __init__(self, message: str, status_code: int = 422, code: str = "import_failed"):
        super().__init__(message, status_code=status_code, code=code)
