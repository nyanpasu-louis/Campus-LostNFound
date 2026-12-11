"""Campus-location alias resolution and granularity scoring for the prototype."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ParsedLocation:
    raw: str
    campus: str | None
    building: str | None
    floor: int | None
    room: str | None
    recognized: bool

    @property
    def canonical_path(self) -> str:
        parts = [part for part in (self.campus, self.building) if part]
        if self.floor is not None:
            parts.append(f"{self.floor}层")
        if self.room is not None:
            parts.append(f"{self.room}室")
        return "/".join(parts) if parts else "未识别"


@dataclass(frozen=True, slots=True)
class LocationMatch:
    score: float
    shared_granularity: str
    query: ParsedLocation
    candidate: ParsedLocation
    explanation: str


CAMPUS_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("西土城路校区", ("西土城路校区", "西土城校区", "西土城路")),
    ("沙河校区", ("沙河校区", "沙河")),
    ("北校区", ("北校区", "北区", "北院")),
    ("南校区", ("南校区", "南区", "南院")),
)
BUILDING_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("教学实验综合楼N楼", ("教学实验综合楼N楼", "教学实验综合楼北楼")),
    ("教学实验综合楼S楼", ("教学实验综合楼S楼", "教学实验综合楼南楼")),
    ("教学实验综合楼报告厅", ("教学实验综合楼报告厅", "综合楼报告厅")),
    ("教一楼", ("教一楼", "第一教学楼", "一教")),
    ("教二楼", ("教二楼", "第二教学楼", "二教")),
    ("教三楼", ("教三楼", "第三教学楼", "三教")),
    ("教四楼", ("教四楼", "第四教学楼", "四教")),
    ("图书馆", ("西土城路图书馆", "沙河图书馆", "图书馆大楼", "图书馆楼", "图书馆")),
    ("信息工程楼", ("信息工程楼", "信息工程大楼", "信工楼", "信息楼")),
    ("体育馆", ("体育馆入口", "体育馆")),
)
_CHINESE_DIGITS = {
    "零": "0",
    "〇": "0",
    "一": "1",
    "二": "2",
    "两": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
}
_PUNCTUATION = re.compile(r"[\s,，。;；:：、·_（）()\[\]【】]")


def _compact(text: str) -> str:
    return _PUNCTUATION.sub("", text.casefold())


def _replace_chinese_number(token: str) -> str:
    if token == "十":
        return "10"
    if "十" in token:
        left, _, right = token.partition("十")
        tens = int(_CHINESE_DIGITS[left]) if left else 1
        ones = int(_CHINESE_DIGITS[right]) if right else 0
        return str(tens * 10 + ones)
    if all(char in _CHINESE_DIGITS for char in token):
        return "".join(_CHINESE_DIGITS[char] for char in token)
    return token


def _match_alias(
    text: str,
    aliases: tuple[tuple[str, tuple[str, ...]], ...],
) -> tuple[str | None, str]:
    for canonical, names in aliases:
        for alias in sorted(names, key=len, reverse=True):
            if alias in text:
                return canonical, text.replace(alias, "", 1)
    return None, text


def parse_location(raw: str) -> ParsedLocation:
    """Resolve known campus aliases and extract building/floor/room tokens.

    The alias table is intentionally local and deterministic. Unknown places are
    left unparsed instead of being guessed.
    """
    text = _compact(raw)
    campus, remaining = _match_alias(text, CAMPUS_ALIASES)
    building, remaining = _match_alias(remaining, BUILDING_ALIASES)

    floor: int | None = None
    floor_match = re.search(
        r"([0-9]{1,2}|[一二两三四五六七八九十]{1,3})(?:层|楼|f)", remaining
    )
    if floor_match:
        floor = int(_replace_chinese_number(floor_match.group(1)))
        remaining = remaining.replace(floor_match.group(0), "", 1)

    room: str | None = None
    room_match = re.search(
        r"(?:(\d{2,4}|[零〇一二两三四五六七八九十]{2,4})(?:号)?(?:教室|室)|"
        r"(?:教室|房间)(\d{2,4}))",
        remaining,
    )
    if room_match:
        token = room_match.group(1) or room_match.group(2)
        room = _replace_chinese_number(token)
        remaining = remaining.replace(room_match.group(0), "", 1)

    # For campus-directory locations not covered by explicit aliases, the
    # remaining text after removing campus/floor/room is the selected building
    # or place label. This keeps matching deterministic without an external API.
    if building is None:
        residual_building = _compact(remaining)
        if residual_building and residual_building not in {"校区", "校园", "附近"}:
            building = residual_building

    return ParsedLocation(
        raw=raw,
        campus=campus,
        building=building,
        floor=floor,
        room=room,
        recognized=any((campus, building, floor is not None, room is not None)),
    )


def score_location(query_text: str, candidate_text: str) -> LocationMatch:
    """Score common location granularity; exact text is only an unknown-place fallback.

    Heuristic levels: exact room 1.00; same floor without room detail 0.80;
    different rooms on the same floor 0.65; same building without a shared floor
    0.55; different floors in the same building 0.40; campus-only overlap 0.20.
    """
    query = parse_location(query_text)
    candidate = parse_location(candidate_text)
    if not query.recognized or not candidate.recognized:
        exact = _compact(query_text) == _compact(candidate_text)
        score = 1.0 if exact else 0.0
        detail = "两处地点无法按校区层级解析；" + (
            "原文一致。" if exact else "按未识别地点处理。"
        )
        return LocationMatch(score, "未知地点原文", query, candidate, detail)

    if query.campus and candidate.campus and query.campus != candidate.campus:
        return LocationMatch(
            0.0,
            "校区冲突",
            query,
            candidate,
            f"校区不同：{query.campus} 与 {candidate.campus}。",
        )

    same_campus = bool(
        query.campus and candidate.campus and query.campus == candidate.campus
    )
    if query.building and candidate.building:
        if query.building != candidate.building:
            score = 0.20 if same_campus else 0.0
            shared = "同校区，不同楼宇" if same_campus else "楼宇不一致"
            return LocationMatch(
                score,
                shared,
                query,
                candidate,
                f"楼宇不同：{query.building} 与 {candidate.building}；"
                f"{query.campus or candidate.campus or '校区未确认'}内按校区级匹配。",
            )

        if query.floor is not None and candidate.floor is not None:
            if query.floor != candidate.floor:
                return LocationMatch(
                    0.40,
                    "同楼不同层",
                    query,
                    candidate,
                    f"同为{query.building}，楼层不同：{query.floor}层与 {candidate.floor}层。",
                )
            if query.room and candidate.room:
                if query.room == candidate.room:
                    return LocationMatch(
                        1.0,
                        "同一教室/房间",
                        query,
                        candidate,
                        f"归一化后都是 {query.canonical_path}。",
                    )
                return LocationMatch(
                    0.65,
                    "同层不同教室/房间",
                    query,
                    candidate,
                    f"同为{query.building}{query.floor}层，但房间号 {query.room} 与 "
                    f"{candidate.room} 不同。",
                )
            return LocationMatch(
                0.80,
                "同一楼层，至少一方未提供房间",
                query,
                candidate,
                f"共同位置为 {query.campus or candidate.campus or ''}/"
                f"{query.building}/{query.floor}层；房间信息不完整。",
            )

        if query.room and candidate.room and query.room == candidate.room:
            return LocationMatch(
                0.90,
                "同楼同房间，至少一方未提供楼层",
                query,
                candidate,
                f"同为{query.building}的 {query.room} 室，但楼层信息不完整。",
            )
        if query.floor is not None or candidate.floor is not None:
            return LocationMatch(
                0.55,
                "同一楼宇，楼层信息不完整",
                query,
                candidate,
                f"楼宇相同（{query.building}），但无法在楼层粒度确认。",
            )
        return LocationMatch(
            0.55,
            "同一楼宇",
            query,
            candidate,
            f"归一化后同为 {query.building}，未提供楼层或房间。",
        )

    if same_campus:
        return LocationMatch(
            0.20,
            "仅校区相同",
            query,
            candidate,
            f"同为{query.campus}，至少一方缺少可识别的楼宇信息。",
        )

    if query.campus and candidate.campus:
        return LocationMatch(
            0.0, "地点层级无共同项", query, candidate, "没有相同的校区或楼宇节点。"
        )

    return LocationMatch(
        0.0, "地点层级无共同项", query, candidate, "未找到可确认的共同地点节点。"
    )


__all__ = ["LocationMatch", "ParsedLocation", "parse_location", "score_location"]
