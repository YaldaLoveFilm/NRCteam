"""
上下文管理器 — 维护工作流的完整上下文
使用Redis存储，支持持久化和跨进程访问
"""
import json
import time
import uuid
from typing import Optional
from dataclasses import dataclass, field, asdict

import redis.asyncio as aioredis

from config.settings import REDIS_URL, SUMMARY_TARGET_LENGTH


@dataclass
class AgentOutput:
    """单个Agent的输出"""
    agent_code: str
    content: str
    timestamp: str = ""
    summary: str = ""
    task_assignments: list = field(default_factory=list)

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class WorkflowPhase:
    """工作流的一个阶段"""
    phase: int
    name: str
    agents: list[str]
    status: str = "pending"  # pending, in_progress, completed
    parallel: bool = False
    outputs: dict[str, dict] = field(default_factory=dict)

    def is_complete(self) -> bool:
        if self.status == "completed":
            return True
        # 所有agent都有输出则完成
        return all(a in self.outputs for a in self.agents)


@dataclass
class Workflow:
    """完整的工作流状态"""
    workflow_id: str
    directive: str
    initiated_by: str
    status: str = "in_progress"  # in_progress, completed, paused
    current_phase: int = 1
    phases: list[dict] = field(default_factory=list)
    shared_knowledge: dict = field(default_factory=dict)
    created_at: str = ""
    workflow_type: str = "standard"  # standard, specialist, discussion, quick

    def __post_init__(self):
        if not self.created_at:
            self.created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class ContextManager:
    """上下文管理器"""

    def __init__(self):
        self.redis: Optional[aioredis.Redis] = None

    async def initialize(self):
        """初始化Redis连接"""
        self.redis = aioredis.from_url(REDIS_URL, decode_responses=True)
        await self.redis.ping()
        print("✅ 上下文管理器 Redis 连接成功")

    async def close(self):
        if self.redis:
            await self.redis.close()

    # ──────────────────────────────────────
    # 工作流生命周期管理
    # ──────────────────────────────────────

    async def create_workflow(
        self,
        directive: str,
        initiated_by: str,
        workflow_type: str = "standard",
        director_notes: list[str] = None,
    ) -> Workflow:
        """创建新工作流"""
        wf_id = f"wf_{time.strftime('%Y%m%d')}_{uuid.uuid4().hex[:6]}"
        wf = Workflow(
            workflow_id=wf_id,
            directive=directive,
            initiated_by=initiated_by,
            workflow_type=workflow_type,
            shared_knowledge={
                "director_notes": director_notes or [],
                "project_brief": "洛克王国世界（Roco Kingdom World）海外发行项目",
            }
        )
        await self._save_workflow(wf)
        # 记录为当前活跃工作流
        await self.redis.set("active_workflow", wf_id)
        return wf

    async def get_workflow(self, workflow_id: str) -> Optional[Workflow]:
        """获取工作流"""
        data = await self.redis.get(f"workflow:{workflow_id}")
        if not data:
            return None
        d = json.loads(data)
        return Workflow(**d)

    async def get_active_workflow(self) -> Optional[Workflow]:
        """获取当前活跃的工作流"""
        wf_id = await self.redis.get("active_workflow")
        if not wf_id:
            return None
        return await self.get_workflow(wf_id)

    async def update_workflow(self, wf: Workflow):
        """更新工作流"""
        await self._save_workflow(wf)

    async def _save_workflow(self, wf: Workflow):
        """保存工作流到Redis"""
        data = {
            "workflow_id": wf.workflow_id,
            "directive": wf.directive,
            "initiated_by": wf.initiated_by,
            "status": wf.status,
            "current_phase": wf.current_phase,
            "phases": wf.phases,
            "shared_knowledge": wf.shared_knowledge,
            "created_at": wf.created_at,
            "workflow_type": wf.workflow_type,
        }
        await self.redis.set(
            f"workflow:{wf.workflow_id}",
            json.dumps(data, ensure_ascii=False),
            ex=86400 * 7  # 7天过期
        )

    # ──────────────────────────────────────
    # 阶段与输出管理
    # ──────────────────────────────────────

    async def add_phase(
        self,
        workflow_id: str,
        phase_num: int,
        name: str,
        agents: list[str],
        parallel: bool = False,
    ):
        """向工作流添加一个阶段"""
        wf = await self.get_workflow(workflow_id)
        if not wf:
            return
        phase_data = {
            "phase": phase_num,
            "name": name,
            "agents": agents,
            "status": "pending",
            "parallel": parallel,
            "outputs": {},
        }
        wf.phases.append(phase_data)
        await self._save_workflow(wf)

    async def set_phase_status(self, workflow_id: str, phase_num: int, status: str):
        """设置阶段状态"""
        wf = await self.get_workflow(workflow_id)
        if not wf:
            return
        for p in wf.phases:
            if p["phase"] == phase_num:
                p["status"] = status
                break
        if status == "in_progress":
            wf.current_phase = phase_num
        await self._save_workflow(wf)

    async def save_agent_output(
        self,
        workflow_id: str,
        phase_num: int,
        agent_code: str,
        content: str,
        summary: str = "",
        task_assignments: list = None,
    ):
        """保存Agent的输出"""
        wf = await self.get_workflow(workflow_id)
        if not wf:
            return

        output_data = {
            "content": content,
            "summary": summary,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "task_assignments": task_assignments or [],
        }

        for p in wf.phases:
            if p["phase"] == phase_num:
                p["outputs"][agent_code] = output_data
                # 检查该阶段是否全部完成
                if all(a in p["outputs"] for a in p["agents"]):
                    p["status"] = "completed"
                break

        await self._save_workflow(wf)

        # 同时单独存储完整输出（用于全文检索）
        await self.redis.set(
            f"output:{workflow_id}:{agent_code}",
            json.dumps(output_data, ensure_ascii=False),
            ex=86400 * 7
        )

    # ──────────────────────────────────────
    # 上下文注入（给Agent构建上下文）
    # ──────────────────────────────────────

    async def build_agent_context(
        self,
        workflow_id: str,
        target_agent: str,
        task_description: str = "",
        use_summaries: bool = True,
    ) -> str:
        """
        为目标Agent构建上下文注入内容。
        包含总监命题、前置Agent的输出、当前任务描述。
        """
        wf = await self.get_workflow(workflow_id)
        if not wf:
            return ""

        lines = []
        lines.append("[工作流上下文 — 由编排层自动注入，请勿忽略]")
        lines.append("")
        lines.append(f"当前工作流：{wf.workflow_id}")
        lines.append(f"总监命题：{wf.directive}")

        notes = wf.shared_knowledge.get("director_notes", [])
        if notes:
            lines.append(f"总监补充说明：{'；'.join(notes)}")

        if task_description:
            lines.append(f"\n你当前的任务：{task_description}")

        # 收集前置阶段的输出
        lines.append("\n前置角色已完成的输出（供你参考和引用）：")

        from config.settings import AGENT_DEFINITIONS
        agent_name_map = {d["code"]: d["name_cn"] for d in AGENT_DEFINITIONS}

        for phase in wf.phases:
            if phase["status"] != "completed":
                continue
            for agent_code, output in phase["outputs"].items():
                if agent_code == target_agent:
                    continue  # 不注入自己的输出
                name = agent_name_map.get(agent_code, agent_code)
                content_to_inject = output.get("summary", "") if use_summaries and output.get("summary") else output.get("content", "")
                if content_to_inject:
                    lines.append(f"\n---【{agent_code}】{name}的输出---")
                    lines.append(content_to_inject)

        lines.append("\n---")
        lines.append("请基于以上上下文完成你的任务。如果你需要其他角色的补充输入，请在输出末尾标注\"需要@XX提供：具体需要什么\"。")

        return "\n".join(lines)

    # ──────────────────────────────────────
    # 状态查询
    # ──────────────────────────────────────

    async def get_workflow_status_text(self, workflow_id: str) -> str:
        """生成工作流状态文本"""
        wf = await self.get_workflow(workflow_id)
        if not wf:
            return "❌ 未找到工作流"

        status_icons = {
            "completed": "✅",
            "in_progress": "🔄",
            "pending": "⬜",
            "paused": "⏸️",
        }

        lines = []
        lines.append(f"🔄 工作流 #{wf.workflow_id} 进度更新")
        lines.append("━━━━━━━━━━━━━━━━━━━")

        for phase in wf.phases:
            icon = status_icons.get(phase["status"], "⬜")
            agents_str = " + ".join(phase["agents"])
            lines.append(f"{icon} 阶段{phase['phase']} {phase['name']} - {agents_str}")

            # 如果进行中，显示已完成的子任务
            if phase["status"] == "in_progress":
                for a in phase["agents"]:
                    if a in phase.get("outputs", {}):
                        lines.append(f"   ✅ {a} 已完成")
                    else:
                        lines.append(f"   ⏳ {a} 进行中...")

        lines.append("━━━━━━━━━━━━━━━━━━━")
        lines.append(f"工作流状态：{wf.status}")

        return "\n".join(lines)
