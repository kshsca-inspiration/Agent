"""生成 AI资讯日报.csv 和 AI趋势报告.html。"""

import csv
import logging
import re
from datetime import datetime

logger = logging.getLogger(__name__)


def _md_to_html(text: str) -> str:
    """将 DeepSeek 返回的 Markdown 文本转换为 HTML。"""
    lines = text.strip().split("\n")
    result = []
    list_items = []
    i = 0

    def flush_list():
        nonlocal list_items
        if list_items:
            result.append("<ul>")
            for li in list_items:
                result.append(f"  <li>{li}</li>")
            result.append("</ul>")
            list_items = []

    while i < len(lines):
        line = lines[i].strip()

        if not line:
            flush_list()
            i += 1
            continue

        if line.startswith("## "):
            flush_list()
            result.append(f"<h2>{line[3:]}</h2>")
            i += 1
            continue

        if line.startswith("### "):
            flush_list()
            result.append(f"<h3>{line[4:]}</h3>")
            i += 1
            continue

        if re.match(r"^[-*]\s", line):
            list_items.append(line[2:])
            i += 1
            continue

        flush_list()
        result.append(f"<p>{line}</p>")
        i += 1

    flush_list()

    html = "\n".join(result)
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)
    return html


def generate_csv(news_list: list[dict], output_path: str = "AI资讯日报.csv") -> str:
    """生成 CSV 日报文件，包含重要性评分和话题趋势标注。"""
    fieldnames = [
        "title_cn", "summary", "category", "importance",
        "importance_score", "trend_hint", "source", "url", "published_at",
    ]
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for item in news_list:
            writer.writerow(item)

    logger.info("CSV 日报已生成: %s (%d 条)", output_path, len(news_list))
    return output_path


def generate_html(trend_text: str, news_list: list[dict], output_path: str = "AI趋势报告.html") -> str:
    """生成 HTML 趋势报告，包含深度分析、话题趋势标注。"""
    date_str = datetime.now().strftime("%Y-%m-%d")
    total = len(news_list)
    score_high = sum(1 for n in news_list if n.get("importance_score", 0) >= 4)
    score_mid = sum(1 for n in news_list if n.get("importance_score", 0) == 3)
    score_low = sum(1 for n in news_list if n.get("importance_score", 0) <= 2)
    new_topics = sum(1 for n in news_list if n.get("is_new_topic", True))
    deep_count = sum(1 for n in news_list if n.get("deep_analysis"))

    trend_html = _md_to_html(trend_text)

    # 深度分析卡片
    deep_items = [n for n in news_list if n.get("deep_analysis")]
    deep_html = ""
    if deep_items:
        cards = []
        for item in deep_items:
            search_links = ""
            for sr in item.get("search_results", [])[:2]:
                search_links += f'<a href="{sr["url"]}" style="color:#1a73e8;font-size:12px;">{sr["title"][:30]}...</a> | '
            search_links = search_links.rstrip(" | ")

            cards.append(f"""<div style="background:white; padding:16px; border-radius:8px; margin-bottom:12px; box-shadow:0 2px 6px rgba(0,0,0,0.06); border-left:4px solid #1a73e8;">
  <h4 style="margin:0 0 4px 0; color:#333;">{item.get('title_cn', '')}</h4>
  <p style="color:#666; font-size:14px; line-height:1.7;">{item.get('deep_analysis', '')}</p>
  <p style="color:#999; font-size:12px; margin-top:8px;">🔍 联网搜索: {search_links}</p>
</div>""")

        deep_html = f"""
<h2 style="color:#1a73e8; margin-top:30px;">🔬 深度分析（共 {deep_count} 条）</h2>
<p style="color:#999;font-size:13px;">以下新闻经 Agent 评估为高重要性，已自动触发联网搜索并生成深度分析。</p>
{"".join(cards)}
"""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AI趋势报告 - {date_str}</title>
<style>
  body {{ font-family: -apple-system, "Microsoft YaHei", sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; background: #f5f7fa; color: #333; }}
  h1 {{ text-align: center; color: #1a73e8; border-bottom: 3px solid #1a73e8; padding-bottom: 12px; }}
  h2 {{ color: #1a73e8; }}
  .summary {{ display: flex; justify-content: center; gap: 16px; margin: 20px 0; flex-wrap: wrap; }}
  .stat {{ text-align: center; padding: 12px 16px; background: white; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); min-width: 80px; }}
  .stat .num {{ font-size: 28px; font-weight: bold; color: #1a73e8; }}
  .stat .label {{ font-size: 12px; color: #666; margin-top: 4px; }}
  .trend {{ background: white; padding: 24px; border-radius: 10px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); line-height: 1.8; }}
  .footer {{ text-align: center; color: #999; margin-top: 30px; font-size: 13px; }}
  a {{ text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
</style>
</head>
<body>
<h1>🤖 AI 行业趋势报告</h1>
<p style="text-align:center;color:#666;">
  {date_str} ｜ 共 {total} 条 AI 资讯
  ｜ 🆕 新话题 {new_topics} 个
  ｜ 🔬 深度分析 {deep_count} 条
</p>
<div class="summary">
  <div class="stat"><div class="num">{score_high}</div><div class="label">高重要性 (≥4)</div></div>
  <div class="stat"><div class="num">{score_mid}</div><div class="label">中等 (3)</div></div>
  <div class="stat"><div class="num">{score_low}</div><div class="label">低重要性 (≤2)</div></div>
  <div class="stat"><div class="num">{new_topics}</div><div class="label">🆕 新话题</div></div>
</div>

<div class="trend">{trend_html}</div>

{deep_html}

<div class="footer">
  本报告由 AI Agent Pipeline 自动生成 ｜ {date_str}<br>
  <span style="font-size:11px;">含 LLM 决策节点 · 工具调用（联网搜索）· ChromaDB 记忆检索</span>
</div>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    logger.info("HTML 趋势报告已生成: %s", output_path)
    return output_path
