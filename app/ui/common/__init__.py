"""UI 公共契约：页面标识与标题。

页面枚举由所有适配器共享，避免不同开发者各自定义互不兼容的页面名称。
"""

from __future__ import annotations

from enum import StrEnum


class Page(StrEnum):
    """应用页面。"""

    LOGIN = "login"
    REGISTER = "register"
    PLAZA = "plaza"
    PUBLISH_LOST = "publish_lost"
    PUBLISH_FOUND = "publish_found"
    MATCH_RESULTS = "match_results"
    MY_RECORDS = "my_records"
    ADMIN = "admin"


PAGE_TITLES: dict[Page, str] = {
    Page.LOGIN: "登录",
    Page.REGISTER: "注册",
    Page.PLAZA: "信息广场",
    Page.PUBLISH_LOST: "发布寻物信息",
    Page.PUBLISH_FOUND: "发布招领信息",
    Page.MATCH_RESULTS: "智能匹配结果",
    Page.MY_RECORDS: "我的记录",
    Page.ADMIN: "管理员后台",
}

MAIN_NAVIGATION: tuple[Page, ...] = (
    Page.PLAZA,
    Page.PUBLISH_LOST,
    Page.PUBLISH_FOUND,
    Page.MATCH_RESULTS,
    Page.MY_RECORDS,
)


__all__ = ["MAIN_NAVIGATION", "PAGE_TITLES", "Page"]
