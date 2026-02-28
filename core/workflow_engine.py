"""
工作流引擎 — 管理Agent间的执行顺序和依赖关系
"""
import re
import asyncio
from typing import Optional, Callable, Awaitable

from core.context_manager import ContextManager
from core.claude_client import ClaudeClient
from prompts.system_prompts import get_system_prompt
from config.settings import AGENT_DEFINITIONS


# Agent名称映射
AGENT_NAME_MAP = {d["code"]: d["name_cn"] for d in AGENT_DEFINITIONS}
AGENT_EMOJI_MAP = {d["code"]: d["emoji"] for d in AGENT_DEFINITIONS}
AGENT_MODEL_MAP = {d["code"]: d.get("model", "claude-sonnet-4-20250514") for d in AGENT_DEFINITIONS}

# 所有有效的agent代号（含别名）
VALID_AGENT_CODES = set(d["code"] for d in AGENT_DEFINITIONS)
AGENT_ALIASES = {
    "RBM-NA": "RBM-NAEU",
    "RBM-EU": "RBM-NAEU",
    "RBM-NA/EU": "RBM-NAEU",
}


def resolve_agent_code(code: str) -> Optional[str]:
    """解析Agent代号（含别名）"""
    code = code.upper().strip()
    if code in VALID_AGENT_CODES:
        return code
    if code in AGENT_ALIASES:
        return AGENT_ALIASES[code]
    return None


