from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal


SQLITE_MAX_INTEGER = 9_223_372_036_854_775_807
SettingValue = str | bool
SettingValueKind = Literal["string", "boolean"]


class UnsupportedSettingKeyError(ValueError):
    """Raised when a key is outside the synchronized settings whitelist."""


class InvalidSettingValueError(ValueError):
    """Raised when a setting value violates its per-key contract."""


class InvalidSettingValueTypeError(InvalidSettingValueError):
    """Raised when a value has the wrong strict JSON type for its key."""


class InvalidStoredSettingError(ValueError):
    """Raised when persisted setting data cannot be trusted."""


@dataclass(frozen=True)
class SettingDefinition:
    key: str
    default: SettingValue
    value_kind: SettingValueKind
    allowed_values: tuple[str, ...] | None = None
    max_length: int | None = None
    strip: bool = False


SETTING_DEFINITIONS = (
    SettingDefinition(
        key="remark",
        default="",
        value_kind="string",
        max_length=64,
        strip=True,
    ),
    SettingDefinition(
        key="backgroundId",
        default="default",
        value_kind="string",
        allowed_values=("default", "linen", "paper", "warm"),
    ),
    SettingDefinition(
        key="nudgeSuffix",
        default="",
        value_kind="string",
        max_length=64,
        strip=True,
    ),
    SettingDefinition(
        key="muted",
        default=False,
        value_kind="boolean",
    ),
    SettingDefinition(
        key="aiStatus",
        default="在家",
        value_kind="string",
        allowed_values=(
            "在家",
            "出门",
            "忙碌",
            "睡觉",
            "看书",
            "听歌",
            "运动",
            "发呆",
            "心情不错",
            "有点烦",
            "想你",
            "勿扰",
        ),
    ),
    SettingDefinition(
        key="userStatus",
        default="在家",
        value_kind="string",
        allowed_values=(
            "在家",
            "忙碌",
            "休息中",
            "想安静",
            "心情不错",
            "自定义",
        ),
    ),
    SettingDefinition(
        key="userCustomStatus",
        default="",
        value_kind="string",
        max_length=64,
        strip=True,
    ),
)
SETTING_KEYS = tuple(definition.key for definition in SETTING_DEFINITIONS)
SETTING_DEFINITION_BY_KEY = MappingProxyType(
    {definition.key: definition for definition in SETTING_DEFINITIONS}
)


def setting_definition(key: str) -> SettingDefinition:
    try:
        return SETTING_DEFINITION_BY_KEY[key]
    except KeyError as error:
        raise UnsupportedSettingKeyError("Setting key is not supported.") from error


def default_setting_value(key: str) -> SettingValue:
    return setting_definition(key).default


def _contains_disallowed_single_line_character(value: str) -> bool:
    return any(
        unicodedata.category(character) in {"Cc", "Zl", "Zp"}
        for character in value
    )


def normalize_setting_value(key: str, value: object) -> SettingValue:
    definition = setting_definition(key)
    if definition.value_kind == "boolean":
        if type(value) is not bool:
            raise InvalidSettingValueTypeError(
                "Setting value must be a boolean."
            )
        return value

    if type(value) is not str:
        raise InvalidSettingValueTypeError("Setting value must be a string.")
    if _contains_disallowed_single_line_character(value):
        raise InvalidSettingValueError(
            "Setting value contains a control or line-separator character."
        )

    normalized = value.strip() if definition.strip else value
    if (
        definition.max_length is not None
        and len(normalized) > definition.max_length
    ):
        raise InvalidSettingValueError("Setting value is too long.")
    if (
        definition.allowed_values is not None
        and normalized not in definition.allowed_values
    ):
        raise InvalidSettingValueError("Setting value is outside the allowed values.")
    return normalized


def serialize_setting_value(key: str, value: object) -> str:
    normalized = normalize_setting_value(key, value)
    return json.dumps(
        normalized,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def parse_stored_setting_value(key: str, value_json: object) -> SettingValue:
    if type(value_json) is not str:
        raise InvalidStoredSettingError("Stored setting JSON is not text.")
    try:
        parsed = json.loads(value_json)
    except (TypeError, ValueError) as error:
        raise InvalidStoredSettingError("Stored setting JSON is invalid.") from error
    try:
        normalized = normalize_setting_value(key, parsed)
    except (UnsupportedSettingKeyError, InvalidSettingValueError) as error:
        raise InvalidStoredSettingError("Stored setting value is invalid.") from error
    if type(normalized) is not type(parsed) or normalized != parsed:
        raise InvalidStoredSettingError("Stored setting value is not normalized.")
    return normalized
