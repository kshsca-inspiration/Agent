"""用 DeepSeek API 对新闻进行结构化处理并去重。"""

import json
import logging
import os
import time
from typing import Any

import requests
from dotenv import load_dotenv

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, ".env"))

logger = logging.getLogger(__name__)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"

SYSTEM_PROMPT = """你是一个专业的AI资讯编辑。对下一条英文新闻进行结构化处理，返回JSON格式（不要markdown代码块）：

{
  "title_cn": "中文标题（简洁准确，20字以内）",
  "summary": "一句话摘要（50字以内）",
  "category": "模型发布|行业动态|融资收购|政策监管|技术突破|产品应用",
  "importance": "高|中|低",
  "importance_score": 3
}

重要性评分标准（1-5）：
5 = 头部公司重大发布/政策变化/10亿美元以上融资
4 = 重要产品发布/技术突破/大额融资
3 = 中型公司动态/行业报告/新工具发布
2 = 小更新/一般报道/观点评论
1 = 无关内容/纯广告/重复信息

importance 字段与 importance_score 保持对应：高=4-5, 中=2-3, 低=1"""


def _call_deepseek(prompt: str, max_tokens: int = 500) -> str | None:
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": "deepseek-chat",
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }

    for attempt in range(2):
        try:
            resp = requests.post(DEEPSEEK_URL, headers=headers, json=body, timeout=60)
            resp.raise_for_status()
            result = resp.json()
            return result["choices"][0]["message"]["content"]
        except (requests.exceptions.RequestException, KeyError, IndexError, TypeError) as e:
            logger.warning("DeepSeek API 调用失败 (attempt %d/2): %s", attempt + 1, e)
            if attempt < 1:
                time.sleep(3)

    return None


def _parse_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:]) if lines[0].startswith("```") else text
        if text.endswith("```"):
            text = text[:-3]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        logger.warning("DeepSeek 返回内容无法解析为 JSON: %s", raw[:200])
        return None


def _deduplicate(news_list: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for item in news_list:
        key = item.get("title_cn", "")[:10]
        if key not in seen:
            seen.add(key)
            result.append(item)
    removed = len(news_list) - len(result)
    if removed > 0:
        logger.info("去重：移除 %d 篇重复新闻", removed)
    return result


def process_news(articles: list[dict]) -> list[dict]:
    """对每篇新闻用 DeepSeek 做结构化提取，然后去重。"""
    if not DEEPSEEK_API_KEY or DEEPSEEK_API_KEY.startswith("your_"):
        logger.error("DEEPSEEK_API_KEY 未配置，请在 .env 文件中设置有效的 API Key")
        raise ValueError("DEEPSEEK_API_KEY 未配置")

    processed = []
    for idx, article in enumerate(articles):
        title = article.get("title", "(无标题)")
        description = article.get("description", "") or ""
        source_name = article.get("source", {}).get("name", "未知来源") if isinstance(article.get("source"), dict) else "未知来源"  # fmt: skip
        url = article.get("url", "")

        prompt = f"标题: {title}\n来源: {source_name}\n简介: {description}\nURL: {url}"

        raw = _call_deepseek(prompt)
        if raw is None:
            logger.warning("[%d/%d] 跳过处理失败的新闻: %s", idx + 1, len(articles), title[:50])
            continue

        parsed = _parse_json(raw)
        if parsed is None:
            logger.warning("[%d/%d] 跳过解析失败的新闻: %s", idx + 1, len(articles), title[:50])
            continue

        parsed["url"] = url
        parsed["source"] = source_name
        parsed["published_at"] = article.get("publishedAt", "")
        processed.append(parsed)
        logger.info("[%d/%d] 已处理: %s", idx + 1, len(articles), parsed.get("title_cn", "")[:30])

    logger.info("结构化处理完成: %d/%d 条成功", len(processed), len(articles))
    return _deduplicate(processed)
