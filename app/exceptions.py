class AppException(Exception):
    """Same shape as the AppException in your existing project (status, message, message_code)."""

    def __init__(self, status: int, message: str, message_code: str):
        super().__init__(message)
        self.status = status
        self.message = message
        self.message_code = message_code
