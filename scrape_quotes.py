#!/usr/bin/env python3
"""Playwright で JavaScript 描画の名言を取得し、Markdown と画像に保存する。"""

import html
import logging
import random
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


TARGET_URL = "https://quotes.toscrape.com/js"
ROBOTS_URL = "https://quotes.toscrape.com/robots.txt"
USER_AGENT = "python-automation-scraper/1.0"
REQUEST_TIMEOUT_SECONDS = 15
PAGE_TIMEOUT_MILLISECONDS = 60000
MIN_DELAY_SECONDS = 1.0
MAX_DELAY_SECONDS = 3.0

logger = logging.getLogger("quotes_scraper")


class RobotsDisallowedError(Exception):
    """robots.txt で対象ページへのアクセスが禁止された場合の例外。"""


def validate_target_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "quotes.toscrape.com":
        raise ValueError(f"許可されていないURLです: {url}")


def load_robots_rules():
    response = requests.get(
        ROBOTS_URL,
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    if response.status_code == 404:
        logger.warning("robots.txt が見つからないため、禁止ルールなしとして扱います")
        lines = []
    else:
        response.raise_for_status()
        lines = response.text.splitlines()

    parser = RobotFileParser()
    parser.set_url(ROBOTS_URL)
    parser.parse(lines)
    return parser


def scrape_quotes():
    validate_target_url(TARGET_URL)
    robots = load_robots_rules()
    if not robots.can_fetch(USER_AGENT, TARGET_URL):
        raise RobotsDisallowedError(
            f"robots.txt によりアクセスが禁止されています: {TARGET_URL}"
        )

    quotes = []
    today = date.today().isoformat()
    markdown_path = Path(f"quotes_{today}.md")
    screenshot_path = Path(f"quotes_{today}.png")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            context = browser.new_context(user_agent=USER_AGENT)
            page = context.new_page()
            page.set_default_timeout(PAGE_TIMEOUT_MILLISECONDS)

            def throttle_requests(route):
                time.sleep(random.uniform(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))
                route.continue_()

            page.route("**/*", throttle_requests)
            response = page.goto(
                TARGET_URL,
                wait_until="domcontentloaded",
                timeout=PAGE_TIMEOUT_MILLISECONDS,
            )
            if response is not None and response.status >= 400:
                raise requests.exceptions.HTTPError(
                    f"対象ページが HTTP {response.status} を返しました: {TARGET_URL}"
                )

            page.locator(".quote").first.wait_for(state="visible")
            page.screenshot(path=str(screenshot_path), full_page=True)

            for quote_element in page.locator(".quote").all():
                text = quote_element.locator(".text").inner_text().strip()
                author = quote_element.locator(".author").inner_text().strip()
                quotes.append({"text": text, "author": author})

            context.close()
        finally:
            browser.close()

    if not quotes:
        raise ValueError("名言を取得できませんでした")

    lines = [
        "# 名言一覧",
        "",
        f"- 取得元: {TARGET_URL}",
        f"- 取得日: {today}",
        f"- 件数: {len(quotes)}",
        f"- スクリーンショット: {screenshot_path.name}",
        "",
        "| 名言 | 著者 |",
        "| --- | --- |",
    ]
    for quote in quotes:
        text = html.escape(quote["text"], quote=False).replace("|", "\\|")
        author = html.escape(quote["author"], quote=False).replace("|", "\\|")
        lines.append(f"| {text} | {author} |")
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    logger.info("%s 件の名言を %s に保存しました", len(quotes), markdown_path)
    logger.info("スクリーンショットを %s に保存しました", screenshot_path)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )
    try:
        scrape_quotes()
        return 0
    except requests.exceptions.ConnectionError as exc:
        logger.error("接続エラーが発生しました: %s", exc)
    except PlaywrightTimeoutError as exc:
        logger.error("ページ接続または描画がタイムアウトしました: %s", exc)
    except PlaywrightError as exc:
        logger.error("ブラウザ接続でエラーが発生しました: %s", exc)
    except requests.exceptions.RequestException as exc:
        logger.error("HTTPリクエストに失敗しました: %s", exc)
    except (OSError, ValueError, RobotsDisallowedError) as exc:
        logger.error("処理に失敗しました: %s", exc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
