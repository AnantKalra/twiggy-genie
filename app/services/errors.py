"""One error type for all business rules.

Every refusal has a machine-readable `code` (e.g. ALLERGEN_CONFLICT) and a human/LLM-readable
`message` that says what to do next. REST turns it into an HTTP error; MCP returns it to the AI.
"""


class ServiceError(Exception):
    status = 400

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, **self.extra}


class NotFound(ServiceError):
    status = 404


class Forbidden(ServiceError):
    status = 403


class Conflict(ServiceError):
    status = 409
