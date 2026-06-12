"""通过 SMTP 发送邮件（QQ邮箱 SSL 465）。"""

import logging
import os
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage

from dotenv import load_dotenv

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BASE_DIR, ".env"))

logger = logging.getLogger(__name__)

EMAIL = os.getenv("EMAIL", "")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "")
TO_EMAIL = os.getenv("TO_EMAIL", "")
SMTP_SERVER = "smtp.qq.com"
SMTP_PORT = 465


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


def send_email_with_attachments(
    csv_path: str,
    html_path: str,
    trend_text: str,
    news_count: int,
) -> bool:
    """发送邮件，正文为HTML格式，附带CSV和HTML报告附件。"""
    if not EMAIL or not EMAIL_PASSWORD or EMAIL.startswith("your_"):
        logger.error("邮箱配置不完整，请在 .env 中设置 EMAIL, EMAIL_PASSWORD, TO_EMAIL")
        return False

    date_str = datetime.now().strftime("%Y-%m-%d")
    trend_formatted = _md_to_html(trend_text)

    body_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"></head>
<body style="font-family: -apple-system, 'Microsoft YaHei', sans-serif; max-width: 700px; margin: 0 auto; padding: 20px; color: #333;">
  <h1 style="color:#1a73e8; border-bottom: 2px solid #1a73e8; padding-bottom: 10px;">AI 资讯日报 - {date_str}</h1>

  <p>您好，</p>
  <p>以下是今日 AI 行业资讯概览，共收录 <strong>{news_count}</strong> 条重要新闻。</p>

  <h2 style="color:#1a73e8;">📊 趋势分析</h2>
  <div style="background:#f5f7fa; padding: 16px; border-radius: 8px; line-height: 1.8;">
    {trend_formatted}
  </div>

  <h2 style="color:#1a73e8;">📎 附件说明</h2>
  <ul>
    <li><strong>AI资讯日报.csv</strong> — 今日所有新闻的结构化数据（标题、摘要、分类、重要性）</li>
    <li><strong>AI趋势报告.html</strong> — 格式化的趋势分析报告（可在浏览器中查看）</li>
  </ul>

  <hr style="border:none; border-top:1px solid #ddd; margin: 24px 0;">
  <p style="color:#999; font-size:13px; text-align:center;">
    本邮件由 AI 自动化 Pipeline 生成并发送 ｜ {date_str}
  </p>
</body>
</html>"""

    msg = EmailMessage()
    msg["Subject"] = f"AI 资讯日报 - {date_str}"
    msg["From"] = EMAIL
    msg["To"] = TO_EMAIL
    msg.set_content(body_html, subtype="html", charset="utf-8")

    for path in [csv_path, html_path]:
        try:
            with open(path, "rb") as f:
                content = f.read()
            filename = os.path.basename(path)
            msg.add_attachment(
                content,
                maintype="text",
                subtype="csv" if filename.endswith(".csv") else "html",
                filename=filename,
            )
        except FileNotFoundError:
            logger.warning("附件文件不存在，跳过: %s", path)

    try:
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, timeout=30) as server:
            server.login(EMAIL, EMAIL_PASSWORD)
            server.send_message(msg)
        logger.info("邮件发送成功: %s -> %s", EMAIL, TO_EMAIL)
        return True
    except smtplib.SMTPException as e:
        logger.error("邮件发送失败: %s", e)
        return False
