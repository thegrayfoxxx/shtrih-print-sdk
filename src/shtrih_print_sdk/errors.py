"""Exceptions exposed to SDK callers."""


class ScaleError(Exception):
    """Base class for failures reported by the SDK."""


class TransportError(ScaleError):
    """The transport could not complete an exchange."""


class ResponseTimeoutError(TransportError):
    """No reply arrived before the request deadline."""


class SessionBusyError(TransportError):
    """The device already holds a reply belonging to another exchange."""


class UnsupportedOperationError(ScaleError):
    """The selected backend does not implement this operation."""


class DriverError(ScaleError):
    """The driver or its local bridge failed."""

    def __init__(self, message: str, *, code: int | None = None) -> None:
        self.code = code
        super().__init__(message)


class ProtocolError(ScaleError):
    """The scale returned a reply that could not be interpreted."""


class CommandRejectedError(ProtocolError):
    """The scale rejected the frame with a NAK."""


class OutcomeUnknownError(ScaleError):
    """A modifying request was sent but its outcome could not be determined."""

    def __init__(self, operation: str, reason: ScaleError) -> None:
        self.operation = operation
        self.reason = reason
        super().__init__(f"{operation}: outcome unknown ({reason})")


class DeviceError(ScaleError):
    """The device returned a non-success result code."""

    def __init__(
        self,
        operation: str,
        code: int,
        description: str | None = None,
        *,
        data: bytes = b"",
    ) -> None:
        self.operation = operation
        self.code = code
        self.description = description
        self.data = data
        message = f"{operation}: device result {code}"
        if description:
            message += f" ({description})"
        super().__init__(message)
