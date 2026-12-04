"""Business logic. Routes stay thin and call into here."""


class ServiceError(Exception):
    """A request the service refuses, with the HTTP status the API should return."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
