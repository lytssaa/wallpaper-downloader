"""Unsplash/Picsum 壁纸下载器（无需注册）。

使用 picsum.photos（免费、无 API Key）提供高质量随机图片。
保留 unsplash 名称以保持接口一致。
"""

import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, List

import requests

from utils.metadata import add_record, load_metadata

logger = logging.getLogger(__name__)

PICSUM_BASE = "https://picsum.photos"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0.0.0 Safari/537.36"),
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def _download_single(url: str, timeout: int = 20) -> Optional[bytes]:
    """下载单张图片，带重试。"""
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
            resp.raise_for_status()
            if len(resp.content) >= 5000:
                return resp.content
            logger.warning("图片太小，跳过 (attempt %d)", attempt + 1)
        except requests.RequestException as e:
            logger.warning("下载失败 (attempt %d): %s", attempt + 1, str(e)[:60])
            if attempt < 2:
                time.sleep(2 * (attempt + 1))  # 递增等待
    return None


def download_batch(output_dir: str, count: int = 3,
                   category: str = "random",
                   resolution: str = "1280x720") -> List[str]:
    """一次下载多张随机壁纸，返回成功的文件路径列表。"""
    results = []
    used_filenames = set()

    # 读取已有元数据，按文件名去重
    existing = load_metadata(output_dir)
    for r in existing:
        fname = r.get("filename", "")
        if fname:
            used_filenames.add(fname)

    w, h = resolution.split("x")
    today = datetime.now().strftime("%Y-%m-%d")
    attempts = 0
    success_count = 0

    while success_count < count and attempts < count * 5:
        attempts += 1
        try:
            # 生成随机 URL，每次请求都会得到不同的图片
            # 使用图片 ID 方式获取指定尺寸，更稳定
            img_id = random.randint(1, 1084)  # picsum 有超过 1000 张图片
            url = f"{PICSUM_BASE}/id/{img_id}/{w}/{h}"

            content = _download_single(url, timeout=20)
            if content is None:
                continue

            # 生成唯一文件名
            filename = f"unsplash_{today}_{random.randint(100000, 999999)}.jpg"
            attempts2 = 0
            while filename in used_filenames and attempts2 < 10:
                filename = f"unsplash_{today}_{random.randint(100000, 999999)}.jpg"
                attempts2 += 1

            if filename in used_filenames:
                continue
            used_filenames.add(filename)

            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(content)

            add_record(output_dir, filename, "unsplash", url, resolution)
            results.append(str(filepath))
            success_count += 1
            logger.info("Picsum 壁纸已下载 (%d/%d): %s", success_count, count, filepath)

            time.sleep(0.5)

        except Exception as e:
            logger.error("处理图片失败 (attempt %d): %s", attempts, str(e)[:60])
            continue

    return results


def download_random(output_dir: str, category: str = "random",
                    resolution: str = "1280x720") -> Optional[str]:
    """兼容旧接口：下载一张随机壁纸。"""
    results = download_batch(output_dir, count=1, category=category, resolution=resolution)
    return results[0] if results else None
