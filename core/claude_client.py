"""
Claude API 调用层 — 管理与Claude API的所有交互
"""
import asyncio
from typing import Optional

import anthropic

from config.settings import CLAUDE_API_KEY, MAX_CONTEXT_LENGTH


class ClaudeClient:
    """Claude API客户端封装"""

    def __init__(self):
        self.client = anthropic.AsyncAnthropic(api_key=CLAUDE_API_KEY)
        self._semaphore = asyncio.Semaphore(10)  # 并发限制

    async def call_agent(
        self,
        system_prompt: str,
        user_message: str,
        model: str = "claude-sonnet-4-20250514",
        max_tokens: int = 8000,
        temperature: float = 0.7,
    ) -> str:
        """
        调用Claude API让特定Agent生成回复。

        Args:
            system_prompt: Agent的System Prompt
            user_message: 用户消息（包含上下文注入）
            model: Claude模型名
            max_tokens: 最大输出token
            temperature: 温度参数
        Returns:
            Agent的回复文本
        """
        async with self._semaphore:
            try:
                response = await self.client.messages.create(
                    model=model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    system=system_prompt,
                    messages=[
                        {"role": "user", "content": user_message}
                    ]
                )
                return response.content[0].text
            except anthropic.RateLimitError:
                print("⚠️ Claude API 速率限制，等待重试...")
                await asyncio.sleep(5)
                return await self.call_agent(
                    system_prompt, user_message, model, max_tokens, temperature
                )
            except Exception as e:
                error_msg = f"Claude API调用失败: {str(e)}"
                print(f"❌ {error_msg}")
                return f"[系统错误] {error_msg}"

    async def generate_summary(self, content: str, agent_name: str) -> str:
        """
        用Claude为Agent输出生成结构化摘要。
        用于上下文传递时减少token消耗。
        """
        if len(content) < 500:
            return content  # 短内容不需要摘要

        summary_prompt = f"""请将以下{agent_name}的工作输出压缩为一份结构化摘要，保留所有关键决策、数据、建议和行动项。
摘要应在500-800字之间，使用要点式格式。

原文：
{content}

请输出摘要："""

        try:
            response = await self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=2000,
                temperature=0.3,
                messages=[
                    {"role": "user", "content": summary_prompt}
                ]
            )
            return response.content[0].text
        except Exception as e:
            print(f"⚠️ 摘要生成失败: {e}")
            # 失败时返回截断版
            return content[:800] + "\n...[已截断]"

    async def parallel_call_agents(
        self,
        calls: list[dict],
    ) -> dict[str, str]:
        """
        并行调用多个Agent。

        Args:
            calls: [{"agent_code": "GP", "system_prompt": "...", "user_message": "...", "model": "..."}]
        Returns:
            {"GP": "GP的回复", "MSA": "MSA的回复", ...}
        """
        tasks = {}
        for call in calls:
            task = asyncio.create_task(
                self.call_agent(
                    system_prompt=call["system_prompt"],
                    user_message=call["user_message"],
                    model=call.get("model", "claude-sonnet-4-20250514"),
                    max_tokens=call.get("max_tokens", 8000),
                )
            )
            tasks[call["agent_code"]] = task

        results = {}
        for agent_code, task in tasks.items():
            results[agent_code] = await task

        return results
