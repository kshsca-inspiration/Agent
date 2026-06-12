"""从 NewsAPI 拉取 AI 相关新闻。"""

import logging
import os
import time

import requests
from dotenv import load_dotenv

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, ".env"))

logger = logging.getLogger(__name__)

NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")
NEWS_API_URL = "https://newsapi.org/v2/everything"

KEYWORDS = "AI Agent OR LLM OR OpenAI"


def _build_params() -> dict:
    return {
        "q": KEYWORDS,
        "apiKey": NEWS_API_KEY,
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": 50,
    }


def fetch_news() -> list[dict]:
    """拉取最新 AI 相关英文新闻，返回原始文章列表。"""
    if not NEWS_API_KEY or NEWS_API_KEY.startswith("your_"):
        logger.error("NEWS_API_KEY 未配置，请在 .env 文件中设置有效的 API Key")
        raise ValueError("NEWS_API_KEY 未配置")

    params = _build_params()

    for attempt in range(2):
        try:
            resp = requests.get(NEWS_API_URL, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()

            if data.get("status") != "ok":
                logger.error("NewsAPI 返回异常状态: %s", data)
                return []

            articles = data.get("articles", [])
            logger.info("成功拉取 %d 篇新闻", len(articles))
            return articles

        except requests.exceptions.Timeout:
            logger.warning("NewsAPI 请求超时 (attempt %d/2)", attempt + 1)
        except requests.exceptions.RequestException as e:
            logger.warning("NewsAPI 请求失败 (attempt %d/2): %s", attempt + 1, e)

        if attempt < 1:
            time.sleep(3)

    logger.error("NewsAPI 请求失败，已达最大重试次数")
    return []