class WorkflowEngine:
    """工作流引擎"""

    def __init__(
        self,
        context_manager: ContextManager,
        claude_client: ClaudeClient,
        send_message: Callable[[str, str], Awaitable[None]],
    ):
        """
        Args:
            context_manager: 上下文管理器
            claude_client: Claude API客户端
            send_message: 发送消息的回调函数 (agent_code, message) -> None
        """
        self.ctx = context_manager
        self.claude = claude_client
        self.send_message = send_message  # (agent_code, text) -> None

    # ══════════════════════════════════════
    # 工作流启动
    # ══════════════════════════════════════

    async def start_standard_workflow(self, directive: str, director_id: str, director_notes: list[str] = None):
        """启动标准战略型工作流（全链路）"""
        wf = await self.ctx.create_workflow(
            directive=directive,
            initiated_by=director_id,
            workflow_type="standard",
            director_notes=director_notes,
        )

        # 阶段一：OPS命题解析
        await self.ctx.add_phase(wf.workflow_id, 1, "命题解析", ["OPS"])
        await self.ctx.set_phase_status(wf.workflow_id, 1, "in_progress")

        # 调用OPS
        ops_output = await self._call_agent(
            wf.workflow_id, "OPS", 1,
            task_description="接收总监命题，进行任务拆解、分配子任务、设定执行顺序",
            user_message=f"总监命题：{directive}",
        )

        # 解析OPS输出中的任务分配，构建后续阶段
        await self._parse_ops_and_build_phases(wf.workflow_id, ops_output)

        # 自动推进到下一阶段
        await self._advance_workflow(wf.workflow_id)

    async def start_specialist_workflow(self, directive: str, target_agents: list[str], director_id: str):
        """启动专项型工作流（指定角色深度输出）"""
        wf = await self.ctx.create_workflow(
            directive=directive,
            initiated_by=director_id,
            workflow_type="specialist",
        )

        await self.ctx.add_phase(
            wf.workflow_id, 1, "专项输出",
            target_agents,
            parallel=len(target_agents) > 1,
        )
        await self.ctx.set_phase_status(wf.workflow_id, 1, "in_progress")

        if len(target_agents) == 1:
            await self._call_agent(
                wf.workflow_id, target_agents[0], 1,
                task_description=directive,
                user_message=f"总监命题：{directive}",
            )
        else:
            await self._parallel_call_agents(
                wf.workflow_id, target_agents, 1,
                directive=directive,
            )

        # 通知完成
        wf = await self.ctx.get_workflow(wf.workflow_id)
        wf.status = "completed"
        await self.ctx.update_workflow(wf)

    async def start_discussion_workflow(self, directive: str, agents: list[str], director_id: str):
        """启动讨论型工作流（多角色辩论）"""
        wf = await self.ctx.create_workflow(
            directive=directive,
            initiated_by=director_id,
            workflow_type="discussion",
        )

        # 阶段一：各抒己见
        await self.ctx.add_phase(wf.workflow_id, 1, "各抒己见", agents, parallel=True)
        await self.ctx.set_phase_status(wf.workflow_id, 1, "in_progress")

        await self._parallel_call_agents(
            wf.workflow_id, agents, 1,
            directive=f"团队讨论话题：{directive}\n\n请从你的专业角度发表意见，限500字以内，先结论后理由。",
        )

        # 阶段二：OPS总结
        await self.ctx.add_phase(wf.workflow_id, 2, "整合总结", ["OPS"])
        await self.ctx.set_phase_status(wf.workflow_id, 2, "in_progress")

        await self._call_agent(
            wf.workflow_id, "OPS", 2,
            task_description="整理所有角色的讨论内容，提炼分歧点和共识点，形成决策选项提交总监",
            user_message=f"总监要求团队讨论：{directive}\n请整理讨论结果。",
        )

        wf = await self.ctx.get_workflow(wf.workflow_id)
        wf.status = "completed"
        await self.ctx.update_workflow(wf)

    async def start_quick_workflow(self, directive: str, agents: list[str], director_id: str):
        """启动快速决策型工作流"""
        wf = await self.ctx.create_workflow(
            directive=directive,
            initiated_by=director_id,
            workflow_type="quick",
        )

        # 阶段一：快速输出
        await self.ctx.add_phase(wf.workflow_id, 1, "快速意见", agents, parallel=True)
        await self.ctx.set_phase_status(wf.workflow_id, 1, "in_progress")

        quick_directive = (
            f"精简版决策请求：{directive}\n\n"
            "请仅输出：\n"
            "1. 结论（一句话）\n"
            "2. 核心理由（一条）\n"
            "3. 最大风险（一条）\n"
            "总字数限200字以内。"
        )

        await self._parallel_call_agents(
            wf.workflow_id, agents, 1,
            directive=quick_directive,
        )

        # 阶段二：OPS整理
        await self.ctx.add_phase(wf.workflow_id, 2, "决策选项整理", ["OPS"])
        await self.ctx.set_phase_status(wf.workflow_id, 2, "in_progress")

        await self._call_agent(
            wf.workflow_id, "OPS", 2,
            task_description="整理为决策选项表，标注推荐选项",
            user_message=f"总监快速决策请求：{directive}\n请整理为决策选项表。",
        )

        wf = await self.ctx.get_workflow(wf.workflow_id)
        wf.status = "completed"
        await self.ctx.update_workflow(wf)

    # ══════════════════════════════════════
    # 核心调用逻辑
    # ══════════════════════════════════════

    async def _call_agent(
        self,
        workflow_id: str,
        agent_code: str,
        phase_num: int,
        task_description: str,
        user_message: str,
    ) -> str:
        """调用单个Agent并保存输出"""
        # 构建上下文
        context = await self.ctx.build_agent_context(
            workflow_id, agent_code, task_description,
        )
        full_message = f"{user_message}\n\n{context}" if context else user_message

        # 获取system prompt
        system_prompt = get_system_prompt(agent_code)
        model = AGENT_MODEL_MAP.get(agent_code, "claude-sonnet-4-20250514")

        # 调用Claude
        output = await self.claude.call_agent(
            system_prompt=system_prompt,
            user_message=full_message,
            model=model,
        )

        # 生成摘要
        agent_name = AGENT_NAME_MAP.get(agent_code, agent_code)
        summary = await self.claude.generate_summary(output, agent_name)

        # 保存输出
        await self.ctx.save_agent_output(
            workflow_id, phase_num, agent_code,
            content=output,
            summary=summary,
        )

        # 在Telegram群内发送
        emoji = AGENT_EMOJI_MAP.get(agent_code, "🤖")
        formatted_msg = self._format_agent_message(agent_code, agent_name, emoji, output, workflow_id)
        await self.send_message(agent_code, formatted_msg)

        return output

    async def _parallel_call_agents(
        self,
        workflow_id: str,
        agent_codes: list[str],
        phase_num: int,
        directive: str,
    ):
        """并行调用多个Agent"""
        calls = []
        for code in agent_codes:
            context = await self.ctx.build_agent_context(
                workflow_id, code, directive,
            )
            full_msg = f"{directive}\n\n{context}" if context else directive
            calls.append({
                "agent_code": code,
                "system_prompt": get_system_prompt(code),
                "user_message": full_msg,
                "model": AGENT_MODEL_MAP.get(code, "claude-sonnet-4-20250514"),
            })

        results = await self.claude.parallel_call_agents(calls)

        # 保存并发送所有输出
        for code, output in results.items():
            agent_name = AGENT_NAME_MAP.get(code, code)
            summary = await self.claude.generate_summary(output, agent_name)
            await self.ctx.save_agent_output(
                workflow_id, phase_num, code,
                content=output,
                summary=summary,
            )
            emoji = AGENT_EMOJI_MAP.get(code, "🤖")
            formatted_msg = self._format_agent_message(code, agent_name, emoji, output, workflow_id)
            await self.send_message(code, formatted_msg)

    # ══════════════════════════════════════
    # 工作流推进
    # ══════════════════════════════════════

    async def _advance_workflow(self, workflow_id: str):
        """自动推进工作流到下一个待执行阶段"""
        wf = await self.ctx.get_workflow(workflow_id)
        if not wf or wf.status != "in_progress":
            return

        for phase in wf.phases:
            if phase["status"] == "pending":
                # 执行这个阶段
                phase_num = phase["phase"]
                agents = phase["agents"]
                await self.ctx.set_phase_status(workflow_id, phase_num, "in_progress")

                # 发送状态更新
                status_text = await self.ctx.get_workflow_status_text(workflow_id)
                await self.send_message("OPS", status_text)

                if phase.get("parallel", False) and len(agents) > 1:
                    await self._parallel_call_agents(
                        workflow_id, agents, phase_num,
                        directive=wf.directive,
                    )
                else:
                    for agent_code in agents:
                        await self._call_agent(
                            workflow_id, agent_code, phase_num,
                            task_description=wf.directive,
                            user_message=f"总监命题：{wf.directive}",
                        )

                # 递归推进下一阶段
                await self._advance_workflow(workflow_id)
                return

        # 所有阶段都完成了
        wf = await self.ctx.get_workflow(workflow_id)
        wf.status = "completed"
        await self.ctx.update_workflow(wf)

        # 发送完成通知
        status_text = await self.ctx.get_workflow_status_text(workflow_id)
        await self.send_message("OPS", f"{status_text}\n\n✅ 工作流已全部完成，请总监审阅。")

    async def _parse_ops_and_build_phases(self, workflow_id: str, ops_output: str):
        """
        解析OPS的任务拆解输出，自动构建后续阶段。
        使用Claude来解析OPS输出中的结构化信息。
        """
        parse_prompt = f"""分析以下OPS运营经理的任务拆解输出，提取工作流阶段信息。

OPS输出：
{ops_output}

请以JSON格式输出工作流阶段，格式如下：
{{
  "phases": [
    {{
      "phase": 2,
      "name": "阶段名称",
      "agents": ["GP", "MSA"],
      "parallel": true
    }},
    {{
      "phase": 3,
      "name": "阶段名称",
      "agents": ["RBM-JP", "L10N"],
      "parallel": false
    }}
  ]
}}

注意：
- 阶段1（OPS命题解析）已经完成，从阶段2开始
- agent代号必须是以下之一：OPS, GP, MSA, RBM-NAEU, RBM-JP, RBM-KR, RBM-SEA, RBM-TH, RBM-HMT, RBM-LATAM, SMM, IM, CD, MM, L10N
- 如果OPS提到"RBM-NA/EU"或"RBM-NA"或"RBM-EU"，统一用"RBM-NAEU"
- 最后一个阶段应该是OPS整合交付
- 如果多个agent可以同时工作，设parallel为true
- 只输出JSON，不要其他内容"""

        import json
        try:
            result = await self.claude.call_agent(
                system_prompt="你是一个JSON解析助手，只输出合法的JSON。",
                user_message=parse_prompt,
                model="claude-sonnet-4-20250514",
                max_tokens=2000,
                temperature=0.1,
            )
            # 提取JSON
            json_match = re.search(r'\{[\s\S]*\}', result)
            if json_match:
                data = json.loads(json_match.group())
                for p in data.get("phases", []):
                    # 验证agent代号
                    valid_agents = []
                    for a in p["agents"]:
                        resolved = resolve_agent_code(a)
                        if resolved:
                            valid_agents.append(resolved)
                    if valid_agents:
                        await self.ctx.add_phase(
                            workflow_id,
                            p["phase"],
                            p.get("name", f"阶段{p['phase']}"),
                            valid_agents,
                            parallel=p.get("parallel", False),
                        )
            else:
                # 解析失败，使用默认工作流
                await self._build_default_phases(workflow_id)
        except Exception as e:
            print(f"⚠️ OPS输出解析失败: {e}，使用默认工作流")
            await self._build_default_phases(workflow_id)

    async def _build_default_phases(self, workflow_id: str):
        """构建默认标准工作流阶段"""
        await self.ctx.add_phase(workflow_id, 2, "基础层", ["GP", "MSA"], parallel=True)
        await self.ctx.add_phase(workflow_id, 3, "策略层", ["RBM-NAEU", "RBM-JP", "L10N"])
        await self.ctx.add_phase(workflow_id, 4, "执行层", ["SMM", "IM", "CD", "MM"], parallel=True)
        await self.ctx.add_phase(workflow_id, 5, "整合交付", ["OPS"])

    # ══════════════════════════════════════
    # 消息格式化
    # ══════════════════════════════════════

    def _format_agent_message(
        self,
        agent_code: str,
        agent_name: str,
        emoji: str,
        content: str,
        workflow_id: str,
    ) -> str:
        """格式化Agent在群内的发言"""
        # Telegram消息长度限制4096字符
        max_len = 3800
        if len(content) > max_len:
            content = content[:max_len] + "\n\n...[内容过长，已截断。使用 /full 查看完整输出]"

        return (
            f"【{agent_code}】{agent_name}\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"{emoji} 工作流 #{workflow_id}\n\n"
            f"{content}\n"
            f"━━━━━━━━━━━━━━━━━━━"
        )

    # ══════════════════════════════════════
    # 总监反馈处理
    # ══════════════════════════════════════

    async def handle_feedback(self, workflow_id: str, feedback: str, target_agents: list[str] = None):
        """处理总监对方案的反馈，触发相关角色重做"""
        wf = await self.ctx.get_workflow(workflow_id)
        if not wf:
            return

        if not target_agents:
            # 如果没指定角色，默认让OPS处理
            target_agents = ["OPS"]

        # 更新总监备注
        wf.shared_knowledge.setdefault("director_notes", []).append(f"反馈：{feedback}")
        await self.ctx.update_workflow(wf)

        # 添加反馈阶段
        next_phase = len(wf.phases) + 1
        await self.ctx.add_phase(
            wf.workflow_id, next_phase, "总监反馈修改",
            target_agents,
            parallel=len(target_agents) > 1,
        )

        wf.status = "in_progress"
        await self.ctx.update_workflow(wf)
        await self.ctx.set_phase_status(wf.workflow_id, next_phase, "in_progress")

        feedback_directive = f"总监反馈修改意见：{feedback}\n\n请基于原方案进行调整。"

        if len(target_agents) > 1:
            await self._parallel_call_agents(
                wf.workflow_id, target_agents, next_phase,
                directive=feedback_directive,
            )
        else:
            for agent_code in target_agents:
                await self._call_agent(
                    wf.workflow_id, agent_code, next_phase,
                    task_description=f"根据总监反馈修改方案：{feedback}",
                    user_message=feedback_directive,
                )

        wf = await self.ctx.get_workflow(wf.workflow_id)
        wf.status = "completed"
        await self.ctx.update_workflow(wf)
