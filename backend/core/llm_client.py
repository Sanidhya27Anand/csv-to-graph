"""
LLM API Client.
Wraps the HuggingFace-hosted DeepSeek-V3 model using OpenAI-compatible API format.
Used for both TTL ontology generation (small prompts) and Cypher query generation (large prompts).
"""

import logging
import time
from typing import Any, Dict, List, Optional

import requests

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class LLMClient:
    """Client for DeepSeek-V3 via HuggingFace OpenAI-compatible endpoint."""

    def __init__(
        self,
        api_url: Optional[str] = None,
        api_token: Optional[str] = None,
        model_id: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self.api_url = api_url or config.MODEL_1_URL
        self.api_token = api_token or config.HF_API_TOKEN
        self.model_id = model_id or config.MODEL_1_ID
        self.model_name = model_name or config.MODEL_1_NAME

        if not self.api_url or not self.api_token:
            logger.warning("LLM API URL or token not configured. LLM calls will fail.")

    # ------------------------------------------------------------------
    # Core API call
    # ------------------------------------------------------------------

    def chat_completion(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 4096,
        stop: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Send a chat completion request to the LLM.

        Args:
            messages: List of {role, content} dicts.
            temperature: Sampling temperature (lower = more deterministic).
            max_tokens: Maximum response tokens.
            stop: Optional stop sequences.

        Returns:
            Full API response dict.
        """
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.model_id,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if stop:
            payload["stop"] = stop

        logger.info("Sending request to %s (model: %s)", self.api_url, self.model_id)
        start_time = time.time()

        try:
            response = requests.post(
                self.api_url,
                headers=headers,
                json=payload,
                timeout=120,
            )
            elapsed = time.time() - start_time
            logger.info("LLM response received in %.2fs (status %d)", elapsed, response.status_code)

            response.raise_for_status()
            return response.json()

        except requests.exceptions.Timeout:
            logger.error("LLM request timed out after 120s")
            raise
        except requests.exceptions.HTTPError as e:
            logger.error("LLM API error: %s - %s", e, response.text if response else "")
            raise
        except requests.exceptions.ConnectionError:
            logger.error("Cannot connect to LLM API at %s", self.api_url)
            raise

    # ------------------------------------------------------------------
    # Convenience methods
    # ------------------------------------------------------------------

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> str:
        """
        Send a system+user prompt and return the assistant's text response.

        Args:
            system_prompt: System instruction.
            user_prompt: User message.
            temperature: Sampling temperature.
            max_tokens: Max response length.

        Returns:
            The assistant's text response.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        result = self.chat_completion(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        # Extract text from OpenAI-compatible response
        try:
            return result["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            logger.error("Unexpected LLM response structure: %s", result)
            raise ValueError(f"Failed to parse LLM response: {e}") from e

    def generate_cypher(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a Cypher query. Uses low temperature for precision."""
        return self.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.1,
            max_tokens=2048,
        )

    def generate_ttl(self, system_prompt: str, user_prompt: str) -> str:
        """Generate TTL ontology content. Uses low temperature for correctness."""
        return self.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.2,
            max_tokens=4096,
        )

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    def health_check(self) -> Dict[str, Any]:
        """Check LLM API availability."""
        try:
            # Send a minimal request
            result = self.generate(
                system_prompt="You are a test assistant.",
                user_prompt="Reply with only the word: OK",
                temperature=0.0,
                max_tokens=10,
            )
            return {
                "status": "ACTIVE",
                "model": self.model_name,
                "model_id": self.model_id,
                "test_response": result.strip(),
            }
        except Exception as e:
            return {
                "status": "DOWN",
                "model": self.model_name,
                "error": str(e),
            }
