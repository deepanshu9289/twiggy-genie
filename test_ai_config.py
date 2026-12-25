
import os
import unittest

from unittest.mock import patch

from app.ai_config import (
    load_ai_config,
    AIConfigurationError
)


class TestAIConfig(unittest.TestCase):

    def test_default_configuration(self):

        with patch.dict(
            os.environ,
            {},
            clear=True
        ):

            config = load_ai_config()

            self.assertEqual(
                config.provider,
                "gemini"
            )

            self.assertFalse(
                config.is_configured
            )

    def test_required_api_key_missing(self):

        with patch.dict(
            os.environ,
            {},
            clear=True
        ):

            with self.assertRaises(
                AIConfigurationError
            ):

                load_ai_config(
                    require_api_key=True
                )

    def test_placeholder_key_rejected(self):

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": (
                    "YOUR_API_KEY_HERE"
                )
            },
            clear=True
        ):

            self.assertFalse(
                load_ai_config().is_configured
            )

    def test_api_key_hidden_from_representation(self):

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": (
                    "isolated-test-credential"
                )
            },
            clear=True
        ):

            config = load_ai_config(
                require_api_key=True
            )

            self.assertTrue(
                config.is_configured
            )

            self.assertNotIn(
                "isolated-test-credential",
                repr(config)
            )

    def test_unapproved_provider_rejected(self):

        with patch.dict(
            os.environ,
            {
                "AI_PROVIDER": "invalid"
            },
            clear=True
        ):

            with self.assertRaises(
                AIConfigurationError
            ):

                load_ai_config()

    def test_invalid_model_identifier_rejected(self):

        with patch.dict(
            os.environ,
            {
                "AI_MODEL": "../invalid"
            },
            clear=True
        ):

            with self.assertRaises(
                AIConfigurationError
            ):

                load_ai_config()

    def test_invalid_numeric_limits_rejected(self):

        for name, value in (

            (
                "AI_REQUEST_TIMEOUT_SECONDS",
                "0"
            ),

            (
                "AI_MAX_OUTPUT_TOKENS",
                "invalid"
            ),

            (
                "AI_MAX_TOOL_ROUNDS",
                "999"
            )
        ):

            with self.subTest(name=name):

                with patch.dict(
                    os.environ,
                    {name: value},
                    clear=True
                ):

                    with self.assertRaises(
                        AIConfigurationError
                    ):

                        load_ai_config()

    def test_invalid_key_whitespace_rejected(self):

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "invalid key"
            },
            clear=True
        ):

            with self.assertRaises(
                AIConfigurationError
            ):

                load_ai_config()


if __name__ == "__main__":

    unittest.main(verbosity=2)
