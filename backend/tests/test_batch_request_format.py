"""format_batch_request: structured output for models with and without forced tool use."""
from pydantic import BaseModel, Field

from lib.batch import format_batch_request
from lib.llm import NO_FORCED_TOOL_MODELS


class Finding(BaseModel):
    severity: int = Field(ge=1, le=10)
    note: str


class Output(BaseModel):
    findings: list[Finding] = []


def _params(model):
    return format_batch_request(
        "id-1", "Analyze this.", response_format=Output, model=model,
        system="sys", user_cached_prefix="shared",
    )["params"]


def test_forced_tool_models_keep_the_old_request():
    params = _params("claude-sonnet-4-6")
    assert params["tool_choice"] == {"type": "tool", "name": "Output"}
    assert "thinking" not in params
    assert "strict" not in params["tools"][0]
    assert params["messages"][0]["content"][1]["text"] == "Analyze this."


def test_models_without_forced_tool_use_get_a_strict_tool():
    model = next(iter(NO_FORCED_TOOL_MODELS))
    params = _params(model)
    tool = params["tools"][0]
    assert params["tool_choice"] == {"type": "auto"}
    assert params["thinking"] == {"type": "between_tools"}
    assert tool["strict"] is True
    # strict mode rejects numeric bounds; they move into the description
    severity = tool["input_schema"]["$defs"]["Finding"]["properties"]["severity"]
    assert "minimum" not in severity and "maximum" not in severity
    assert "Output tool" in params["messages"][0]["content"][1]["text"]
    # strict mode lets the model skip optional fields, so every field is required
    assert tool["input_schema"]["required"] == ["findings"]
    assert tool["input_schema"]["$defs"]["Finding"]["required"] == ["severity", "note"]
