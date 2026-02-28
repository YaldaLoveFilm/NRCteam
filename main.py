"""
洛克王国世界AI Agent团队 — 主入口
"""
import asyncio
import sys

from agents.bot_gateway import RocoAgentSystem


async def main():
    system = RocoAgentSystem()
    await system.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 程序已退出")
        sys.exit(0)
