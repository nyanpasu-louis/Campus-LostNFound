"""开发环境检查脚本。

输出 Python、操作系统、配置、运行时目录、数据库、模型与可选依赖状态。
退出码：0 表示无致命问题；1 表示存在致命问题。

用法::

    python scripts/check_environment.py
"""

from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import load_config  # noqa: E402
from app.core.exceptions import AppError  # noqa: E402
from app.core.startup import StartupChecker  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查校园寻物通开发环境")
    parser.add_argument("--config", type=Path, default=None, help="配置文件路径")
    parser.add_argument("--require-model", action="store_true", help="要求模型与 AI 依赖必须可用")
    args = parser.parse_args(argv)

    print("=== 运行环境 ===")
    print(f"Python      : {sys.version.split()[0]} ({sys.executable})")
    print(f"操作系统    : {platform.platform()}")
    print(f"项目根目录  : {PROJECT_ROOT}")

    try:
        config = load_config(args.config)
    except AppError as exc:
        print(f"\n[ERR] 配置加载失败：{exc}", file=sys.stderr)
        return 1

    print(f"应用        : {config.meta.name} v{config.meta.version} ({config.meta.environment})")
    print(f"UI 框架     : {config.ui.framework}")
    print(f"LLM 辅助    : {'启用' if config.llm.enabled else '未启用（离线模式）'}")
    print(f"权重目录    : {config.resolved_model_dir(PROJECT_ROOT)}")

    paths = config.resolved_paths(PROJECT_ROOT)
    checker = StartupChecker(config, paths)
    results = checker.run(require_model=args.require_model)

    print("\n=== 检查结果 ===")
    labels = {"ok": "[OK]  ", "warning": "[WARN]", "error": "[ERR] "}
    for result in results:
        print(f"{labels.get(result.status, '[?]   ')} {result.name}：{result.detail}")

    if checker.has_errors(results):
        print("\n存在致命问题，请修复后重试。")
        return 1
    print("\n环境检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
