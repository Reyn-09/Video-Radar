"""Free delivery outputs: Telegram Bot digest, Google Sheets Apps Script webhook, CSV & HTML."""
from __future__ import annotations

import csv
import datetime as dt
import html
from pathlib import Path
from typing import List

import requests

from scoring import VideoCandidate


def format_telegram_chunks(clips: List[VideoCandidate], preset_name: str, max_len: int = 3800) -> List[str]:
    """Build Telegram HTML messages safely split under the 4096-char limit."""
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    header = (
        f"<b>Viral Shorts Radar — {today}</b>\n"
        f"Preset: <code>{html.escape(preset_name)}</code> | Top {len(clips)} new clips\n\n"
    )
    chunks: List[str] = []
    current = header

    for idx, c in enumerate(clips, 1):
        dur = f"{int(c.duration_sec)}s" if c.duration_sec else "n/a"
        metric_lbl = "ups" if c.platform == "reddit" else "views"
        outlier = f" | {c.outlier_multiplier}x outlier" if c.outlier_multiplier else ""
        block = (
            f"<b>{idx}. [{c.viral_score:.0f}/100]</b> {html.escape(c.title[:90])}\n"
            f"   {c.platform.upper()} ({html.escape(c.source_name)}) | {dur} | "
            f"{c.views_or_upvotes:,} {metric_lbl} ({c.velocity_per_hr:,.0f}/hr{outlier})\n"
            f"   Format: <i>{html.escape(c.recommended_format)}</i>\n"
            f"   Hook: {html.escape(c.hook_starter)}\n"
            f"   <a href=\"{html.escape(c.url)}\">Open Original Clip</a>\n\n"
        )
        if len(current) + len(block) > max_len:
            chunks.append(current.strip())
            current = block
        else:
            current += block

    if current.strip():
        chunks.append(current.strip())
    return chunks


def send_telegram(clips: List[VideoCandidate], bot_token: str, chat_id: str, preset_name: str) -> None:
    if not bot_token or not chat_id:
        print("[telegram] Skipped (TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set).")
        return
    if not clips:
        print("[telegram] No new clips to send.")
        return

    api_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    for chunk in format_telegram_chunks(clips, preset_name):
        resp = requests.post(
            api_url,
            json={
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        resp.raise_for_status()
    print(f"[telegram] Sent {len(clips)} clips to chat {chat_id}.")


def send_google_sheets(clips: List[VideoCandidate], webhook_url: str) -> None:
    if not webhook_url:
        print("[gsheets] Skipped (GSHEET_WEBHOOK_URL not set).")
        return
    if not clips:
        print("[gsheets] No new clips to append.")
        return

    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    rows = [
        {
            "date": today,
            "score": c.viral_score,
            "niche": c.niche,
            "platform": c.platform,
            "source": c.source_name,
            "title": c.title,
            "duration_sec": int(c.duration_sec) if c.duration_sec else "",
            "views_or_upvotes": c.views_or_upvotes,
            "comments": c.comments,
            "velocity_per_hr": c.velocity_per_hr,
            "format": f"{c.text_status} | {c.recommended_format}",
            "hook_starter": c.hook_starter,
            "url": c.url,
            "status": "New",
        }
        for c in clips
    ]
    resp = requests.post(webhook_url, json={"rows": rows}, timeout=30, allow_redirects=True)
    if resp.status_code == 401:
        raise RuntimeError(
            "Google Sheets Webhook returned 401 Unauthorized. "
            "Open Apps Script -> Deploy -> Manage deployments -> Edit -> set Who has access = Anyone, "
            "and make sure GSHEET_WEBHOOK_URL ends with /exec (not /dev)."
        )
    resp.raise_for_status()
    print(f"[gsheets] Appended {len(rows)} rows to Google Sheet.")


def write_local_outputs(clips: List[VideoCandidate], data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    csv_path = data_dir / "latest_clips.csv"
    fieldnames = [
        "viral_score", "niche", "platform", "source_name", "title",
        "duration_sec", "views_or_upvotes", "comments", "velocity_per_hr",
        "outlier_multiplier", "text_status", "recommended_format", "hook_starter", "url",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for c in clips:
            writer.writerow({k: getattr(c, k) for k in fieldnames})

    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows_html = "\n".join(
        f"<tr><td><b>{c.viral_score:.0f}</b></td><td>{html.escape(c.niche)}</td>"
        f"<td>{html.escape(c.platform)} ({html.escape(c.source_name)})</td>"
        f"<td><a href='{html.escape(c.url)}' target='_blank'>{html.escape(c.title)}</a>"
        f"<br><small>{html.escape(c.hook_starter)}</small></td>"
        f"<td>{int(c.duration_sec) if c.duration_sec else '-'}s</td>"
        f"<td>{c.views_or_upvotes:,} ({c.velocity_per_hr:,.0f}/hr)</td></tr>"
        for c in clips
    )
    html_doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Viral Shorts Radar — {today}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1100px;margin:32px auto;padding:0 20px;color:#0f172a}}
table{{width:100%;border-collapse:collapse;margin-top:16px}}th,td{{padding:10px;border-bottom:1px solid #cbd5e1;text-align:left;vertical-align:top}}
th{{border-bottom:2px solid #0f172a;font-size:13px}}small{{color:#475569}}</style></head>
<body><h1>Viral Shorts Radar</h1><p>Updated {today} · {len(clips)} scored candidates</p>
<table><thead><tr><th>Score</th><th>Niche</th><th>Source</th><th>Clip &amp; Hook</th><th>Len</th><th>Velocity</th></tr></thead>
<tbody>{rows_html}</tbody></table></body></html>"""
    (data_dir / "latest_digest.html").write_text(html_doc, encoding="utf-8")
