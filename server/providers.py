"""Allowlisted service URLs and reasoning controls for Chat Completions."""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit


PROVIDERS = {
    "local": ("本地服务", "http://127.0.0.1:11434/v1", os.getenv("MATH_ATOM_LOCAL_MODEL", "qwen3:4b")),
    "openai": ("GPT · OpenAI", "https://api.openai.com/v1", "gpt-5.4"),
    "deepseek": ("DeepSeek 官方", "https://api.deepseek.com", "deepseek-v4-pro"),
    "glm": ("GLM · 智谱", "https://open.bigmodel.cn/api/paas/v4", "glm-5.4"),
    "kimi": ("KIMI · 月之暗面", "https://api.moonshot.cn/v1", "kimi-k3.1-pro"),
    "qwen": ("千问 · 阿里云百炼", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen3.7-plus"),
    "doubao": ("豆包 · 火山方舟", "https://ark.cn-beijing.volces.com/api/v3", "doubao-seed-2-2-turbo-261215"),
    "siliconflow": ("SiliconFlow", "https://api.siliconflow.cn/v1", "Qwen/Qwen3-32B"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "qwen/qwen3-32b"),
}
if endpoint := os.getenv("MATH_ATOM_BASE_URL"):
    url = urlsplit(endpoint)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("MATH_ATOM_BASE_URL 应为不带凭据或查询参数的 OpenAI 兼容接口地址")
    PROVIDERS["custom"] = ("自定义服务", endpoint, os.getenv("MATH_ATOM_MODEL", "qwen3:8b"))

# The app sends no effort parameter to generic gateways. For the official
# presets expose only the provider's native choices. A manual deployment may
# use "default" to suppress model-specific settings.
PROFILES = {
    "openai": ("max", "high", "standard", "low", "off", "default"),
    "deepseek": ("max", "high", "low", "off", "default"),
    "glm": ("max", "high", "low", "default"),
    "kimi": ("max", "high", "low", "default"),
    "qwen": ("max", "high", "low", "off", "default"),
    "doubao": ("max", "high", "low", "off", "default"),
}
TITLES = {"default": "模型默认", "max": "最高", "high": "高", "standard": "中", "low": "低", "off": "关闭思考"}
TIPS = {
    "openai": "使用 OpenAI API 密钥，ChatGPT 订阅不含 API 额度。",
    "deepseek": "使用 DeepSeek 开放平台密钥。最高档的推理可能耗时较长。",
    "glm": "使用智谱开放平台通用 API 密钥。GLM-5.4 始终开启思考。",
    "kimi": "使用月之暗面中国站 API 密钥。K3 系列始终开启思考。",
    "qwen": "使用阿里云百炼北京地域的 API Key。思考档位控制推理 token 上限，手动更换时请选择支持非流式调用的模型。",
    "doubao": "使用火山方舟 API 密钥。也可填入已开通的模型 ID 或 ep- 开头的接入点 ID。",
    "local": "在运行 Math Atom 的主机调用本地兼容服务。",
}


def defaults(provider: str) -> str:
    if provider == "deepseek" and os.getenv("MATH_ATOM_DEEPSEEK_THINKING", "").lower().strip() == "disabled":
        return "off"
    return PROFILES.get(provider, ("default",))[0]


def describe(provider: str) -> dict:
    name, url, model = PROVIDERS[provider]
    efforts = [{"value": key, "label": TITLES[key]} for key in PROFILES.get(provider, ("default",))]
    return {"id": provider, "name": name, "url": url, "model": model, "efforts": efforts,
            "defaultEffort": defaults(provider), "keyRequired": provider not in ("local", "custom"),
            "tip": TIPS.get(provider, "思考模式由模型服务决定。")}


def configure(payload: dict, *, provider: str, model: str, base_url: str, effort: str, retry=False) -> dict:
    """Map the requested effort and a text budget to one provider's wire format."""
    body = dict(payload)
    host = urlsplit(str(base_url)).hostname
    official = next((p for p in PROFILES if urlsplit(PROVIDERS[p][1]).hostname == host), None)
    if not official or (provider and provider != official and provider != "custom"):
        return body
    family = official
    if provider == "custom" and official == "deepseek" and effort == "default":
        effort = defaults("deepseek")
    if effort == "standard" and family != "openai":
        effort = "off" if defaults(family) == "off" else "high"
    if effort not in PROFILES[family]:
        effort = "default"

    # These are ceilings for reasoning + final text, not a minimum charge.
    # Keep some headroom when the service supplies its own reasoning default.
    ceiling = {"off": 4096, "low": 8192, "standard": 16384,
               "high": 16384, "max": 32768, "default": 16384}[effort]
    if retry:
        ceiling *= 2
    budget = min(65536, max(ceiling, body.pop("max_tokens", 0)))
    body.pop("thinking", None)
    body.pop("reasoning_effort", None)
    body.pop("temperature", None)
    if family == "qwen":
        # Direct DashScope HTTP calls use top-level fields, not SDK extra_body.
        # Qwen3.7-Plus supports JSON mode while thinking, unlike older Plus models.
        # https://help.aliyun.com/zh/model-studio/qwen-structured-output
        # https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions
        body["stream"] = False
        body.pop("enable_thinking", None)
        body.pop("thinking_budget", None)
        modern = re.match(r"qwen(?:3\.[78]|4)-(?:plus|max|flash)(?:-|$)", model, re.I)
        if modern:
            body["max_completion_tokens"] = budget
        else:
            body["max_tokens"] = budget
            if effort != "off":
                # Still request JSON in the prompt and validate the reply locally.
                body.pop("response_format", None)
        if effort != "default":
            body["enable_thinking"] = effort != "off"
            if effort != "off":
                # Leave room for the final JSON even when the reasoning budget is exhausted.
                body["thinking_budget"] = {"low": 4096, "high": 12288, "max": 24576}[effort]
        return body
    uses_completion = family in ("kimi", "doubao", "openai")
    body["max_completion_tokens" if uses_completion else "max_tokens"] = budget
    if effort == "default":
        return body
    if family == "openai":
        body["reasoning_effort"] = {"max": "xhigh", "off": "none", "standard": "medium"}.get(effort, effort)
    elif family == "kimi":
        if model.lower().startswith("kimi-k2"):
            body["thinking"] = {"type": "enabled"}
        else:
            body["reasoning_effort"] = effort
    else:
        body["thinking"] = {"type": "disabled" if effort == "off" else "enabled"}
        if effort != "off":
            if family == "glm" and not re.match(r"glm-5\.[234]", model, re.I):
                return body
            body["reasoning_effort"] = effort
    return body

