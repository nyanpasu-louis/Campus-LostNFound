"""离线整理常见校园物品，保留无法确定的内容供用户核对。"""

import re
from datetime import datetime, timedelta, timezone

from app.models.description import StructuredDescription

LOCAL_TZ = timezone(timedelta(hours=8))
_DATE = r"昨天|今天|前天|(?:\d{4}[-/年])?\d{1,2}[-/月]\d{1,2}日?"
_CLOCK = r"(?:上午|下午|晚上|中午|早上)?\s*\d{1,2}(?:[:：]\d{2}|[点时](?:半|\d{1,2}分?)?)"


def event_time(text: str, base: datetime) -> datetime | None:
    """识别明确的日期或时间，缺失部分沿用表单中的值。"""
    date = re.search(_DATE, text)
    clock = re.search(_CLOCK, text)
    if not date and not clock:
        return None
    try:
        if date:
            part = date.group()
            days = {"昨天": 1, "今天": 0, "前天": 2}
            if part in days:
                value = datetime.now(LOCAL_TZ) - timedelta(days=days[part])
                base = base.replace(year=value.year, month=value.month, day=value.day)
            else:
                *year, month, day = map(int, re.findall(r"\d+", part))
                base = base.replace(year=year[0] if year else base.year, month=month, day=day)
        if clock:
            hour, *minutes = map(int, re.findall(r"\d+", clock.group()))
            if hour < 12 and re.search("下午|晚上|中午", clock.group()):
                hour += 12
            minute = minutes[0] if minutes else 30 if "半" in clock.group() else 0
            base = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return base
    except ValueError:
        return None


def local_fields(raw: str) -> StructuredDescription:
    def first(pattern):
        match = re.search(pattern, raw)
        return match.group().strip() if match else None

    name = first(
        "蓝牙耳机|耳机盒|耳机|校园卡|学生证|身份证|手机|平板|笔记本电脑|电脑|"
        "钥匙串|钥匙|钱包|背包|书包|雨伞|折叠伞|保温[杯瓶壶]|水杯|水瓶|"
        "笔记本|眼镜|手表|充电宝|数据线|外套|运动鞋|文具盒|U盘"
    )
    color = first(r"(?:深|浅)?[黑白红橙黄绿青蓝紫银灰金粉棕咖米]色")
    place = re.search(
        r"(?:在|地点[：:])\s*([^，。；,！\n]{1,40}?)(?=附近|遗失|丢|掉|捡|拾|发现|[，。；,！\n]|$)",
        raw,
    )
    location = (
        place[1].strip()
        if place
        else first(
            r"(?:西土城路校区|沙河校区)?(?:图书馆|体育馆|操场|食堂|教[一二三四]楼|教学楼|宿舍楼)(?:门口|[一二三四五六\d]楼|\d+室)?"
        )
    )
    features = re.findall(
        r"不锈钢|长柄|短柄|折叠|透明|磨砂|无线|有线|(?:带有|印有|贴有|刻有|有)[^，。；,\n]{1,28}",
        raw,
    )
    return StructuredDescription(
        raw_description=raw,
        category=name,
        item_name=name,
        color=color,
        keywords=tuple(dict.fromkeys(features)),
        location_hint=location,
        event_time_text=first(rf"(?:{_DATE})(?:[ T]*(?:{_CLOCK}))?|{_CLOCK}"),
    )
