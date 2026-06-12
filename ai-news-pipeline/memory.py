"""记忆模块：基于 ChromaDB 的历史新闻向量存储与检索。"""

import logging
import os
from datetime import datetime, timedelta

import chromadb
from chromadb.config import Settings

logger = logging.getLogger(__name__)

_MEMORY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chroma_db")


def _get_client():
    return chromadb.PersistentClient(path=_MEMORY_DIR)


def _get_collection():
    client = _get_client()
    return client.get_or_create_collection(
        name="news_memory",
        metadata={"hnsw:space": "cosine"},
    )


def store_daily_news(news_list: list[dict], date_str: str | None = None):
    """将当日新闻摘要存入向量数据库。"""
    if not news_list:
        return

    date_str = date_str or datetime.now().strftime("%Y-%m-%d")
    collection = _get_collection()

    docs, ids, metadatas = [], [], []
    for idx, item in enumerate(news_list):
        title = item.get("title_cn", "")
        summary = item.get("summary", "")
        doc = f"{title}。{summary}"
        docs.append(doc)
        ids.append(f"{date_str}_{idx}")
        metadatas.append({
            "date": date_str,
            "title": title,
            "category": item.get("category", ""),
            "importance": item.get("importance", ""),
        })

    collection.add(documents=docs, ids=ids, metadatas=metadatas)
    logger.info("记忆存储完成: %s, %d 条记录", date_str, len(news_list))


def retrieve_similar(query: str, n_results: int = 3) -> list[dict]:
    """检索与当前新闻最相似的历史记录。"""
    try:
        collection = _get_collection()
        if collection.count() == 0:
            return []
        results = collection.query(query_texts=[query], n_results=n_results)
        items = []
        for i in range(len(results["ids"][0])):
            items.append({
                "id": results["ids"][0][i],
                "document": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "distance": results["distances"][0][i] if results["distances"] else None,
            })
        return items
    except Exception as e:
        logger.warning("记忆检索失败: %s", e)
        return []


def clean_old_memory(days: int = 7):
    """清理超过 N 天的旧记录，保持记忆库在 7 天范围内。"""
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        collection = _get_collection()
        all_data = collection.get()
        if not all_data["ids"]:
            return
        to_delete = [
            mid for mid, meta in zip(all_data["ids"], all_data["metadatas"])
            if meta.get("date", "") < cutoff
        ]
        if to_delete:
            collection.delete(ids=to_delete)
            logger.info("清理过期记忆: %d 条 (早于 %s)", len(to_delete), cutoff)
    except Exception as e:
        logger.warning("记忆清理失败: %s", e)


def inspect_memory() -> dict:
    """
    查看记忆库全貌，方便调试。
    返回：总条数、按日期分组统计、最近 7 天各有多少条。
    """
    try:
        collection = _get_collection()
        count = collection.count()
        if count == 0:
            return {"total": 0, "by_date": {}, "oldest": None, "newest": None}

        all_data = collection.get()
        by_date: dict[str, int] = {}
        dates = []
        for meta in all_data["metadatas"]:
            d = meta.get("date", "unknown")
            by_date[d] = by_date.get(d, 0) + 1
            dates.append(d)

        dates_sorted = sorted(set(dates))
        return {
            "total": count,
            "by_date": dict(sorted(by_date.items())),
            "oldest": dates_sorted[0] if dates_sorted else None,
            "newest": dates_sorted[-1] if dates_sorted else None,
        }
    except Exception as e:
        return {"error": str(e)}


def show_memory_samples(n: int = 5):
    """打印记忆库中最近的一些样本，用于排查检索质量。"""
    try:
        collection = _get_collection()
        if collection.count() == 0:
            print("记忆库为空")
            return

        all_data = collection.get()
        print(f"记忆库共 {len(all_data['ids'])} 条记录，显示最近 {min(n, len(all_data['ids']))} 条：\n")
        # 按 id（含日期）逆序
        items = sorted(
            zip(all_data["ids"], all_data["documents"], all_data["metadatas"]),
            key=lambda x: x[0], reverse=True,
        )
        for i, (mid, doc, meta) in enumerate(items[:n]):
            print(f"  [{meta.get('date', '?')}] {meta.get('title', '无标题')[:40]}")
            print(f"    分类={meta.get('category', '?')} | 重要性={meta.get('importance', '?')}")
            if i < n - 1:
                print()
    except Exception as e:
        print(f"记忆查看失败: {e}")
