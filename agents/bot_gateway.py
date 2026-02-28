"""
Telegram Bot Gateway — 15个独立bot的统一管理入口
每个Agent对应一个独立的Telegram Bot，在同一个群内以不同身份发言
"""
import asyncio
import logging
from typing import Optional

from telegram import Update, Bot
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from config.settings import (
    load_agent_configs,
    CLAUDE_API_KEY,
    AUTHORIZED_CHAT_ID,
    DIRECTOR_USER_IDS,
    AGENT_DEFINITIONS,
)
from core.context_manager import ContextManager
from core.claude_client import ClaudeClient
from core.workflow_engine import WorkflowEngine
from core.router import MessageRouter

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


class RocoAgentSystem:
    """洛克王国世界AI Agent团队系统"""

    def __init__(self):
        self.context_manager = ContextManager()
        self.claude_client = ClaudeClient()
        self.router = MessageRouter()
        self.workflow_engine: Optional[WorkflowEngine] = None

        # Agent代号 → Telegram Bot实例
        self.agent_bots: dict[str, Bot] = {}
        # 主bot的Application（OPS用于监听消息）
        self.main_app: Optional[Application] = None
        # 所有agent的Application
        self.apps: list[Application] = []
        # 授权的群组ID
        self.chat_id: Optional[int] = None

    async def initialize(self):
        """初始化系统"""
        logger.info("🚀 洛克王国世界AI Agent团队启动中...")

        # 1. 初始化上下文管理器
        await self.context_manager.initialize()

        # 2. 初始化工作流引擎
        self.workflow_engine = WorkflowEngine(
            context_manager=self.context_manager,
            claude_client=self.claude_client,
            send_message=self._send_message_to_group,
        )

        # 3. 加载并初始化所有Telegram Bot
        configs = load_agent_configs()
        if not configs:
            raise RuntimeError("❌ 没有有效的Agent配置，请检查环境变量")

        for config in configs:
            app = Application.builder().token(config.telegram_token).build()
            self.agent_bots[config.code] = app.bot
            self.apps.append(app)

            # 第一个bot（OPS）作为主bot，负责监听消息
            if config.code == "OPS":
                self.main_app = app
                self._register_handlers(app)

            logger.info(f"  ✅ {config.code} ({config.name_cn}) Bot 已加载")

        if AUTHORIZED_CHAT_ID:
            self.chat_id = int(AUTHORIZED_CHAT_ID)

        logger.info(f"✅ 系统初始化完成，共加载 {len(self.agent_bots)} 个Agent Bot")

    def _register_handlers(self, app: Application):
        """为主bot注册消息处理器"""
        # 命令处理
        app.add_handler(CommandHandler("start", self._handle_start))
        app.add_handler(CommandHandler("ask", self._handle_ask))
        app.add_handler(CommandHandler("discuss", self._handle_discuss))
        app.add_handler(CommandHandler("quick", self._handle_quick))
        app.add_handler(CommandHandler("status", self._handle_status))
        app.add_handler(CommandHandler("pause", self._handle_pause))
        app.add_handler(CommandHandler("resume", self._handle_resume))
        app.add_handler(CommandHandler("feedback", self._handle_feedback))
        app.add_handler(CommandHandler("export", self._handle_export))
        app.add_handler(CommandHandler("help", self._handle_help))

        # 普通消息处理（非命令）
        app.add_handler(MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            self._handle_message,
        ))

    # ══════════════════════════════════════
    # 权限检查
    # ══════════════════════════════════════

    def _is_authorized(self, update: Update) -> bool:
        """检查消息是否来自授权的总监"""
        user_id = str(update.effective_user.id)
        # 如果没设置总监ID，允许所有人
        if not DIRECTOR_USER_IDS or DIRECTOR_USER_IDS == [""]:
            return True
        return user_id in DIRECTOR_USER_IDS

    def _get_chat_id(self, update: Update) -> int:
        """获取聊天ID"""
        if self.chat_id:
            return self.chat_id
        return update.effective_chat.id

    # ══════════════════════════════════════
    # 命令处理器
    # ══════════════════════════════════════

    async def _handle_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /start [命题] — 启动新工作流"""
        if not self._is_authorized(update):
            return

        text = " ".join(context.args) if context.args else ""
        if not text:
            await update.message.reply_text(
                "请提供工作命题。\n用法：/start 洛克王国世界日本市场发行方案"
            )
            return

        # 记录群组ID
        if not self.chat_id:
            self.chat_id = update.effective_chat.id

        await update.message.reply_text(f"📋 收到命题，正在启动标准工作流...\n\n命题：{text}")

        # 异步执行工作流（不阻塞消息响应）
        asyncio.create_task(
            self.workflow_engine.start_standard_workflow(
                directive=text,
                director_id=str(update.effective_user.id),
            )
        )

    async def _handle_ask(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /ask @角色 [问题] — 单独询问某个角色"""
        if not self._is_authorized(update):
            return

        text = " ".join(context.args) if context.args else ""
        if not text:
            await update.message.reply_text(
                "请指定角色和问题。\n用法：/ask @MSA 日本市场竞品分析"
            )
            return

        if not self.chat_id:
            self.chat_id = update.effective_chat.id

        parsed = self.router.parse_message(text)
        target_agents = parsed["target_agents"]

        if not target_agents:
            await update.message.reply_text(
                "请指定至少一个角色。\n可用角色：OPS, GP, MSA, RBM-NAEU, RBM-JP, RBM-KR, RBM-SEA, RBM-TH, RBM-HMT, RBM-LATAM, SMM, IM, CD, MM, L10N"
            )
            return

        agents_str = ", ".join(target_agents)
        await update.message.reply_text(f"📋 已收到，正在让 {agents_str} 处理...\n\n问题：{parsed['content']}")

        asyncio.create_task(
            self.workflow_engine.start_specialist_workflow(
                directive=parsed["content"],
                target_agents=target_agents,
                director_id=str(update.effective_user.id),
            )
        )

    async def _handle_discuss(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /discuss [话题] — 启动讨论型工作流"""
        if not self._is_authorized(update):
            return

        text = " ".join(context.args) if context.args else ""
        if not text:
            await update.message.reply_text("请提供讨论话题。\n用法：/discuss 海外首发应该先打日本还是北美？")
            return

        if not self.chat_id:
            self.chat_id = update.effective_chat.id

        relevant_agents = self.router.determine_relevant_agents(text)
        agents_str = ", ".join(relevant_agents)
        await update.message.reply_text(f"💬 启动团队讨论...\n参与角色：{agents_str}\n\n话题：{text}")

        asyncio.create_task(
            self.workflow_engine.start_discussion_workflow(
                directive=text,
                agents=relevant_agents,
                director_id=str(update.effective_user.id),
            )
        )

    async def _handle_quick(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /quick [问题] — 启动快速决策型工作流"""
        if not self._is_authorized(update):
            return

        text = " ".join(context.args) if context.args else ""
        if not text:
            await update.message.reply_text("请提供决策问题。\n用法：/quick 首发市场选日本还是北美？")
            return

        if not self.chat_id:
            self.chat_id = update.effective_chat.id

        relevant_agents = self.router.determine_relevant_agents(text)
        agents_str = ", ".join(relevant_agents)
        await update.message.reply_text(f"⚡ 启动快速决策...\n参与角色：{agents_str}\n\n问题：{text}")

        asyncio.create_task(
            self.workflow_engine.start_quick_workflow(
                directive=text,
                agents=relevant_agents,
                director_id=str(update.effective_user.id),
            )
        )

    async def _handle_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /status — 查看当前工作流进度"""
        if not self._is_authorized(update):
            return

        wf = await self.context_manager.get_active_workflow()
        if not wf:
            await update.message.reply_text("当前没有活跃的工作流。")
            return

        status_text = await self.context_manager.get_workflow_status_text(wf.workflow_id)
        await update.message.reply_text(status_text)

    async def _handle_pause(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /pause — 暂停当前工作流"""
        if not self._is_authorized(update):
            return

        wf = await self.context_manager.get_active_workflow()
        if not wf:
            await update.message.reply_text("当前没有活跃的工作流。")
            return

        wf.status = "paused"
        await self.context_manager.update_workflow(wf)
        await update.message.reply_text(f"⏸️ 工作流 #{wf.workflow_id} 已暂停。")

    async def _handle_resume(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /resume — 恢复当前工作流"""
        if not self._is_authorized(update):
            return

        wf = await self.context_manager.get_active_workflow()
        if not wf:
            await update.message.reply_text("当前没有暂停的工作流。")
            return

        if wf.status != "paused":
            await update.message.reply_text(f"工作流 #{wf.workflow_id} 状态为 {wf.status}，不需要恢复。")
            return

        wf.status = "in_progress"
        await self.context_manager.update_workflow(wf)
        await update.message.reply_text(f"▶️ 工作流 #{wf.workflow_id} 已恢复，继续执行...")

        asyncio.create_task(
            self.workflow_engine._advance_workflow(wf.workflow_id)
        )

    async def _handle_feedback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /feedback [意见] — 对当前方案提出修改意见"""
        if not self._is_authorized(update):
            return

        text = " ".join(context.args) if context.args else ""
        if not text:
            await update.message.reply_text("请提供修改意见。\n用法：/feedback MM的日本CPI预算太保守了")
            return

        wf = await self.context_manager.get_active_workflow()
        if not wf:
            await update.message.reply_text("当前没有活跃的工作流。")
            return

        if not self.chat_id:
            self.chat_id = update.effective_chat.id

        # 从反馈中解析目标角色
        parsed = self.router.parse_message(text)
        target_agents = parsed["target_agents"] if parsed["target_agents"] else None

        agents_str = ", ".join(target_agents) if target_agents else "OPS（自动分配）"
        await update.message.reply_text(f"📝 已收到反馈，正在通知 {agents_str} 进行修改...\n\n反馈：{text}")

        asyncio.create_task(
            self.workflow_engine.handle_feedback(
                workflow_id=wf.workflow_id,
                feedback=text,
                target_agents=target_agents,
            )
        )

    async def _handle_export(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /export — 导出当前工作流的所有输出"""
        if not self._is_authorized(update):
            return

        wf = await self.context_manager.get_active_workflow()
        if not wf:
            await update.message.reply_text("当前没有活跃的工作流。")
            return

        # 组装完整输出
        lines = []
        lines.append(f"📋 工作流 #{wf.workflow_id} 完整输出")
        lines.append(f"命题：{wf.directive}")
        lines.append(f"状态：{wf.status}")
        lines.append("=" * 40)

        name_map = {d["code"]: d["name_cn"] for d in AGENT_DEFINITIONS}

        for phase in wf.phases:
            lines.append(f"\n■ 阶段{phase['phase']}：{phase['name']} [{phase['status']}]")
            lines.append("-" * 30)
            for agent_code, output in phase.get("outputs", {}).items():
                name = name_map.get(agent_code, agent_code)
                lines.append(f"\n【{agent_code}】{name}")
                lines.append(output.get("content", "（无输出）"))

        full_text = "\n".join(lines)

        # Telegram消息长度限制，超长时分段发送
        if len(full_text) <= 4000:
            await update.message.reply_text(full_text)
        else:
            # 分段发送
            chunks = [full_text[i:i+4000] for i in range(0, len(full_text), 4000)]
            for i, chunk in enumerate(chunks):
                await update.message.reply_text(f"📄 第{i+1}/{len(chunks)}部分\n\n{chunk}")

    async def _handle_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /help — 显示帮助信息"""
        help_text = (
            "🤖 洛克王国世界AI Agent团队\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            "📋 可用命令：\n"
            "/start [命题] — 启动标准工作流（全链路）\n"
            "/ask @角色 [问题] — 单独询问某个角色\n"
            "/discuss [话题] — 启动团队讨论\n"
            "/quick [问题] — 快速决策（每人限200字）\n"
            "/status — 查看当前工作流进度\n"
            "/pause — 暂停当前工作流\n"
            "/resume — 恢复当前工作流\n"
            "/feedback [意见] — 对方案提出修改\n"
            "/export — 导出完整输出\n"
            "/help — 显示此帮助\n\n"
            "👥 团队成员：\n"
            "OPS 运营经理 | GP 游戏策划 | MSA 市场分析\n"
            "RBM-NAEU 北美/欧洲 | RBM-JP 日本 | RBM-KR 韩国\n"
            "RBM-SEA 东南亚 | RBM-TH 泰国 | RBM-HMT 港澳台\n"
            "RBM-LATAM 拉美\n"
            "SMM 社媒 | IM 网红 | CD 创意 | MM 媒介 | L10N 本地化\n\n"
            "💡 也可以直接发送命题，系统自动启动标准工作流。"
        )
        await update.message.reply_text(help_text)

    # ══════════════════════════════════════
    # 普通消息处理
    # ══════════════════════════════════════

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理非命令的普通消息"""
        if not self._is_authorized(update):
            return

        text = update.message.text
        if not text:
            return

        if not self.chat_id:
            self.chat_id = update.effective_chat.id

        parsed = self.router.parse_message(text)

        if parsed["type"] == "mention" and parsed["target_agents"]:
            # 提到了特定角色 → 专项型
            agents_str = ", ".join(parsed["target_agents"])
            await update.message.reply_text(
                f"📋 已收到，正在让 {agents_str} 处理...\n\n问题：{parsed['content']}"
            )
            asyncio.create_task(
                self.workflow_engine.start_specialist_workflow(
                    directive=parsed["content"],
                    target_agents=parsed["target_agents"],
                    director_id=str(update.effective_user.id),
                )
            )
        elif parsed["workflow_type"] == "discussion":
            # 包含讨论关键词
            relevant_agents = self.router.determine_relevant_agents(text)
            agents_str = ", ".join(relevant_agents)
            await update.message.reply_text(
                f"💬 启动团队讨论...\n参与角色：{agents_str}\n\n话题：{text}"
            )
            asyncio.create_task(
                self.workflow_engine.start_discussion_workflow(
                    directive=text,
                    agents=relevant_agents,
                    director_id=str(update.effective_user.id),
                )
            )
        elif parsed["workflow_type"] == "quick":
            # 包含快速决策关键词
            relevant_agents = self.router.determine_relevant_agents(text)
            agents_str = ", ".join(relevant_agents)
            await update.message.reply_text(
                f"⚡ 启动快速决策...\n参与角色：{agents_str}\n\n问题：{text}"
            )
            asyncio.create_task(
                self.workflow_engine.start_quick_workflow(
                    directive=text,
                    agents=relevant_agents,
                    director_id=str(update.effective_user.id),
                )
            )
        else:
            # 默认 → 标准工作流
            await update.message.reply_text(
                f"📋 收到命题，正在启动标准工作流...\n\n命题：{text}"
            )
            asyncio.create_task(
                self.workflow_engine.start_standard_workflow(
                    directive=text,
                    director_id=str(update.effective_user.id),
                )
            )

    # ══════════════════════════════════════
    # 消息发送
    # ══════════════════════════════════════

    async def _send_message_to_group(self, agent_code: str, text: str):
        """
        通过对应Agent的bot向群内发送消息。
        这是传给WorkflowEngine的回调函数。
        """
        if not self.chat_id:
            logger.error("❌ 无法发送消息：chat_id未设置")
            return

        bot = self.agent_bots.get(agent_code)
        if not bot:
            # 如果该agent没有对应bot，用OPS的bot发送
            bot = self.agent_bots.get("OPS")
            if not bot:
                logger.error(f"❌ 找不到 {agent_code} 或 OPS 的Bot实例")
                return

        try:
            # Telegram消息长度限制4096字符
            if len(text) <= 4096:
                await bot.send_message(chat_id=self.chat_id, text=text)
            else:
                # 分段发送
                chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
                for i, chunk in enumerate(chunks):
                    if i > 0:
                        chunk = f"（续 {i+1}/{len(chunks)}）\n{chunk}"
                    await bot.send_message(chat_id=self.chat_id, text=chunk)
                    await asyncio.sleep(0.5)  # 避免发送过快
        except Exception as e:
            logger.error(f"❌ {agent_code} 发送消息失败: {e}")

    # ══════════════════════════════════════
    # 启动与停止
    # ══════════════════════════════════════

    async def run(self):
        """启动整个系统"""
        await self.initialize()

        if not self.main_app:
            raise RuntimeError("❌ 主Bot（OPS）未初始化")

        logger.info("🚀 系统启动完成！正在监听消息...")

        # 初始化所有bot（用于发送消息）
        for code, bot in self.agent_bots.items():
            if code != "OPS":  # OPS的bot由Application管理
                await bot.initialize()

        # 启动主bot的轮询
        await self.main_app.initialize()
        await self.main_app.start()
        await self.main_app.updater.start_polling(drop_pending_updates=True)

        # 保持运行
        try:
            while True:
                await asyncio.sleep(1)
        except (KeyboardInterrupt, SystemExit):
            logger.info("🛑 收到停止信号，正在关闭...")
        finally:
            await self.shutdown()

    async def shutdown(self):
        """关闭系统"""
        if self.main_app:
            await self.main_app.updater.stop()
            await self.main_app.stop()
            await self.main_app.shutdown()

        for code, bot in self.agent_bots.items():
            if code != "OPS":
                try:
                    await bot.shutdown()
                except Exception:
                    pass

        await self.context_manager.close()
        logger.info("✅ 系统已安全关闭")
