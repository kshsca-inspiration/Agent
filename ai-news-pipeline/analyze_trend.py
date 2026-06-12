"""用 DeepSeek API 分析新闻整体趋势。"""

import logging
import os
import time

import requests
from dotenv import load_dotenv

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, ".env"))

logger = logging.getLogger(__name__)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"


def _build_prompt(news_list: list[dict]) -> str:
    entries = []
    for item in news_list:
        trend_hint = item.get("trend_hint", "")
        entries.append(
            f"- [{item.get('category', '未分类')}|重要性:{item.get('importance_score', 3)}] "
            f"{item.get('title_cn', '(无标题)')}：{item.get('summary', '')}"
            f"{' ' + trend_hint if trend_hint else ''}"
        )
    news_text = "\n".join(entries)

    return f"""以下是今日AI领域的重要新闻列表（含话题趋势标注）：

{news_text}

请你作为资深AI行业分析师，对以上新闻进行趋势分析。注意每条新闻后面的话题标注（🆕新话题 / 📈持续话题），请在分析中体现话题的延续与变化。请严格按照以下格式输出（不要markdown代码块）：

## 今日AI三大核心趋势

### 趋势一
[标题]

[50-80字分析，说明趋势内容和代表性新闻]

### 趋势二
[标题]

[50-80字分析]

### 趋势三
[标题]

[50-80字分析]

## 话题热度变化

[2-3句话，对比历史数据说明哪些话题在升温、哪些在降温]

## 值得关注的公司

[2-4家公司，每家20-30字说明为什么值得关注]

## 行业影响判断

[80-120字，从投资、技术、政策或产业角度判断今日新闻对AI行业的影响]"""


def analyze_trend(news_list: list[dict]) -> str:
    """分析今日新闻整体趋势，返回格式化文本。"""
    if not news_list:
        logger.warning("没有新闻可供趋势分析")
        return "今日暂无AI新闻可供分析。"

    if not DEEPSEEK_API_KEY or DEEPSEEK_API_KEY.startswith("your_"):
        logger.error("DEEPSEEK_API_KEY 未配置")
        raise ValueError("DEEPSEEK_API_KEY 未配置")

    prompt = _build_prompt(news_list)
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": "deepseek-chat",
        "max_tokens": 1200,
        "messages": [{"role": "user", "content": prompt}],
    }

    for attempt in range(2):
        try:
            resp = requests.post(DEEPSEEK_URL, headers=headers, json=body, timeout=90)
            resp.raise_for_status()
            result = resp.json()
            trend_text = result["choices"][0]["message"]["content"]
            logger.info("趋势分析完成")
            return trend_text
        except (requests.exceptions.RequestException, KeyError, IndexError, TypeError) as e:
            logger.warning("趋势分析 API 调用失败 (attempt %d/2): %s", attempt + 1, e)
            if attempt < 1:
                time.sleep(3)

    logger.error("趋势分析失败，已达最大重试次数")
    return "趋势分析调用失败，请稍后重试。"
