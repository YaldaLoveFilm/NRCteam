"""
消息路由器 — 监听群内消息，判断应由哪个Agent响应
"""
import re
from typing import Optional


# 指令到工作流类型的映射
COMMAND_MAP = {
    "/start": "standard",
    "/ask": "specialist",
    "/discuss": "discussion",
    "/quick": "quick",
    "/status": "status",
    "/pause": "pause",
    "/resume": "resume",
    "/feedback": "feedback",
    "/export": "export",
    "/full": "full_output",
    "/help": "help",
}

# Agent代号匹配模式（含@）
AGENT_MENTION_PATTERN = re.compile(
    r'@?(OPS|GP|MSA|RBM-(?:NAEU|NA/EU|NA|EU|JP|KR|SEA|TH|HMT|LATAM)|SMM|IM|CD|MM|L10N)',
    re.IGNORECASE
)


class MessageRouter:
    """消息路由器"""

    def parse_message(self, text: str) -> dict:
        """
        解析用户消息，返回路由信息。

        Returns:
            {
                "type": "command" | "directive" | "mention" | "feedback",
                "command": "/start" | None,
                "workflow_type": "standard" | "specialist" | "discussion" | "quick" | None,
                "target_agents": ["GP", "MSA"] | [],
                "content": "实际内容（去掉命令和@后的部分）",
                "raw": "原始文本",
            }
        """
        text = text.strip()
        result = {
            "type": "directive",
            "command": None,
            "workflow_type": None,
            "target_agents": [],
            "content": text,
            "raw": text,
        }

        # 1. 检查是否是命令
        for cmd, wf_type in COMMAND_MAP.items():
            if text.startswith(cmd):
                result["type"] = "command"
                result["command"] = cmd
                result["workflow_type"] = wf_type
                result["content"] = text[len(cmd):].strip()
                break

        # 2. 检查是否提到了特定Agent（@角色名）
        mentions = AGENT_MENTION_PATTERN.findall(text)
        if mentions:
            resolved = []
            for m in mentions:
                code = self._resolve_agent_code(m.upper())
                if code and code not in resolved:
                    resolved.append(code)
            result["target_agents"] = resolved

            # 如果不是命令但提到了特定角色，判定为专项型
            if result["type"] == "directive" and resolved:
                result["type"] = "mention"
                result["workflow_type"] = "specialist"
                # 去掉@提及部分，保留实际内容
                cleaned = AGENT_MENTION_PATTERN.sub("", text).strip()
                if cleaned:
                    result["content"] = cleaned

        # 3. 检查关键词判定工作流类型
        if result["type"] == "directive":
            if self._contains_discussion_keywords(text):
                result["workflow_type"] = "discussion"
            elif self._contains_quick_keywords(text):
                result["workflow_type"] = "quick"
            else:
                result["workflow_type"] = "standard"

        return result

    def _resolve_agent_code(self, code: str) -> Optional[str]:
        """解析Agent代号"""
        code = code.upper().strip()
        aliases = {
            "RBM-NA": "RBM-NAEU",
            "RBM-EU": "RBM-NAEU",
            "RBM-NA/EU": "RBM-NAEU",
        }
        valid_codes = {
            "OPS", "GP", "MSA",
            "RBM-NAEU", "RBM-JP", "RBM-KR", "RBM-SEA", "RBM-TH", "RBM-HMT", "RBM-LATAM",
            "SMM", "IM", "CD", "MM", "L10N",
        }
        if code in valid_codes:
            return code
        if code in aliases:
            return aliases[code]
        return None

    def _contains_discussion_keywords(self, text: str) -> bool:
        """检查是否包含讨论型关键词"""
        keywords = ["团队讨论", "讨论", "大家讨论", "各位讨论", "辩论"]
        return any(kw in text for kw in keywords)

    def _contains_quick_keywords(self, text: str) -> bool:
        """检查是否包含快速决策关键词"""
        keywords = ["精简版", "快速版", "快速决策", "简短回答", "简要"]
        return any(kw in text for kw in keywords)

    def determine_relevant_agents(self, text: str) -> list[str]:
        """
        根据命题内容，判断哪些Agent应该参与。
        用于讨论型和快速型工作流。
        """
        agents = []

        # 基础角色始终参与
        agents.extend(["GP", "MSA"])

        # 关键词 → 区域RBM
        region_keywords = {
            "RBM-JP": ["日本", "Japan", "JP", "东京"],
            "RBM-NAEU": ["北美", "欧洲", "美国", "欧美", "NA", "EU", "北美/欧洲"],
            "RBM-KR": ["韩国", "Korea", "KR", "首尔"],
            "RBM-SEA": ["东南亚", "SEA", "印尼", "菲律宾", "越南", "马来西亚"],
            "RBM-TH": ["泰国", "Thailand", "曼谷"],
            "RBM-HMT": ["港澳台", "香港", "台湾", "澳门", "繁体"],
            "RBM-LATAM": ["拉美", "拉丁美洲", "巴西", "墨西哥", "LATAM"],
        }
        for agent, keywords in region_keywords.items():
            if any(kw in text for kw in keywords):
                agents.append(agent)

        # 执行角色关键词
        exec_keywords = {
            "SMM": ["社媒", "社交媒体", "内容", "Discord", "Reddit", "Twitter", "社区"],
            "IM": ["达人", "KOL", "网红", "influencer", "主播", "creator"],
            "CD": ["创意", "视觉", "素材", "品牌", "trailer", "视频"],
            "MM": ["买量", "投放", "CPI", "广告", "预算", "UA", "获量"],
            "L10N": ["本地化", "翻译", "文化", "配音", "声优", "语言"],
        }
        for agent, keywords in exec_keywords.items():
            if any(kw in text for kw in keywords):
                agents.append(agent)

        # 如果是全局性话题且没匹配到特定区域，默认加入主要区域
        if not any(a.startswith("RBM-") for a in agents):
            if any(kw in text for kw in ["全球", "海外", "首发", "发行"]):
                agents.extend(["RBM-NAEU", "RBM-JP"])

        # 去重并保持顺序
        seen = set()
        unique = []
        for a in agents:
            if a not in seen:
                seen.add(a)
                unique.append(a)

        return unique
