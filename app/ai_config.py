
import os
import re

from dataclasses import (
    dataclass,
    field
)

from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(
    __file__
).resolve().parent.parent


load_dotenv(
    BASE_DIR / ".env",
    override=False
)


# ==========================================
# AI CONFIGURATION ERRORS
# ==========================================


class AIConfigurationError(RuntimeError):

    pass


# ==========================================
# IMMUTABLE AI CONFIGURATION
# ==========================================


@dataclass(frozen=True)
class AIConfig:

    provider: str

    model: str

    api_key: str = field(
        repr=False
    )

    timeout_seconds: int

    max_output_tokens: int

    max_tool_rounds: int

    @property
    def is_configured(self) -> bool:

        return bool(self.api_key)


# ==========================================
# INTEGER CONFIGURATION VALIDATION
# ==========================================


def read_integer_setting(
    name,
    default,
    minimum,
    maximum
):

    raw_value = os.getenv(
        name,
        str(default)
    )

    try:

        value = int(raw_value)

    except (
        ValueError,
        TypeError
    ) as error:

        raise AIConfigurationError(
            f"{name} must be an integer."
        ) from error

    if not minimum <= value <= maximum:

        raise AIConfigurationError(
            f"{name} must be between "
            f"{minimum} and {maximum}."
        )

    return value


# ==========================================
# LOAD AND VALIDATE AI CONFIGURATION
# ==========================================


def load_ai_config(
    require_api_key=False
) -> AIConfig:

    provider = os.getenv(
        "AI_PROVIDER",
        "gemini"
    ).strip().lower()

    if provider != "gemini":

        raise AIConfigurationError(
            "Unsupported AI provider."
        )

    model = os.getenv(
        "AI_MODEL",
        "gemini-3.8-flash"
    ).strip()

    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
        model
    ):

        raise AIConfigurationError(
            "Invalid AI model identifier."
        )

    api_key = os.getenv(
        "GEMINI_API_KEY",
        ""
    ).strip()

    placeholders = {
        "your_api_key_here",
        "your_api_key",
        "replace_me"
    }

    if api_key.lower() in placeholders:

        api_key = ""

    if any(
        character.isspace()
        for character in api_key
    ):

        raise AIConfigurationError(
            "Invalid API key configuration."
        )

    if require_api_key and not api_key:

        raise AIConfigurationError(
            "Gemini API key is not configured."
        )

    timeout_seconds = read_integer_setting(
        "AI_REQUEST_TIMEOUT_SECONDS",
        default=45,
        minimum=5,
        maximum=120
    )

    max_output_tokens = read_integer_setting(
        "AI_MAX_OUTPUT_TOKENS",
        default=2048,
        minimum=128,
        maximum=16384
    )

    max_tool_rounds = read_integer_setting(
        "AI_MAX_TOOL_ROUNDS",
        default=10,
        minimum=1,
        maximum=30
    )

    return AIConfig(
        provider=provider,
        model=model,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        max_output_tokens=max_output_tokens,
        max_tool_rounds=max_tool_rounds
    )
