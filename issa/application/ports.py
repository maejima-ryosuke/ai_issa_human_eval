from typing import Any, Protocol


class TextGenerator(Protocol):
    def generate_text(
        self,
        user_input: str,
        *,
        instructions: str | None = None,
        operation: str = "generate_text",
        max_output_tokens: int = 1500,
        temperature: float | None = None,
    ) -> str: ...

    def get_last_call_info(self) -> dict[str, Any]: ...
