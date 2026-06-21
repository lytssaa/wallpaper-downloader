"""Bing 每日壁纸下载器（无需 API Key）。"""

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List

import requests

from utils.metadata import add_record, load_metadata

logger = logging.getLogger(__name__)

BING_API = "https://www.bing.com/HPImageArchive.aspx"
BING_BASE = "https://www.bing.com"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0.0.0 Safari/537.36")
}


def _get_bing_images(mkt: str = "zh-CN", days: int = 3) -> List[dict]:
    """获取 Bing 最近几天的壁纸列表。"""
    results = []
    try:
        for idx in range(days):
            params = {
                "format": "js",
                "idx": idx,
                "n": 1,
                "mkt": mkt,
            }
            resp = requests.get(BING_API, params=params, headers=HEADERS, timeout=8)
            resp.raise_for_status()
            data = resp.json()
            images = data.get("images", [])
            if images:
                image = images[0]
                base_url = image.get("url", "")
                if base_url:
                    results.append({
                        "url": BING_BASE + base_url,
                        "description": image.get("copyright", "").split("(")[0].strip(),
                        "resolution": _detect_resolution(BING_BASE + base_url),
                    })
    except requests.RequestException as e:
        logger.error("请求 Bing API 失败: %s", e)
    except (KeyError, IndexError, ValueError) as e:
        logger.error("解析 Bing API 响应失败: %s", e)
    return results


def download_batch(output_dir: str, mkt: str = "zh-CN", days: int = 3) -> List[str]:
    """下载 Bing 最近几天的壁纸（自动跳过已下载的）。"""
    results = []

    # 读取已有元数据，按文件名去重
    existing = load_metadata(output_dir)
    existing_files = {r.get("filename", "") for r in existing if r.get("source") == "bing"}

    images = _get_bing_images(mkt=mkt, days=days)
    today = datetime.now().strftime("%Y-%m-%d")

    for i, img in enumerate(images):
        try:
            url = img["url"]
            desc = img.get("description", "")

            # 日期偏移：idx=0 是今天，idx=1 是昨天，以此类推
            from datetime import timedelta
            img_date = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            filename = f"bing_{img_date}.jpg"

            if filename in existing_files:
                logger.info("Bing 壁纸已存在，跳过: %s", filename)
                continue

            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()

            if len(resp.content) < 5000:
                logger.warning("Bing 图片太小，跳过: %s", filename)
                continue

            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(resp.content)

            add_record(output_dir, filename, "bing", url, img.get("resolution", "1920x1080"))
            results.append(str(filepath))
            logger.info("Bing 壁纸已下载: %s (%s)", filepath, desc or "无描述")

            import time
            time.sleep(0.3)

        except requests.RequestException as e:
            logger.error("下载 Bing 壁纸失败 (第 %d 张): %s", i + 1, e)
            continue
        except Exception as e:
            logger.error("保存 Bing 图片失败: %s", e)
            continue

    return results


def download_today(output_dir: str, mkt: str = "zh-CN") -> Optional[str]:
    """兼容旧接口：下载今日 Bing 壁纸。"""
    results = download_batch(output_dir, mkt=mkt, days=1)
    return results[0] if results else None


def _detect_resolution(url: str) -> str:
    m = re.search(r"_(\d+x\d+)", url)
    return m.group(1) if m else "1920x1080"
