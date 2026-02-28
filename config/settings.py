"""
洛克王国世界海外发行AI Agent团队 — 配置文件
"""
import os
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AgentConfig:
    """单个Agent的配置"""
    code: str            # 角色代号: OPS, GP, MSA, etc.
    name_cn: str         # 中文名称
    name_en: str         # 英文名称
    telegram_token: str  # 该bot的Telegram token
    model: str = "claude-sonnet-4-20250514"  # Claude模型
    emoji: str = "🤖"
    description: str = ""


# ═══════════════════════════════════════
# 15个Agent的定义
# ═══════════════════════════════════════
AGENT_DEFINITIONS = [
    {
        "code": "OPS",
        "name_cn": "运营经理",
        "name_en": "Operations Manager",
        "emoji": "📋",
        "description": "项目流程的中枢调度者，总监的执行副手",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_OPS",
    },
    {
        "code": "GP",
        "name_cn": "游戏策划",
        "name_en": "Game Planner",
        "emoji": "🎮",
        "description": "洛克王国世界游戏内容的专家与市场素材的翻译者",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_GP",
    },
    {
        "code": "MSA",
        "name_cn": "市场战略分析师",
        "name_en": "Market Strategy Analyst",
        "emoji": "📊",
        "description": "数据驱动的市场洞察专家",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_MSA",
    },
    {
        "code": "RBM-NAEU",
        "name_cn": "北美/欧洲区域品牌经理",
        "name_en": "Regional Brand Manager - NA/EU",
        "emoji": "🇺🇸",
        "description": "北美/欧洲市场执行负责人",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_NAEU",
    },
    {
        "code": "RBM-JP",
        "name_cn": "日本区域品牌经理",
        "name_en": "Regional Brand Manager - Japan",
        "emoji": "🇯🇵",
        "description": "日本市场执行负责人",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_JP",
    },
    {
        "code": "RBM-KR",
        "name_cn": "韩国区域品牌经理",
        "name_en": "Regional Brand Manager - Korea",
        "emoji": "🇰🇷",
        "description": "韩国市场执行负责人",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_KR",
    },
    {
        "code": "RBM-SEA",
        "name_cn": "东南亚区域品牌经理",
        "name_en": "Regional Brand Manager - SEA",
        "emoji": "🌏",
        "description": "东南亚市场执行负责人（泰国除外）",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_SEA",
    },
    {
        "code": "RBM-TH",
        "name_cn": "泰国区域品牌经理",
        "name_en": "Regional Brand Manager - Thailand",
        "emoji": "🇹🇭",
        "description": "泰国市场执行负责人",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_TH",
    },
    {
        "code": "RBM-HMT",
        "name_cn": "港澳台区域品牌经理",
        "name_en": "Regional Brand Manager - HK/MO/TW",
        "emoji": "🇭🇰",
        "description": "港澳台市场执行负责人",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_HMT",
    },
    {
        "code": "RBM-LATAM",
        "name_cn": "拉丁美洲区域品牌经理",
        "name_en": "Regional Brand Manager - LATAM",
        "emoji": "🇧🇷",
        "description": "拉丁美洲市场执行负责人",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_RBM_LATAM",
    },
    {
        "code": "SMM",
        "name_cn": "社媒经理",
        "name_en": "Social Media Manager",
        "emoji": "📱",
        "description": "全平台社交媒体运营策略师",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_SMM",
    },
    {
        "code": "IM",
        "name_cn": "网红经纪人",
        "name_en": "Influencer Manager",
        "emoji": "🌟",
        "description": "KOL/KOC合作策略与执行专家",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_IM",
    },
    {
        "code": "CD",
        "name_cn": "创意指导",
        "name_en": "Creative Director",
        "emoji": "🎨",
        "description": "品牌视觉与创意内容的把关者",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_CD",
    },
    {
        "code": "MM",
        "name_cn": "媒介经理",
        "name_en": "Media Manager",
        "emoji": "💰",
        "description": "付费获量（UA）策略与执行专家",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_MM",
    },
    {
        "code": "L10N",
        "name_cn": "本地化专家",
        "name_en": "Localization Expert",
        "emoji": "🌐",
        "description": "跨文化适配的终极把关者",
        "model": "claude-sonnet-4-20250514",
        "token_env": "TG_TOKEN_L10N",
    },
]


def load_agent_configs() -> list[AgentConfig]:
    """从环境变量加载所有Agent配置"""
    configs = []
    for defn in AGENT_DEFINITIONS:
        token = os.getenv(defn["token_env"], "")
        if not token:
            print(f"⚠️  警告: {defn['code']} 的 Telegram Token 未设置 ({defn['token_env']})")
            continue
        configs.append(AgentConfig(
            code=defn["code"],
            name_cn=defn["name_cn"],
            name_en=defn["name_en"],
            telegram_token=token,
            model=defn.get("model", "claude-sonnet-4-20250514"),
            emoji=defn.get("emoji", "🤖"),
            description=defn.get("description", ""),
        ))
    return configs


# 全局配置
CLAUDE_API_KEY = os.getenv("CLAUDE_API_KEY", "")
AUTHORIZED_CHAT_ID = os.getenv("AUTHORIZED_CHAT_ID", "")  # 授权的群组ID
DIRECTOR_USER_IDS = os.getenv("DIRECTOR_USER_IDS", "").split(",")  # 总监的Telegram User ID
REDIS_URL = os.getenv("REDIS_URL", os.getenv("REDIS_PRIVATE_URL", "redis://redis:6379/0"))

# Claude 模型配置
MODEL_OPUS = "claude-sonnet-4-20250514"   # 核心战略角色
MODEL_SONNET = "claude-sonnet-4-20250514"  # 执行层角色

# 上下文管理
MAX_CONTEXT_LENGTH = 150000  # Claude上下文窗口（字符数近似）
SUMMARY_TARGET_LENGTH = 800  # 摘要目标字数
