"""校园寻物通启动入口。

用法::

    python main.py --check-only     # 只做环境检查
    python main.py                  # 启动已选择的 UI 框架

默认启动 PySide6 桌面界面；使用 ``--check-only`` 可只检查环境，不打开界面。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import load_config
from app.core.exceptions import AppError
from app.core.logger import get_logger, setup_logging, shutdown_logging
from app.core.startup import CheckResult, StartupChecker
from app.ui.ui_factory import create_ui_adapter


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校园寻物通 - 本地图文匹配的失物招领系统")
    parser.add_argument("--demo", action="store_true", help="在临时目录演示桌面账号和权限")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="配置文件路径（默认读取项目根目录的 config.json）",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="仅执行启动检查，不启动界面",
    )
    parser.add_argument(
        "--require-model",
        action="store_true",
        help="要求本地模型权重与 AI 依赖必须可用",
    )
    parser.add_argument(
        "--ui-framework",
        choices=("streamlit", "pyside6"),
        default=None,
        help="临时覆盖配置中的 ui.framework",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.demo:
        with TemporaryDirectory(prefix="campus-demo-") as directory:
            return _run(args, directory)
    return _run(args)


def _run(args: argparse.Namespace, demo_dir: str | None = None) -> int:
    try:
        env = None
        if demo_dir:
            env = {
                "CAMPUS_LOST_FOUND_DATA_DIR": demo_dir,
                "CAMPUS_LOST_FOUND_MODEL_DIR": str(Path(demo_dir) / "models"),
            }
        config = load_config(args.config, env=env)
        paths = config.resolved_paths()
        paths.ensure_directories()
        setup_logging(config.logging, paths.logs_dir)
        logger = get_logger(__name__)
        logger.info(
            "启动 %s v%s（%s）",
            config.meta.name,
            config.meta.version,
            config.meta.environment,
        )

        checker = StartupChecker(config, paths)
        results = checker.run(require_model=args.require_model)
        _print_checks(results)
        if checker.has_errors(results):
            logger.error("启动检查未通过，请根据上方提示修复环境")
            return 1
        if args.check_only:
            logger.info("环境检查通过")
            return 0

        if demo_dir:
            from app.ui.adapters.pyside_adapter import PySide6Adapter

            return PySide6Adapter(config).run(demo=True)
        adapter = create_ui_adapter(config, framework=args.ui_framework)
        try:
            return adapter.run()
        except NotImplementedError as exc:
            logger.error("界面尚未实现：%s", exc)
            return 3
    except KeyboardInterrupt:
        print("已取消", file=sys.stderr)
        return 130
    except AppError as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        return 2
    finally:
        shutdown_logging()


def _print_checks(results: Sequence[CheckResult]) -> None:
    labels = {"ok": "[OK]  ", "warning": "[WARN]", "error": "[ERR] "}
    for result in results:
        print(f"{labels.get(result.status, '[?]   ')} {result.name}：{result.detail}")


if __name__ == "__main__":
    raise SystemExit(main())
