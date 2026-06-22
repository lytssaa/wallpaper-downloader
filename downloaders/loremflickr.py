"""LoremFlickr 随机壁纸下载器（无需 API Key）。

使用 loremflickr.com 提供的免费随机高质量图片。
支持多种主题分类：nature, city, abstract, animals 等。
"""

import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import List

import requests

from utils.metadata import add_record, load_metadata, get_all_hashes
from utils.image_utils import compute_hash_from_bytes

logger = logging.getLogger(__name__)

LOREMFLICK_BASE = "https://loremflickr.com"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0.0.0 Safari/537.36"),
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
}


def download_batch(output_dir: str, count: int = 3,
                   category: str = "nature") -> List[str]:
    """一次下载多张随机壁纸，返回成功的文件路径列表。

    特性：
    - MD5 内容哈希去重（同一张图不会重复下载）
    """
    results = []

    # 读取已有元数据和哈希
    existing_hashes = get_all_hashes(output_dir)
    existing_files = {r.get("filename", "") for r in load_metadata(output_dir)}

    today = datetime.now().strftime("%Y-%m-%d")
    attempts = 0
    success_count = 0
    duplicate_skip = 0  # 统计跳过的重复图片数
    max_attempts = count * 8  # 增加重试次数以应对重复

    while success_count < count and attempts < max_attempts:
        attempts += 1
        try:
            # 请求 4K 尺寸获取高质量原图（loremflickr 会按比例返回高清图）
            url = f"{LOREMFLICK_BASE}/3840/2160/{category}?random={random.randint(1, 99999)}"

            resp = requests.get(url, headers=HEADERS, timeout=25, allow_redirects=True)
            resp.raise_for_status()

            if len(resp.content) < 5000:
                logger.warning("LoremFlickr 图片太小，跳过 (attempt %d)", attempts)
                continue

            # MD5 内容去重（核心：同一张图不同文件名不会重复下载）
            content_hash = compute_hash_from_bytes(resp.content)
            if content_hash in existing_hashes:
                duplicate_skip += 1
                logger.debug("LoremFlickr 内容重复 (%d/%d attempts)，跳过",
                             duplicate_skip, attempts)
                continue

            # 生成唯一文件名
            filename = f"loremflickr_{today}_{random.randint(100000, 999999)}.jpg"
            retries = 0
            while filename in existing_files and retries < 20:
                filename = f"loremflickr_{today}_{random.randint(100000, 999999)}.jpg"
                retries += 1

            if filename in existing_files:
                continue
            existing_files.add(filename)

            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(resp.content)

            # 记录元数据（传入 filepath 自动读取尺寸）
            add_record(output_dir, filename, "loremflickr", url, "unknown",
                       content_hash=content_hash, filepath=str(filepath))
            existing_hashes.add(content_hash)
            results.append(str(filepath))
            success_count += 1
            logger.info("LoremFlickr 壁纸已下载 (%d/%d): %s", success_count, count, filepath)

            time.sleep(0.8)

        except requests.RequestException as e:
            logger.warning("下载 LoremFlickr 失败 (attempt %d): %s",
                           attempts, str(e)[:80])
            time.sleep(1)
            continue
        except Exception as e:
            logger.error("保存 LoremFlickr 图片失败: %s", str(e)[:80])
            continue

    if duplicate_skip > 0:
        logger.info("LoremFlickr 共跳过 %d 张重复图片（MD5 去重）", duplicate_skip)
    if success_count < count:
        logger.warning("LoremFlickr 下载未达到目标: %d/%d（attempts=%d）",
                       success_count, count, attempts)

    return results
