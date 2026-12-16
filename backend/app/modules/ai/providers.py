"""The one place that talks to a model. Everything else sees `Provider`."""

import base64
from dataclasses import dataclass
from typing import Any, Protocol, cast

from pydantic import BaseModel

from app.core.config import get_settings

TIMEOUT_SECONDS = 60.0


@dataclass
class File:
    content_type: str
    data: bytes


@dataclass
class Reply:
    answer: BaseModel
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ProviderError(Exception):
    """The model gave nothing usable. `code` is safe to store and show; it never carries patient text."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Provider(Protocol):
    model: str

    def ask(self, instructions: str, text: str, file: File | None, shape: type[BaseModel]) -> Reply: ...


def _file_part(file: File) -> dict[str, Any]:
    url = f"data:{file.content_type};base64,{base64.b64encode(file.data).decode()}"
    if file.content_type == "application/pdf":
        return {"type": "input_file", "filename": "report.pdf", "file_data": url}
    return {"type": "input_image", "image_url": url}


class OpenAIProvider:
    def __init__(self, api_key: str, model: str, client: Any = None):
        from openai import OpenAI

        self.model = model
        self.client = client or OpenAI(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=1)

    def ask(self, instructions: str, text: str, file: File | None, shape: type[BaseModel]) -> Reply:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            OpenAIError,
            RateLimitError,
        )

        content: list[dict[str, Any]] = [{"type": "input_text", "text": text}]
        if file is not None:
            content.append(_file_part(file))
        try:
            response = self.client.responses.parse(
                model=self.model,
                instructions=instructions,
                input=cast(Any, [{"role": "user", "content": content}]),
                text_format=shape,
                store=False,
            )
        except APITimeoutError as e:
            raise ProviderError("timeout") from e
        except APIConnectionError as e:
            raise ProviderError("unreachable") from e
        except AuthenticationError as e:
            raise ProviderError("bad_api_key") from e
        except RateLimitError as e:
            raise ProviderError("rate_limited") from e
        except OpenAIError as e:  # any other failure from the SDK
            raise ProviderError("provider_error") from e
        except ValueError as e:  # the answer did not fit the shape, e.g. cut off
            raise ProviderError("unusable_answer") from e
        if response.status != "completed" or response.output_parsed is None:
            raise ProviderError("unusable_answer")  # includes refusals
        usage = response.usage
        return Reply(
            answer=response.output_parsed,
            model=response.model,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
        )


def get_provider() -> Provider | None:
    """None when no key is configured: AI is then unavailable and nothing else is affected."""
    s = get_settings()
    return OpenAIProvider(s.openai_api_key, s.openai_model) if s.openai_api_key else None
