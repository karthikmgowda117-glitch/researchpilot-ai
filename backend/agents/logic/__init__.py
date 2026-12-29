"""Shared structured-JSON parsing and single-repair-retry helpers for logic agents."""
import json
import re
from typing import Any, Callable, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def extract_json_payload(raw: str) -> Any:
    """Extract and decode JSON object/array from an LLM response string."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Empty response from LLM; expected JSON.")

    text = raw.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    obj_start = text.find("{")
    obj_end = text.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        try:
            return json.loads(text[obj_start : obj_end + 1])
        except json.JSONDecodeError:
            pass

    arr_start = text.find("[")
    arr_end = text.rfind("]")
    if arr_start != -1 and arr_end > arr_start:
        return json.loads(text[arr_start : arr_end + 1])

    raise ValueError(f"Response did not contain valid JSON: {text[:200]!r}")


def _build_repair_prompt(
    original_prompt: str,
    bad_response: str,
    error: Exception,
    schema_cls: Type[BaseModel],
) -> str:
    schema_json = json.dumps(schema_cls.model_json_schema(), indent=2)
    return (
        f"{original_prompt}\n\n"
        "Your previous response failed JSON/schema validation.\n"
        f"Validation error: {error}\n"
        f"Previous invalid response:\n{bad_response}\n\n"
        "Return ONLY a single valid JSON object matching this JSON Schema (no markdown fences, no prose):\n"
        f"{schema_json}"
    )


def _validate_attempt(
    raw_response: str,
    schema_cls: Type[T],
    post_validator: Optional[Callable[[T, bool], T]],
    is_retry: bool,
) -> T:
    payload = extract_json_payload(raw_response)
    parsed = schema_cls.model_validate(payload)
    if post_validator is not None:
        parsed = post_validator(parsed, is_retry)
    return parsed


def generate_validated_json(
    llm: Any,
    prompt: str,
    system_message: str,
    schema_cls: Type[T],
    *,
    model: Optional[str] = None,
    max_tokens: Optional[int] = None,
    post_validator: Optional[Callable[[T, bool], T]] = None,
) -> T:
    """Synchronous LLM call with Pydantic validation and 1 repair retry."""
    raw = llm.generate(prompt, system_message=system_message, model=model, max_tokens=max_tokens)
    try:
        return _validate_attempt(raw, schema_cls, post_validator, is_retry=False)
    except (ValueError, ValidationError, json.JSONDecodeError) as first_err:
        repair_prompt = _build_repair_prompt(prompt, str(raw), first_err, schema_cls)
        repaired_raw = llm.generate(
            repair_prompt, system_message=system_message, model=model, max_tokens=max_tokens
        )
        return _validate_attempt(repaired_raw, schema_cls, post_validator, is_retry=True)


async def agenerate_validated_json(
    llm: Any,
    prompt: str,
    system_message: str,
    schema_cls: Type[T],
    *,
    model: Optional[str] = None,
    max_tokens: Optional[int] = None,
    post_validator: Optional[Callable[[T, bool], T]] = None,
) -> T:
    """Async LLM call with Pydantic validation and 1 repair retry."""
    raw = await llm.agenerate(
        prompt, system_message=system_message, model=model, max_tokens=max_tokens
    )
    try:
        return _validate_attempt(raw, schema_cls, post_validator, is_retry=False)
    except (ValueError, ValidationError, json.JSONDecodeError) as first_err:
        repair_prompt = _build_repair_prompt(prompt, str(raw), first_err, schema_cls)
        repaired_raw = await llm.agenerate(
            repair_prompt, system_message=system_message, model=model, max_tokens=max_tokens
        )
        return _validate_attempt(repaired_raw, schema_cls, post_validator, is_retry=True)
