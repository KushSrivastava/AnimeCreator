"""One kind of error for everything a person may see."""


class AppError(Exception):
    """`message` says what happened, `next_step` what to do, `retry` whether trying again can help."""

    def __init__(self, code: str, message: str, next_step: str, retry: bool = False):
        super().__init__(f"{message} {next_step}")
        self.code, self.message, self.next_step, self.retry = code, message, next_step, retry

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "next_step": self.next_step, "retry": self.retry}
