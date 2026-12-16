"""How a tool is described to the model, and how a call that does not follow the description is rejected."""

from collections.abc import Mapping
from typing import Any, cast

from anthropic.types import ToolParam


class ToolError(Exception):
    """A call the model can correct. The message says how."""


def define(name: str, description: str, properties: dict[str, Any]) -> ToolParam:
    """Describe a tool. Every argument is required, even if it is null.

    Strict mode writes the arguments in order. When they were optional, a model that started with the period could no
    longer add the person, and repeated the same call without it.
    """
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


def check_arguments(tool: ToolParam, arguments: Mapping[str, Any]) -> None:
    """Reject a call that does not follow the tool's definition, which strict mode makes rare but not impossible.

    Args:
        tool (ToolParam): The tool, from `define`.
        arguments (Mapping[str, Any]): What the model sent.

    Raises:
        ToolError: If an argument is missing, unknown, null when it cannot be, or not one of the values allowed.
    """
    properties = cast(dict[str, Any], tool["input_schema"]["properties"])
    if arguments.keys() != properties.keys():
        raise ToolError(f"{tool['name']} takes exactly these arguments: {', '.join(properties)}.")
    for argument, definition in properties.items():
        if "enum" in definition and arguments[argument] not in definition["enum"]:
            raise ToolError(f"{argument} must be one of: {', '.join(definition['enum'])}.")
        if arguments[argument] is None:
            if "null" not in definition["type"]:
                raise ToolError(f"{argument} cannot be null.")
        elif not isinstance(arguments[argument], str):
            raise ToolError(f"{argument} must be a text.")
