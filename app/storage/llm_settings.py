"""Windows 当前用户的桌面 LLM 设置。密钥、接口和模型一起加密，独立于数据库备份。"""

import ctypes
import json
import sys
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from app.core.config import AppConfig, LLMConfig, get_llm_api_key, validate_llm_config
from app.core.exceptions import ConfigError, ValidationError
from app.integrations.llm_client import DisabledLLMClient, LLMClient, OpenAICompatibleLLMClient


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _protect(data: bytes, *, decrypt: bool = False) -> bytes:
    """使用当前 Windows 用户的 DPAPI，禁止弹出系统交互窗口。"""
    if sys.platform != "win32":
        raise ConfigError("桌面密钥存储需要 Windows，其他系统请使用环境变量。")
    api = ctypes.WinDLL("crypt32", use_last_error=True)
    func = api.CryptUnprotectData if decrypt else api.CryptProtectData
    buf = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buf))
    result = _Blob()
    if not func(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


@dataclass(frozen=True)
class DesktopLLM:
    settings: LLMConfig
    key: str = field(default="", repr=False)
    uses_env: bool = False
    unreadable: bool = False

    def client(self) -> LLMClient:
        if self.settings.is_remote_ready and self.key:
            return OpenAICompatibleLLMClient(self.settings, api_key=self.key)
        return DisabledLLMClient()


def _path(config: AppConfig) -> Path:
    return config.resolved_paths().data_dir / "desktop-llm.bin"


def _validate_url(url: str) -> None:
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.port != 0
            and parsed.username is None
            and not parsed.query
            and not parsed.fragment
            and not any(c.isspace() or c == chr(92) for c in url)
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValidationError("请填写 HTTPS 接口地址，不能包含账号、查询参数或片段。")


def read_desktop_llm(config: AppConfig) -> DesktopLLM:
    """无桌面覆盖时沿用文件和环境变量，解密失败时仅使用本地规则。"""
    try:
        protected = _path(config).read_bytes()
    except FileNotFoundError:
        return DesktopLLM(config.llm, get_llm_api_key(config) or "", uses_env=True)
    except OSError:
        return DesktopLLM(replace(config.llm, enabled=False), unreadable=True)
    try:
        data = json.loads(_protect(protected, decrypt=True))
        validate_llm_config(data["settings"])
        settings = LLMConfig(**data["settings"])
        if settings.base_url:
            _validate_url(settings.base_url)
        uses_env = data["uses_env"]
        key = data["key"]
        if uses_env and settings.base_url == config.llm.base_url.strip().rstrip("/"):
            key = get_llm_api_key(config) or ""
        return DesktopLLM(settings, key, uses_env)
    except (OSError, ConfigError, ValidationError, KeyError, TypeError, ValueError):
        return DesktopLLM(replace(config.llm, enabled=False), unreadable=True)


def prepare_llm(config: AppConfig, settings: LLMConfig, key: str, *, clear: bool) -> DesktopLLM:
    settings = replace(
        settings,
        base_url=settings.base_url.strip().rstrip("/"),
        model=settings.model.strip(),
        api_key_env=config.llm.api_key_env,
        provider="openai-compatible",
    )
    validate_llm_config(asdict(settings))
    if settings.base_url:
        _validate_url(settings.base_url)
    old = read_desktop_llm(config)
    key = key.strip()
    uses_env = False
    if clear:
        key = ""
    elif not key and old.settings.base_url.strip().rstrip("/") == settings.base_url:
        key, uses_env = old.key, old.uses_env
    if key and (
        not settings.base_url
        or not key.isascii()
        or not key.isprintable()
        or any(c.isspace() for c in key)
    ):
        raise ValidationError("请填写接口地址和有效的 API Key，不要包含空格或 Bearer 前缀。")
    if settings.enabled and not key:
        raise ValidationError("启用云端需要 API Key。更换接口请重新输入，清除密钥请先禁用云端。")
    return DesktopLLM(settings, key, uses_env)


def write_desktop_llm(config: AppConfig, profile: DesktopLLM) -> None:
    path = _path(config)
    data = {
        "settings": asdict(profile.settings),
        "uses_env": profile.uses_env,
        "key": "" if profile.uses_env else profile.key,
    }
    temporary = None
    try:
        encrypted = _protect(json.dumps(data).encode("utf-8"))
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encrypted)
        temporary.replace(path)
    except OSError as exc:
        raise ConfigError("无法加密或保存云端设置，请检查 Windows 账户及数据目录权限。") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
