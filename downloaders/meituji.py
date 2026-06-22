"""美图集 (photo.ihansen.org) 壁纸下载器。

无需注册/API Key，从美图集网站抓取高清壁纸。
数据流：精选页 → 提取 bg3000 高清图 URL → 下载 + MD5去重
"""

import logging
import random
import re
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import requests

from utils.metadata import add_record, get_all_hashes
from utils.image_utils import compute_hash_from_bytes

logger = logging.getLogger(__name__)

BASE_URL = "https://photo.ihansen.org"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
IMG_HEADERS = {
    **HEADERS,
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": "https://photo.ihansen.org/",
}

# 要抓取的页面（精选 + 热门分类）
PAGES = [
    "/today",              # 每日精选
    "/tag/bingcollect",    # 电脑壁纸
    "/tag/landscape",      # 自然风景
    "/tag/shouji",         # 手机壁纸
    "/tag/art",            # 艺术创作
]

# 从 HTML 中提取 static-ali 图片 URL（bg1440/bg3000 等）
RE_STATIC_IMG = re.compile(
    r'https?://static-ali\.ihansen\.org/app/bg(\d+)/([^"\'\s]+\.jpg)',
    re.IGNORECASE,
)


def _fetch_page_urls(page_path: str) -> List[str]:
    """抓取单个页面，返回所有高清图 URL（bg3000 优先，没有则 bg1440 提级）。"""
    url = BASE_URL + page_path
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        html = resp.text
    except requests.RequestException as e:
        logger.warning("美图集 抓取页面失败 %s: %s", page_path, str(e)[:80])
        return []

    # 收集所有图片：{image_id: {size: url}}
    img_map: dict = {}
    for match in RE_STATIC_IMG.finditer(html):
        size = int(match.group(1))
        img_id = match.group(2)
        img_url = f"https://static-ali.ihansen.org/app/bg{size}/{img_id}"
        if img_id not in img_map:
            img_map[img_id] = {}
        img_map[img_id][size] = img_url

    # 每个图片取最高分辨率版本
    results = []
    for img_id, sizes in img_map.items():
        # 优先 bg3000，其次最高可用分辨率
        if 3000 in sizes:
            results.append(sizes[3000])
        else:
            best_size = max(sizes.keys())
            results.append(sizes[best_size])

    logger.debug("美图集 %s 找到 %d 张图片", page_path, len(results))
    return results


def download_batch(output_dir: str, count: int = 3) -> List[str]:
    """下载多张美图集壁纸，返回成功的文件路径列表。

    特性：
    - 遍历精选页和热门分类页，提取高清图 URL
    - 自动选择最高分辨率（bg3000 或更高）
    - MD5 内容哈希去重
    """
    results = []
    existing_hashes = get_all_hashes(output_dir)
    today = datetime.now().strftime("%Y-%m-%d")
    success_count = 0
    max_attempts = count * 10

    # 收集所有候选图片 URL（去重）
    all_urls: List[str] = []
    for page_path in PAGES:
        urls = _fetch_page_urls(page_path)
        for u in urls:
            if u not in all_urls:
                all_urls.append(u)
        if len(all_urls) >= count * 5:
            break
        time.sleep(0.5)

    if not all_urls:
        logger.warning("美图集 未能从页面提取到任何图片 URL")
        return results

    random.shuffle(all_urls)
    logger.info("美图集 共找到 %d 张候选图片，开始下载", len(all_urls))

    for img_url in all_urls:
        if success_count >= count:
            break

        try:
            img_resp = requests.get(
                img_url, headers=IMG_HEADERS, timeout=30, allow_redirects=True
            )
            img_resp.raise_for_status()

            if len(img_resp.content) < 5000:
                logger.debug("美图集 图片太小 (%d bytes)，跳过", len(img_resp.content))
                continue

            # MD5 去重
            content_hash = compute_hash_from_bytes(img_resp.content)
            if content_hash in existing_hashes:
                logger.debug("美图集 内容重复，跳过")
                continue

            # 保存
            img_id = img_url.split("/")[-1]
            name_part = img_id.replace(".jpg", "")
            filename = f"meituji_{today}_{name_part}.jpg"
            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(img_resp.content)

            add_record(
                output_dir, filename, "meituji",
                img_url, "unknown",
                content_hash=content_hash,
                filepath=str(filepath)
            )
            existing_hashes.add(content_hash)
            results.append(str(filepath))
            success_count += 1
            logger.info(
                "美图集 壁纸已下载 (%d/%d): %s",
                success_count, count, filepath
            )
            time.sleep(0.8)

        except requests.RequestException as e:
            logger.warning("美图集 下载失败: %s — %s", img_url, str(e)[:80])
            continue
        except Exception as e:
            logger.error("美图集 未知错误: %s", str(e)[:80])
            continue

    if success_count < count:
        logger.warning(
            "美图集 下载未达目标: %d/%d",
            success_count, count
        )

    return results
