#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════
# 洛克王国世界AI Agent团队 — 快速设置脚本
# ═══════════════════════════════════════════════════════
set -e

echo "🎮 洛克王国世界AI Agent团队 — 环境设置"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# 检查Docker
if ! command -v docker &> /dev/null; then
    echo "❌ Docker 未安装。请先安装 Docker："
    echo "   https://docs.docker.com/get-docker/"
    exit 1
fi

if ! command -v docker compose &> /dev/null && ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose 未安装。请先安装 Docker Compose。"
    exit 1
fi

echo "✅ Docker 和 Docker Compose 已检测到"

# 创建.env
if [ ! -f .env ]; then
    cp .env.example .env
    echo "📝 已创建 .env 文件，请编辑并填入你的配置："
    echo "   nano .env"
    echo ""
    echo "你需要填入："
    echo "  1. Claude API Key"
    echo "  2. Telegram群组ID"
    echo "  3. 你的Telegram User ID"
    echo "  4. 15个Bot的Token"
    echo ""
    echo "填完后运行：docker compose up -d"
else
    echo "✅ .env 文件已存在"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📋 后续步骤："
echo "  1. 编辑 .env 填入所有配置"
echo "  2. 运行 docker compose up -d 启动服务"
echo "  3. 在Telegram群中将所有15个bot加入群组"
echo "  4. 在群中发送 /help 查看可用命令"
echo "  5. 发送 /start [命题] 启动第一个工作流"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
