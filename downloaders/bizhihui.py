"""壁纸汇 (bizhihui.com) 壁纸下载器。

无需注册/API Key，从壁纸汇网站抓取高清壁纸。
数据流：随机列表页 → 随机详情页 → 提取原图URL → 下载 + MD5去重
"""

import logging
import random
import re
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import requests

from utils.metadata import add_record, load_metadata, get_all_hashes
from utils.image_utils import compute_hash_from_bytes

logger = logging.getLogger(__name__)

BASE_URL = "https://www.bizhihui.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# 已知页面范围（page/50+ 无内容）
MAX_PAGE = 45

# 列表页提取详情链接的正则
RE_DETAIL_LINK = re.compile(r'href="(https://www\.bizhihui\.com/p/\d+\.html)"')

# 详情页提取大图 src 的正则
RE_MAIN_IMG = re.compile(
    r'<img[^>]*class="[^"]*img-lightbox[^"]*"[^>]*src="([^"]+)"'
)


def _fetch_listing_links(page: int) -> List[str]:
    """抓取指定列表页，返回所有详情页链接。"""
    url = f"{BASE_URL}/page/{page}/"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        links = RE_DETAIL_LINK.findall(resp.text)
        logger.debug("第 %d 页找到 %d 个详情链接", page, len(links))
        return links
    except requests.RequestException as e:
        logger.warning("抓取列表页第 %d 页失败: %s", page, str(e)[:80])
        return []


def _extract_original_url(detail_html: str) -> Optional[str]:
    """从详情页 HTML 提取原图直链（去掉缩略图后缀）。"""
    match = RE_MAIN_IMG.search(detail_html)
    if not match:
        return None

    thumb_url = match.group(1)
    # 去掉 -arthumbs 后缀 → 得到原图
    if "-arthumbs" in thumb_url:
        return thumb_url.replace("-arthumbs", "")
    return thumb_url


def _random_detail_page() -> Optional[str]:
    """随机获取一个详情页 URL。会尝试多页直到成功。"""
    pages = list(range(1, MAX_PAGE + 1))
    random.shuffle(pages)

    for page in pages:
        links = _fetch_listing_links(page)
        if links:
            return random.choice(links)
        time.sleep(0.3)

    return None


def download_batch(output_dir: str, count: int = 3) -> List[str]:
    """下载多张 bizhihui 壁纸，返回成功的文件路径列表。

    特性：
    - 随机遍历列表页，从不同详情页下载
    - MD5 内容哈希去重
    """
    results = []
    existing_hashes = get_all_hashes(output_dir)
    today = datetime.now().strftime("%Y-%m-%d")
    success_count = 0
    max_attempts = count * 8

    for attempt in range(max_attempts):
        if success_count >= count:
            break

        try:
            # 1. 随机获取一个详情页
            detail_url = _random_detail_page()
            if not detail_url:
                logger.warning("bizhihui 未能找到有效的详情页")
                continue

            # 2. 抓取详情页，提取原图 URL
            resp = requests.get(detail_url, headers=HEADERS, timeout=15)
            resp.raise_for_status()

            original_url = _extract_original_url(resp.text)
            if not original_url:
                logger.debug("未能从详情页提取图片: %s", detail_url)
                continue

            # 3. 下载原图
            img_headers = {**HEADERS, "Accept": "image/webp,image/apng,image/*,*/*;q=0.8"}
            img_resp = requests.get(
                original_url, headers=img_headers, timeout=30, allow_redirects=True
            )
            img_resp.raise_for_status()

            if len(img_resp.content) < 5000:
                logger.debug("bizhihui 图片太小 (%d bytes)，跳过", len(img_resp.content))
                continue

            # 4. MD5 去重
            content_hash = compute_hash_from_bytes(img_resp.content)
            if content_hash in existing_hashes:
                logger.debug("bizhihui 内容重复，跳过")
                continue

            # 5. 保存
            filename = f"bizhihui_{today}_{random.randint(100000, 999999)}.jpg"
            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(img_resp.content)

            add_record(
                output_dir, filename, "bizhihui",
                original_url, "unknown",
                content_hash=content_hash,
                filepath=str(filepath)
            )
            existing_hashes.add(content_hash)
            results.append(str(filepath))
            success_count += 1
            logger.info(
                "bizhihui 壁纸已下载 (%d/%d): %s ← %s",
                success_count, count, filepath, detail_url
            )

            time.sleep(1.0)  # 礼貌访问，避免被限流

        except requests.RequestException as e:
            logger.warning("bizhihui 下载失败 (attempt %d): %s", attempt + 1, str(e)[:80])
            continue
        except Exception as e:
            logger.error("bizhihui 未知错误: %s", str(e)[:80])
            continue

    if success_count < count:
        logger.warning(
            "bizhihui 下载未达目标: %d/%d（attempts=%d）",
            success_count, count, attempt + 1
        )

    return results
