#!/usr/bin/env python3
"""Books to Scrape の書籍情報を取得して Markdown に保存する。"""

import html
import logging
import random
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://books.toscrape.com/"
ROBOTS_URL = urljoin(BASE_URL, "/robots.txt")
USER_AGENT = "python-automation-scraper/1.0"
REQUEST_TIMEOUT_SECONDS = 15
MIN_DELAY_SECONDS = 1.0
MAX_DELAY_SECONDS = 3.0

logger = logging.getLogger("books_scraper")


class RobotsDisallowedError(Exception):
    """robots.txt でアクセスが禁止された場合の例外。"""


class PoliteHttpClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.has_requested = False

    def get(self, url):
        if self.has_requested:
            time.sleep(random.uniform(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))
        response = self.session.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
        self.has_requested = True
        return response

    def close(self):
        self.session.close()


def load_robots_rules(client):
    response = client.get(ROBOTS_URL)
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


def validate_target_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "books.toscrape.com":
        raise ValueError(f"許可されていないURLです: {url}")


def extract_books(soup):
    books = []
    for card in soup.select("article.product_pod"):
        title_element = card.select_one("h3 a")
        price_element = card.select_one("p.price_color")
        availability_element = card.select_one("p.instock.availability")
        if not (title_element and price_element and availability_element):
            logger.warning("必要な書籍情報を取得できないカードをスキップしました")
            continue

        title = title_element.get("title") or title_element.get_text(strip=True)
        books.append(
            {
                "title": title,
                "price": price_element.get_text(strip=True),
                "availability": availability_element.get_text(" ", strip=True),
            }
        )
    return books


def scrape_books(client, robots):
    books = []
    current_url = BASE_URL
    visited_urls = set()

    while current_url and current_url not in visited_urls:
        validate_target_url(current_url)
        if not robots.can_fetch(USER_AGENT, current_url):
            raise RobotsDisallowedError(
                f"robots.txt によりアクセスが禁止されています: {current_url}"
            )

        visited_urls.add(current_url)
        response = client.get(current_url)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        books.extend(extract_books(soup))

        next_link = soup.select_one("li.next a[href]")
        current_url = (
            urljoin(current_url, next_link["href"]) if next_link else None
        )

    return books


def markdown_cell(value):
    escaped = html.escape(value, quote=False)
    return escaped.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def render_markdown(books):
    lines = [
        "# 書籍一覧",
        "",
        f"- 取得元: {BASE_URL}",
        f"- 取得日: {date.today().isoformat()}",
        f"- 件数: {len(books)}",
        "",
        "| タイトル | 価格 | 在庫状況 |",
        "| --- | --- | --- |",
    ]
    for book in books:
        lines.append(
            "| "
            + " | ".join(
                markdown_cell(book[field])
                for field in ("title", "price", "availability")
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )
    client = PoliteHttpClient()
    try:
        robots = load_robots_rules(client)
        books = scrape_books(client, robots)
        if not books:
            logger.error("書籍情報を取得できませんでした")
            return 1

        output_path = Path(f"books_{date.today().isoformat()}.md")
        output_path.write_text(render_markdown(books), encoding="utf-8")
        logger.info("%s 件の書籍情報を %s に保存しました", len(books), output_path)
        return 0
    except RobotsDisallowedError as exc:
        logger.error("%s", exc)
        return 1
    except requests.exceptions.ConnectionError as exc:
        logger.error("接続エラーが発生しました: %s", exc)
        return 1
    except requests.exceptions.RequestException as exc:
        logger.error("HTTPリクエストに失敗しました: %s", exc)
        return 1
    except (OSError, ValueError) as exc:
        logger.error("処理に失敗しました: %s", exc)
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
