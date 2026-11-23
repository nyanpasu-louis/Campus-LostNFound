"""输入校验工具。

本模块只包含与业务无关的通用校验函数，供各层复用。真正的权限与状态判断
必须放在业务服务层完成。
"""

from __future__ import annotations

import re

from app.core.exceptions import ValidationError

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,32}$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_DISPLAY_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 2000
MAX_FIELD_LENGTH = 64


def normalize_whitespace(value: str) -> str:
    """把任意空白折叠为单个空格并去除首尾空白。"""
    return " ".join(value.split())


def validate_username(value: str) -> str:
    """校验用户名：3-32 位字母、数字或下划线。"""
    if not isinstance(value, str):
        raise ValidationError("用户名必须是字符串", details={"field": "username"})
    username = value.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValidationError(
            "用户名需为 3-32 位字母、数字或下划线",
            details={"field": "username"},
        )
    return username


def validate_password(value: str) -> str:
    """校验密码长度；密码本身不做空白折叠。"""
    if not isinstance(value, str):
        raise ValidationError("密码必须是字符串", details={"field": "password"})
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"密码长度不能少于 {MIN_PASSWORD_LENGTH} 位",
            details={"field": "password"},
        )
    if len(value) > MAX_PASSWORD_LENGTH:
        raise ValidationError(
            f"密码长度不能超过 {MAX_PASSWORD_LENGTH} 位",
            details={"field": "password"},
        )
    if not value.strip():
        raise ValidationError("密码不能全部为空白字符", details={"field": "password"})
    return value


def validate_display_name(value: str) -> str:
    """校验展示名称。"""
    if not isinstance(value, str):
        raise ValidationError("昵称必须是字符串", details={"field": "display_name"})
    name = normalize_whitespace(value)
    if not name:
        raise ValidationError("昵称不能为空", details={"field": "display_name"})
    if len(name) > MAX_DISPLAY_NAME_LENGTH:
        raise ValidationError(
            f"昵称不能超过 {MAX_DISPLAY_NAME_LENGTH} 个字符",
            details={"field": "display_name"},
        )
    return name


def validate_description(
    value: str,
    *,
    field: str = "description",
    max_length: int = MAX_DESCRIPTION_LENGTH,
    allow_empty: bool = False,
) -> str:
    """校验物品描述等长文本。

    原始描述只做首尾去空白，保留用户输入的换行与措辞。
    """
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串", details={"field": field})
    text = value.strip()
    if not text and not allow_empty:
        raise ValidationError(f"{field} 不能为空", details={"field": field})
    if len(text) > max_length:
        raise ValidationError(
            f"{field} 不能超过 {max_length} 个字符",
            details={"field": field},
        )
    return text


def validate_optional_text(
    value: str | None,
    *,
    field: str,
    max_length: int = MAX_FIELD_LENGTH,
) -> str | None:
    """校验可选短文本；空白字符串归一化为 ``None``。"""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串", details={"field": field})
    text = normalize_whitespace(value)
    if not text:
        return None
    if len(text) > max_length:
        raise ValidationError(
            f"{field} 不能超过 {max_length} 个字符",
            details={"field": field},
        )
    return text


__all__ = [
    "MAX_DESCRIPTION_LENGTH",
    "MAX_DISPLAY_NAME_LENGTH",
    "MAX_FIELD_LENGTH",
    "MAX_PASSWORD_LENGTH",
    "MIN_PASSWORD_LENGTH",
    "USERNAME_PATTERN",
    "normalize_whitespace",
    "validate_description",
    "validate_display_name",
    "validate_optional_text",
    "validate_password",
    "validate_username",
]
