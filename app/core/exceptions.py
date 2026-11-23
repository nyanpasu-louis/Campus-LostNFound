"""项目统一异常定义。

约定：
- 所有可预期的业务或基础设施错误都继承 :class:`AppError`；
- 业务服务层负责把具体异常转换为用户可读的信息；
- 不要在业务代码中直接抛出裸 ``Exception`` 表达业务错误。
"""

from __future__ import annotations

from typing import Any, ClassVar


class AppError(Exception):
    """所有项目自定义异常的基类。"""

    code: ClassVar[str] = "app_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = details or {}

    def to_dict(self) -> dict[str, Any]:
        """转换为可记录或可展示的字典。"""
        return {"code": self.code, "message": self.message, "details": self.details}


class ConfigError(AppError):
    """配置文件缺失、格式错误或字段校验失败。"""

    code = "config_error"


class ValidationError(AppError):
    """输入数据不满足业务规则。"""

    code = "validation_error"


class AuthenticationError(AppError):
    """未登录、凭据错误或会话失效。"""

    code = "authentication_error"


class PermissionDeniedError(AppError):
    """已登录用户不具备执行该操作的权限。"""

    code = "permission_denied"


class NotFoundError(AppError):
    """请求的记录不存在。"""

    code = "not_found"


class ConflictError(AppError):
    """状态冲突，例如重复用户名或非法状态流转。"""

    code = "conflict"


class ClaimStateError(ConflictError):
    """认领申请状态不允许当前操作。"""

    code = "claim_state_error"


class StorageError(AppError):
    """数据库或文件存储层错误。"""

    code = "storage_error"


class FileStorageError(StorageError):
    """图片或导出文件的读写、校验失败。"""

    code = "file_storage_error"


class ModelNotAvailableError(AppError):
    """本地模型权重缺失或模型无法加载。"""

    code = "model_not_available"


class FeatureExtractionError(AppError):
    """图片或文本特征提取失败。"""

    code = "feature_extraction_error"


class LLMUnavailableError(AppError):
    """LLM API 未配置、不可达或被主动禁用。"""

    code = "llm_unavailable"


class LLMResponseError(AppError):
    """LLM 返回内容无法解析或不满足字段约束。"""

    code = "llm_response_error"


class StartupCheckError(AppError):
    """启动环境检查失败。"""

    code = "startup_check_error"


class NotSupportedError(AppError):
    """当前阶段尚未实现的功能。"""

    code = "not_supported"
