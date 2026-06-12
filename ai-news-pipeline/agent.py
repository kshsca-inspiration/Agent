"""Agent 决策层：重要性评估 → 工具调用 → 深度分析。
每个决策节点输出调试审计记录，方便排查问题。
"""

import json
import logging
import os
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

from tools import search_web
from memory import retrieve_similar, clean_old_memory

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, ".env"))

logger = logging.getLogger(__name__)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"

DEEP_ANALYSIS_PROMPT = """你是一个资深的AI行业分析师。以下是关于一条重要新闻的搜索补充材料。

请基于原始新闻和搜索结果，写一段深度分析（80-120字），包括：
1. 这条新闻为什么重要
2. 与行业其他事件有什么关联
3. 可能带来的后续影响

输出纯文本，不要markdown格式。"""

# 全局审计日志
_audit_log: list[dict] = []


def get_audit_log() -> list[dict]:
    return _audit_log


def save_audit_log(filepath: str | None = None):
    """将 Agent 决策审计日志保存为 JSON 文件，便于回溯排查。"""
    if not filepath:
        date_str = datetime.now().strftime("%Y%m%d")
        filepath = f"debug_audit_{date_str}.json"
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(_audit_log, f, ensure_ascii=False, indent=2)
    logger.info("审计日志已保存: %s (%d 条记录)", filepath, len(_audit_log))
    _audit_log.clear()


def _call_llm(prompt: str, max_tokens: int = 600) -> str | None:
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": "deepseek-chat",
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }

    for attempt in range(2):
        try:
            resp = requests.post(DEEPSEEK_URL, headers=headers, json=body, timeout=90)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except (requests.exceptions.RequestException, KeyError, IndexError, TypeError) as e:
            logger.warning("LLM 调用失败 (attempt %d/2): %s", attempt + 1, e)
            if attempt < 1:
                time.sleep(3)
    return None


def score_importance(article: dict) -> int:
    """
    Agent 决策节点：对单条新闻做重要性评分（1-5）。
    5=头部公司重大发布/政策/10亿美元以上融资
    4=重要产品发布/技术突破/大额融资
    3=中型公司动态/行业报告
    2=小更新/一般报道  1=无关内容
    """
    title = article.get("title", "")
    desc = (article.get("description") or "")[:300]

    prompt = f"""请评估以下AI新闻的重要性，仅返回数字 1-5：

标题：{title}
简介：{desc}

评分标准：
5 = 头部公司重大发布/政策变化/10亿美元以上融资
4 = 重要产品发布/技术突破/大额融资
3 = 中型公司动态/行业报告
2 = 小更新/一般报道
1 = 无关内容

只输出数字："""

    raw = _call_llm(prompt, max_tokens=10)
    try:
        score = int(raw.strip()) if raw else 3
        return max(1, min(5, score))
    except (ValueError, AttributeError):
        return 3


def deep_analyze(item: dict, search_results: list[dict]) -> str | None:
    """对高重要性新闻做深度分析。"""
    if not search_results:
        return None

    context = "\n".join(
        f"- [{r['title']}]({r['url']}): {r['snippet']}"
        for r in search_results[:3]
    )

    prompt = f"""原始新闻：
标题：{item.get('title_cn', '')}
摘要：{item.get('summary', '')}

补充搜索材料：
{context}

{DEEP_ANALYSIS_PROMPT}"""

    return _call_llm(prompt, max_tokens=600)


def check_memory(item: dict) -> dict:
    """
    记忆检索：查询该新闻主题在历史中是否出现过。
    返回 {"is_new": bool, "matches": list, "trend_hint": str}
    """
    query = f"{item.get('title_cn', '')} {item.get('summary', '')}"
    similar = retrieve_similar(query, n_results=3)

    if not similar:
        return {"is_new": True, "matches": [], "trend_hint": "🆕 新话题"}

    close_matches = [s for s in similar if s.get("distance", 1) < 0.3]
    if close_matches:
        dates = sorted(set(s["metadata"].get("date", "") for s in close_matches))
        return {
            "is_new": False,
            "matches": close_matches,
            "trend_hint": f"📈 持续话题（曾在 {', '.join(dates)} 出现）",
        }

    return {"is_new": True, "matches": similar[:1], "trend_hint": "🆕 新话题"}


def agent_process(news_list: list[dict], debug: bool = False) -> list[dict]:
    """
    Agent 主流程：
    1. 重要性评分（使用 process_news 给的值或自行打分）
    2. 决策节点：分数 ≥ 4 → 搜索工具 → 深度分析
    3. 记忆检索 → 话题趋势标注
    """
    logger.info("Agent 决策开始，共 %d 条新闻", len(news_list))

    high_count = 0
    skipped_count = 0

    for idx, item in enumerate(news_list):
        title_cn = item.get("title_cn", "")[:40]

        # ── Step 1: 评分 ──
        score = item.get("importance_score")
        if score is None:
            score = score_importance({
                "title": item.get("title_cn", ""),
                "description": item.get("summary", ""),
            })
            item["importance_score"] = score

        # ── Step 2: 决策 + 工具调用 ──
        decision = {"triggered": False, "reason": f"评分 {score} < 阈值 4，跳过", "search_results": [], "deep_analysis": None}
        if score >= 4:
            high_count += 1
            search_query = title_cn[:50]
            logger.info("[Agent 决策] 评分 %d，触发搜索: %s", score, search_query)

            sr = search_web(search_query)
            decision["triggered"] = True
            decision["reason"] = f"评分 {score} ≥ 阈值 4，触发联网搜索"
            decision["search_results"] = sr[:3]
            decision["search_query"] = search_query

            if sr:
                item["search_results"] = sr[:3]
                deep = deep_analyze(item, sr)
                if deep:
                    item["deep_analysis"] = deep
                    decision["deep_analysis"] = deep[:100] + "…"
                    logger.info("[Agent] 深度分析完成: %s", search_query[:30])
                else:
                    decision["deep_analysis"] = None
                    logger.warning("[Agent] 深度分析失败: %s", search_query[:30])
            else:
                logger.warning("[Agent] 搜索无结果: %s", search_query[:30])
        else:
            skipped_count += 1

        # ── Step 3: 记忆检索 ──
        mem = check_memory(item)
        item["trend_hint"] = mem["trend_hint"]
        item["is_new_topic"] = mem["is_new"]

        # 审计记录
        audit_entry = {
            "index": idx + 1,
            "title_cn": title_cn,
            "importance_score": score,
            "old_importance": item.get("importance", ""),
            "decision": decision,
            "memory": {
                "is_new_topic": mem["is_new"],
                "trend_hint": mem["trend_hint"],
                "similar_matches": [
                    {"title": m["metadata"].get("title", ""), "date": m["metadata"].get("date", ""), "distance": m.get("distance")}
                    for m in mem.get("matches", [])[:3]
                ],
            },
        }
        _audit_log.append(audit_entry)

        if debug:
            logger.info(
                "  [%d/%d] 评分=%d | %s | 记忆=%s",
                idx + 1, len(news_list), score,
                "🔍搜索" if score >= 4 else "⏭跳过",
                mem["trend_hint"],
            )

    logger.info(
        "Agent 决策完成: %d 条触发深度分析, %d 条跳过, 审计日志 %d 条",
        high_count, skipped_count, len(_audit_log),
    )

    clean_old_memory(days=7)
    return news_list
