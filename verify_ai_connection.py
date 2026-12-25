
import sys

import httpx

from app.ai_config import (
    load_ai_config,
    AIConfigurationError
)


def verify_ai_connection():

    config = load_ai_config(
        require_api_key=True
    )

    url = (
        "https://generativelanguage.googleapis.com"
        "/v1beta/models/"
        f"{config.model}:generateContent"
    )

    headers = {
        "x-goog-api-key": config.api_key,
        "Content-Type": "application/json"
    }

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "Reply with the text OK."
                        )
                    }
                ]
            }
        ],
        "generationConfig": {
            "maxOutputTokens": min(
                config.max_output_tokens,
                512
            )
        }
    }

    with httpx.Client(
        timeout=config.timeout_seconds,
        follow_redirects=False
    ) as client:

        response = client.post(
            url,
            headers=headers,
            json=payload
        )

    if response.status_code != 200:

        raise RuntimeError(
            "Gemini API request failed. "
            f"HTTP status: {response.status_code}."
        )

    result = response.json()

    texts = []

    for candidate in result.get(
        "candidates",
        []
    ):

        content = candidate.get(
            "content",
            {}
        )

        for part in content.get(
            "parts",
            []
        ):

            if (
                isinstance(
                    part.get("text"),
                    str
                )
                and not part.get("thought", False)
            ):

                texts.append(
                    part["text"]
                )

    if not any(
        text.strip()
        for text in texts
    ):

        raise RuntimeError(
            "Gemini returned no usable text response."
        )

    print("=" * 60)

    print("TWIGGY GENIE AI CONNECTION VERIFIED")

    print("=" * 60)

    print("Provider:", config.provider)

    print("Model:", config.model)

    print("PASS: API authentication")

    print("PASS: Real AI generation")

    print("PASS: Valid model response")

    print("=" * 60)


if __name__ == "__main__":

    try:

        verify_ai_connection()

    except (
        AIConfigurationError,
        RuntimeError
    ) as error:

        print("FAILED:", str(error))

        sys.exit(1)

    except httpx.HTTPError:

        print(
            "FAILED: Unable to connect to Gemini API."
        )

        sys.exit(1)

    except ValueError:

        print(
            "FAILED: Invalid Gemini API response."
        )

        sys.exit(1)
