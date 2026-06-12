"""Agent-Pipeline — AI Agent 增强的资讯自动化工作流。

核心特点：
- 确定性工作流骨架（定时拉取→处理→输出）
- Agent 决策节点（重要性评估→工具调用→深度分析）
- ChromaDB 记忆模块（历史检索→话题趋势感知）
- 调试审计 JSON 记录每次决策细节

用法：
  python main.py --run-once            # 执行一次
  python main.py --run-once --debug    # 执行一次 + 详细日志
  python main.py --inspect-memory      # 查看 ChromaDB 记忆库状态
  python main.py                       # 持续运行（每天 9:00）
"""

import glob
import logging
import os
import sys
import time
from datetime import datetime, timedelta

import schedule
from dotenv import load_dotenv

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, ".env"))

from fetch_news import fetch_news
from process_news import process_news
from agent import agent_process, save_audit_log
from analyze_trend import analyze_trend
from generate_files import generate_csv, generate_html
from send_email import send_email_with_attachments
from memory import store_daily_news, inspect_memory, show_memory_samples


def setup_logging(debug: bool = False) -> None:
    """日志：INFO 级别；debug 模式时 agent/memory 模块输出 DEBUG 级别。"""
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG if debug else logging.INFO)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = logging.FileHandler("pipeline.log", encoding="utf-8")
    fh.setLevel(logging.DEBUG if debug else logging.INFO)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.DEBUG if debug else logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)


log = logging.getLogger(__name__)


def _cleanup_old_files(subdir: str, pattern: str, keep_days: int = 7):
    """清理超过 keep_days 天的旧生成文件。"""
    cutoff = datetime.now() - timedelta(days=keep_days)
    for filepath in glob.glob(os.path.join(subdir, pattern)):
        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
            if mtime < cutoff:
                os.remove(filepath)
                log.info("清理旧文件: %s", os.path.basename(filepath))
        except OSError:
            pass


def run_pipeline(debug: bool = False) -> list[dict]:
    """执行完整的 Agent 增强 Pipeline 流程。返回处理后的 news_list。"""
    log.info("=" * 60)
    log.info("Agent-Pipeline 开始执行 - %s", datetime.now().isoformat())

    news_list: list[dict] = []

    try:
        # ── 阶段 1: 数据采集 ──
        log.info("[阶段 1/6] 数据采集：NewsAPI 拉取新闻")
        articles = fetch_news()
        if not articles:
            log.warning("未拉取到新闻，本次流程结束")
            return news_list

        # ── 阶段 2: 结构化处理（含重要性评分）──
        log.info("[阶段 2/6] 结构化处理：LLM 提取 + 重要性评分")
        news_list = process_news(articles)
        if not news_list:
            log.warning("新闻处理后无有效条目，本次流程结束")
            return news_list

        # ── 阶段 3: Agent 决策 + 工具调用 + 记忆检索 ──
        log.info("[阶段 3/6] Agent 决策：评分 → 工具调用 → 深度分析 + 记忆检索")
        news_list = agent_process(news_list, debug=debug)

        # ── 阶段 4: 趋势分析（含记忆上下文）──
        log.info("[阶段 4/6] 趋势分析：LLM 综合分析（含话题趋势）")
        trend_text = analyze_trend(news_list)

        # ── 阶段 5: 生成报告 ──
        log.info("[阶段 5/6] 报告生成：CSV + HTML")
        date_str = datetime.now().strftime("%Y%m%d")
        csv_path = generate_csv(news_list, f"AI资讯日报_{date_str}.csv")
        html_path = generate_html(trend_text, news_list, f"AI趋势报告_{date_str}.html")

        # ── 阶段 6: 分发 + 记忆存储 + 审计 ──
        log.info("[阶段 6/6] 邮件分发 + 记忆存储 + 审计日志")
        send_email_with_attachments(csv_path, html_path, trend_text, len(news_list))

        today = datetime.now().strftime("%Y-%m-%d")
        store_daily_news(news_list, today)

        # 保存 Agent 决策调试审计文件
        save_audit_log(f"debug_audit_{date_str}.json")

        # 清理 7 天前的旧文件（CSV/HTML/审计JSON）
        _cleanup_old_files(".", "AI资讯日报_*.csv", keep_days=7)
        _cleanup_old_files(".", "AI趋势报告_*.html", keep_days=7)
        _cleanup_old_files(".", "debug_audit_*.json", keep_days=7)

        log.info("Agent-Pipeline 执行完成 ✓")

    except ValueError as e:
        log.error("配置错误: %s", e)
    except Exception:
        log.exception("Pipeline 执行异常")

    log.info("=" * 60)
    return news_list


def cmd_inspect():
    """--inspect-memory 命令：查看 ChromaDB 记忆库状态。"""
    print("\n" + "=" * 50)
    print("  ChromaDB 记忆库状态")
    print("=" * 50)

    info = inspect_memory()
    if "error" in info:
        print(f"错误: {info['error']}")
        return

    print(f"  总记录数: {info['total']}")
    print(f"  最早记录: {info['oldest']}")
    print(f"  最新记录: {info['newest']}")
    print(f"\n  按日期分布:")
    for date, count in info.get("by_date", {}).items():
        bar = "█" * min(count, 30)
        print(f"    {date}: {bar} {count} 条")

    print(f"\n  最近样本:")
    print("-" * 50)
    show_memory_samples(5)
    print()


def main() -> None:
    # 解析参数
    debug = "--debug" in sys.argv
    run_once = "--run-once" in sys.argv
    inspect_mem = "--inspect-memory" in sys.argv

    setup_logging(debug=debug)

    # ── 记忆库排查模式 ──
    if inspect_mem:
        cmd_inspect()
        return

    log.info("Agent-Pipeline 启动（Agent 决策 + 工具调用 + ChromaDB 记忆）")
    if debug:
        log.info("调试模式已开启 — 将输出详细决策日志并保存审计 JSON")

    if run_once:
        run_pipeline(debug=debug)
        return

    # ── 持续运行模式 ──
    run_pipeline(debug=debug)

    schedule.every().day.at("09:00").do(run_pipeline)
    log.info("定时任务已设置: 每天 09:00 执行")

    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    main()
