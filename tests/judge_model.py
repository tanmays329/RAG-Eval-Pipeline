"""
Constructs the DeepEval judge model explicitly in code.

`deepeval set-ollama` / `deepeval set-local-model` (CLI-persisted config) and
LOCAL_MODEL_NAME (env var) both proved unreliable across DeepEval
versions/platforms in practice -- metrics instantiated with no explicit
`model=` kwarg would sometimes fail with "LocalModel is missing a required
parameter" even with the CLI config set and the env vars present. Passing an
OllamaModel instance directly to every metric sidesteps that resolution
chain entirely and is the officially documented, most robust approach.

See: https://deepeval.com/integrations/models/ollama

Both local dev and CI use the exact same local-pass-through pattern (hit
localhost:11434 with a "-cloud" suffixed model): Ollama's CLI/server
automatically picks up an OLLAMA_API_KEY env var for cloud authentication
on every command, including `ollama serve` -- so CI just needs that env var
set before starting the server (see .github/workflows/eval.yml), with no
separate "call ollama.com directly" code path needed.

RobustOllamaModel additionally works around two real compatibility issues
with gpt-oss:20b-cloud's structured JSON output:

1. It sometimes wraps the JSON in ```json markdown fences even though
   DeepEval requests raw JSON via a schema constraint -- _strip_code_fences
   handles this.
2. It sometimes emits invalid backslash escapes inside the JSON string
   values (e.g. from markdown like `` `limit` `` in its own reasoning
   text), which breaks strict JSON parsing with a pydantic ValidationError
   even after fences are stripped -- _repair_invalid_escapes handles this
   as a fallback, only attempted if the first parse fails.
"""

import os
import re
from typing import Optional, Tuple, Type, Union

from deepeval.models import OllamaModel
from pydantic import BaseModel, ValidationError

try:
    from deepeval.models.llms.ollama_model import retry_ollama
except ImportError:  # pragma: no cover -- fall back to no-op if path changes
    def retry_ollama(func):
        return func

_JUDGE_MODEL_NAME = os.getenv("JUDGE_MODEL_NAME", "gpt-oss:20b-cloud")
_OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")

_LEADING_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*")
_TRAILING_FENCE_RE = re.compile(r"\s*```\s*$")
# Any backslash NOT followed by a valid JSON escape character (", \, /, b,
# f, n, r, t, u) is invalid inside a JSON string and breaks strict parsing.
_INVALID_ESCAPE_RE = re.compile(r'\\(?!["\\/bfnrtu])')


def _strip_code_fences(text: str) -> str:
    """Strip a leading/trailing ```json ... ``` wrapper if present."""
    text = text.strip()
    text = _LEADING_FENCE_RE.sub("", text)
    text = _TRAILING_FENCE_RE.sub("", text)
    return text.strip()


def _repair_invalid_escapes(text: str) -> str:
    """Escape stray backslashes that aren't valid JSON escape sequences,
    e.g. a literal backslash the model left in from markdown formatting
    inside its own reasoning text."""
    return _INVALID_ESCAPE_RE.sub(r"\\\\", text)


def _parse_with_repair(content: str, schema: Type[BaseModel]) -> BaseModel:
    """Try strict parsing first; if that fails, attempt one repair pass for
    invalid escapes before giving up and re-raising the original error."""
    try:
        return schema.model_validate_json(content)
    except ValidationError:
        try:
            return schema.model_validate_json(_repair_invalid_escapes(content))
        except ValidationError:
            raise  # repair didn't help -- surface the real parsing failure


class RobustOllamaModel(OllamaModel):
    """OllamaModel with defensive JSON cleanup before schema validation.
    Only overrides the plain-text-prompt path (DeepEval's own metrics never
    send multimodal content), keeping everything else -- retries, model
    loading, generation kwargs -- identical to the parent.
    """

    @retry_ollama
    async def a_generate(
        self, prompt: str, schema: Optional[Type[BaseModel]] = None
    ) -> Tuple[Union[str, BaseModel], float]:
        chat_model = self.load_model(async_mode=True)
        response = await chat_model.chat(
            model=self.name,
            messages=[{"role": "user", "content": prompt}],
            format=schema.model_json_schema() if schema else None,
            options={"temperature": self.temperature, **self.generation_kwargs},
        )
        content = _strip_code_fences(response.message.content)
        if schema:
            return _parse_with_repair(content, schema), 0
        return content, 0

    @retry_ollama
    def generate(
        self, prompt: str, schema: Optional[Type[BaseModel]] = None
    ) -> Tuple[Union[str, BaseModel], float]:
        chat_model = self.load_model(async_mode=False)
        response = chat_model.chat(
            model=self.name,
            messages=[{"role": "user", "content": prompt}],
            format=schema.model_json_schema() if schema else None,
            options={"temperature": self.temperature, **self.generation_kwargs},
        )
        content = _strip_code_fences(response.message.content)
        if schema:
            return _parse_with_repair(content, schema), 0
        return content, 0


def get_judge_model() -> RobustOllamaModel:
    """Returns a configured DeepEval judge model, routed through the local
    Ollama server (which proxies "-cloud" models to Ollama Cloud once
    authenticated, either via `ollama signin` or OLLAMA_API_KEY)."""
    return RobustOllamaModel(
        model=_JUDGE_MODEL_NAME,
        base_url=_OLLAMA_HOST,
        temperature=0,
    )
