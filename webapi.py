"""B站刷视频的 WebUI 面板接口：插件互联配置（三颗开关，拨动即存）。

页面在 ``views/panel/index.html``，通过
``/api/v1/plugins/extensions/astrbot_plugin_bili_video/<route>`` 访问这里的路由。
本插件是被唤起方：调不调由主插件（QQ官机群管等）决定，这里只决定「允不允许被调」。
"""

from __future__ import annotations

import asyncio
from typing import Any

from astrbot.api import logger

PLUGIN_NAME = "astrbot_plugin_bili_video"

try:  # AstrBot >= 4.26.0：插件自带 Web API 的请求/响应工具
    from astrbot.api.web import json_response, request

    WEB_API_AVAILABLE = True
except Exception as exc:  # pragma: no cover - 旧版本 AstrBot 走 dict 直返
    json_response = None  # type: ignore[assignment]
    request = None  # type: ignore[assignment]
    WEB_API_AVAILABLE = False
    _IMPORT_ERROR = str(exc)

# 面板可改的三颗开关
INTERLINK_FIELDS: dict[str, str] = {
    "interlink_enabled": "允许外部调用",
    "interlink_takeover": "接管回复",
    "interlink_cooldown": "外部唤起也走冷却",
}
_TRUE_TEXT = {"1", "true", "on", "yes", "开"}
_FALSE_TEXT = {"0", "false", "off", "no", "关"}


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value or "").strip().lower()
    if text in _TRUE_TEXT:
        return True
    if text in _FALSE_TEXT:
        return False
    return None


def clean_settings(raw: Any) -> dict[str, bool]:
    """只收三颗开关的布尔值，脏数据丢掉。"""
    out: dict[str, bool] = {}
    if not isinstance(raw, dict):
        return out
    for key in INTERLINK_FIELDS:
        if key not in raw:
            continue
        parsed = _as_bool(raw[key])
        if parsed is not None:
            out[key] = parsed
    return out


def _reply(body: dict[str, Any], status_code: int = 200) -> Any:
    if json_response is not None:
        try:
            return json_response(body, status_code=status_code)
        except TypeError:  # pragma: no cover - 老签名没有 status_code
            return json_response(body)
    return body


def build_overview(star: Any, version: str) -> dict[str, Any]:
    """面板要的全部数据：三颗开关 + 只读的运行参数。"""
    snapshot = getattr(star, "settings_snapshot", None)
    settings: dict[str, Any] = {}
    if callable(snapshot):
        try:
            settings = dict(snapshot())
        except Exception:  # pragma: no cover
            settings = {}
    return {
        "plugin": PLUGIN_NAME,
        "version": version,
        "interlink": {
            "enabled": bool(settings.get("interlink_enabled", True)),
            "takeover": bool(settings.get("interlink_takeover", True)),
            "cooldown": bool(settings.get("interlink_cooldown", True)),
            "entry": f"{PLUGIN_NAME}.on_external_button",
            "actions": ["random"],
        },
        "runtime": {
            "cooldown_seconds": settings.get("cooldown_seconds", 20),
            "max_duration_seconds": settings.get("max_duration_seconds", 180),
            "max_file_mb": settings.get("max_file_mb", 90),
            "popular_pages": settings.get("popular_pages", 4),
        },
    }


def register_web_apis(context: Any, star: Any, version: str) -> None:
    """把面板需要的两个路由注册到 dashboard。"""

    async def overview() -> Any:
        payload = await asyncio.to_thread(build_overview, star, version)
        return _reply({"status": "ok", "data": payload})

    context.register_web_api(
        f"/{PLUGIN_NAME}/overview",
        overview,
        ["GET"],
        "B站刷视频面板：插件互联开关与运行参数",
    )

    async def save_settings() -> Any:
        """保存三颗开关：写回插件配置并当场生效，不用重载插件。"""
        if not WEB_API_AVAILABLE:
            return _reply(
                {
                    "status": "error",
                    "message": "当前 AstrBot 版本不支持 Web API 请求读取，请在插件配置里修改",
                },
                500,
            )
        try:
            payload = await request.json(default={})
        except Exception as exc:
            logger.warning("[%s] 读取面板请求体失败：%s", PLUGIN_NAME, exc)
            return _reply({"status": "error", "message": "请求体不是合法的 JSON"}, 400)
        if not isinstance(payload, dict):
            return _reply({"status": "error", "message": "请求体格式不正确"}, 400)

        raw = payload.get("settings", payload)
        values = clean_settings(raw)
        if not values:
            return _reply({"status": "error", "message": "没有识别到合法的配置项"}, 400)

        apply = getattr(star, "apply_settings", None)
        if not callable(apply):
            return _reply({"status": "error", "message": "插件未加载配置写入能力"}, 500)
        try:
            applied = await asyncio.to_thread(apply, values)
        except Exception as exc:
            logger.exception("[%s] 保存插件互联配置失败：%s", PLUGIN_NAME, exc)
            return _reply({"status": "error", "message": f"保存失败：{exc}"}, 500)

        return _reply(
            {
                "status": "ok",
                "message": "已保存并生效",
                "data": {"settings": applied, "saved": values},
            }
        )

    context.register_web_api(
        f"/{PLUGIN_NAME}/settings",
        save_settings,
        ["POST"],
        "B站刷视频面板：保存插件互联开关（允许外部调用 / 接管回复 / 冷却）",
    )