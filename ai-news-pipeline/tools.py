"""工具层：Agent 可调用的外部工具。"""

import logging
from duckduckgo_search import DDGS

logger = logging.getLogger(__name__)


def search_web(query: str, max_results: int = 3) -> list[dict]:
    """
    搜索工具：Agent 决策节点触发，用于获取高重要性新闻的更多上下文。

    Args:
        query: 搜索关键词（通常用新闻英文标题）
        max_results: 返回结果数

    Returns:
        [{title, url, snippet}, ...]
    """
    try:
        with DDGS() as ddgs:
            results = []
            for r in ddgs.text(query, max_results=max_results):
                results.append({
                    "title": r.get("title", ""),
                    "url": r.get("href", ""),
                    "snippet": r.get("body", ""),
                })
        logger.info("搜索工具返回 %d 条结果: %s", len(results), query[:50])
        return results
    except Exception as e:
        logger.warning("搜索工具调用失败: %s", e)
        return []
