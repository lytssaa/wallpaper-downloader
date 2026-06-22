"""通用爬虫下载器 — 基于正则配置驱动。

无需为每个壁纸站写专用下载器。只需提供：
  - listing_url_template: 列表页URL模板（{page} 占位符）
  - detail_regex: 从列表页提取详情链接的正则（必须含捕获组）
  - image_regex: 从详情页提取图片URL的正则（必须含捕获组）
  - image_transform: 图片URL变换规则（可选）

适用场景：绝大多数壁纸站（列表→详情→原图）的通用抓取。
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
}


def _apply_transform(url: str, transform_rules: Optional[str]) -> str:
    """对图片 URL 应用变换规则。

    支持规则（逗号分隔）：
      remove_suffix:XXX  → 去掉URL末尾的XXX（如 -arthumbs）
      replace:OLD>NEW    → 替换字符串
      strip_query        → 去掉 ? 后面的查询参数
    """
    if not transform_rules:
        return url

    result = url
    for rule in transform_rules.split(","):
        rule = rule.strip()
        if rule.startswith("remove_suffix:"):
            suffix = rule[len("remove_suffix:"):]
            result = result.replace(suffix, "")
        elif rule.startswith("replace:"):
            parts = rule[len("replace:"):].split(">", 1)
            if len(parts) == 2:
                result = result.replace(parts[0], parts[1])
        elif rule == "strip_query":
            result = result.split("?")[0]
    return result


def _fetch_listing_links(url: str, detail_regex: str) -> List[str]:
    """抓取列表页，返回匹配到的详情链接列表。"""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        links = re.findall(detail_regex, resp.text)
        # 如果捕获组返回的是元组，取第一个
        if links and isinstance(links[0], tuple):
            links = [l[0] for l in links]
        return links
    except requests.RequestException as e:
        logger.warning("抓取列表页失败: %s → %s", url, str(e)[:80])
        return []


def _extract_image(detail_url: str, image_regex: str,
                   image_transform: Optional[str]) -> Optional[str]:
    """从详情页提取图片URL（应用变换后返回）。"""
    try:
        resp = requests.get(detail_url, headers=HEADERS, timeout=15)
        resp.raise_for_status()

        html = resp.text

        # 优先用 image_regex 找所有匹配，然后智能筛选
        all_matches = re.findall(image_regex, html)
        if all_matches:
            # 如果捕获组返回的是元组，取第一个
            if isinstance(all_matches[0], tuple):
                all_matches = [m[0] for m in all_matches]

            # 智能筛选：优先选原图
            best_url = _pick_best_image(all_matches, detail_url)
            if best_url:
                img_url = _apply_transform(best_url, image_transform)
                # 处理相对路径
                if img_url.startswith("/"):
                    from urllib.parse import urljoin
                    img_url = urljoin(detail_url, img_url)
                return img_url

        # image_regex 匹配不到时，用通用方法找图片
        img_url = _fallback_find_image(html, detail_url)
        if img_url:
            img_url = _apply_transform(img_url, image_transform)
            return img_url

        logger.debug("未匹配到图片: %s", detail_url)
        return None

    except requests.RequestException as e:
        logger.warning("抓取详情页失败: %s → %s", detail_url, str(e)[:80])
        return None


def _pick_best_image(candidates: list, detail_url: str) -> Optional[str]:
    """从候选图片URL中选出最可能是原图的。"""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    # 评分：原图特征越多，分数越高
    best = None
    best_score = -1

    for url in candidates:
        score = 0
        url_lower = url.lower()

        # 包含原图关键词
        if any(kw in url_lower for kw in ["original", "full", "large", "big", "high", "raw"]):
            score += 10
        # 包含 uploads/allimg（常见原图路径）
        if "uploads/allimg" in url_lower or "upload/allimg" in url_lower:
            score += 10
        # 不包含缩略图关键词
        if any(kw in url_lower for kw in ["thumb", "small", "mini", "preview", "icon", "logo", "avatar"]):
            score -= 10
        # URL 更长（通常原图 URL 更长，包含更多路径信息）
        score += min(len(url) // 20, 5)

        # 优先选同域名的（避免广告图片）
        if url.startswith("/") or detail_url.split("/")[2] in url:
            score += 3

        if score > best_score:
            best_score = score
            best = url

    return best


def _fallback_find_image(html: str, base_url: str) -> Optional[str]:
    """备用方法：当 image_regex 失败时，用通用规则找图片。"""
    # 方法1：og:image / twitter:image
    m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
    if m:
        return m.group(1)
    m = re.search(r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
    if m:
        return m.group(1)

    # 方法2：class 包含 lightbox / big / original 的 img
    m = re.search(r'<img[^>]*(?:class|id)=["\'][^"\']*(?:lightbox|big|original|large)[^"\']*["\'][^>]*src=["\']([^"\']+)["\']', html, re.I)
    if m:
        return m.group(1)

    # 方法3：data-src（懒加载）
    m = re.search(r'<img[^>]*data-src=["\']([^"\']+\.(?:jpg|jpeg|png|webp))["\']', html, re.I)
    if m:
        return m.group(1)

    # 方法4：srcset 中取最大图
    m = re.search(r'srcset=["\']([^"\']+)["\']', html, re.I)
    if m:
        candidates = re.findall(r'([^,\s]+\.(?:jpg|jpeg|png|webp))', m.group(1))
        if candidates:
            return candidates[-1]  # 最后一个通常最大

    # 方法5：任意 img 的 src，排除缩略图
    imgs = re.findall(r'<img[^>]*src=["\']([^"\']+\.(?:jpg|jpeg|png|webp))["\']', html, re.I)
    for img in imgs:
        if any(kw in img.lower() for kw in ["icon", "logo", "thumb", "small", "avatar", "btn"]):
            continue
        return img

    return None


def download_batch(output_dir: str, config: dict, count: int = 3) -> dict:
    """通用爬虫下载。

    返回 dict：
      - ok: bool
      - paths: List[str]  成功下载的文件路径
      - error: str        失败原因（如有）
      - log: List[str]    详细日志
    """
    listing_tpl = config.get("listing_url_template", "")
    detail_regex = config.get("detail_regex", "")
    image_regex = config.get("image_regex", "")
    max_page = config.get("max_page", 50)
    detail_base = config.get("detail_base", "")
    image_transform = config.get("image_transform")
    min_bytes = config.get("min_image_bytes", 5000)

    result = {"ok": False, "paths": [], "error": "", "log": []}

    if not all([listing_tpl, detail_regex, image_regex]):
        result["error"] = "爬虫配置缺失：listing_url_template, detail_regex, image_regex 为必填"
        logger.error(result["error"])
        return result

    existing_hashes = get_all_hashes(output_dir)
    today = datetime.now().strftime("%Y-%m-%d")
    success_count = 0
    max_attempts = count * 10
    last_error = ""

    # 预生成乱序页码列表以增加随机性
    has_page_placeholder = "{page}" in listing_tpl
    if has_page_placeholder:
        pages = list(range(1, max_page + 1))
        random.shuffle(pages)

    for attempt in range(max_attempts):
        if success_count >= count:
            break

        try:
            # 1. 构建列表页URL
            if has_page_placeholder:
                page = pages[attempt % len(pages)]
                listing_url = listing_tpl.replace("{page}", str(page))
                # 处理第一页：很多站点 /index_1.html 会 404，第一页是 /
                if page == 1 and "index_{page}" in listing_tpl:
                    listing_url = listing_tpl.replace("index_{page}.html", "").replace("index_{page}", "")
                # 去掉末尾多余的 /
                listing_url = listing_url.rstrip("/")
            else:
                listing_url = listing_tpl  # 单页站（无分页）

            log_msg = f"[attempt {attempt+1}] 列表页: {listing_url}"
            result["log"].append(log_msg)
            logger.info(log_msg)

            links = _fetch_listing_links(listing_url, detail_regex)
            if not links:
                log_msg = f"  列表页未找到详情链接 (regex: {detail_regex[:60]})"
                result["log"].append(log_msg)
                logger.warning(log_msg)
                continue

            log_msg = f"  找到 {len(links)} 个详情链接"
            result["log"].append(log_msg)

            # 2. 随机选一个详情链接
            detail_path = random.choice(links)

            # 处理相对路径
            if detail_path.startswith("/"):
                detail_url = detail_base.rstrip("/") + detail_path
            elif not detail_path.startswith("http"):
                detail_url = detail_base.rstrip("/") + "/" + detail_path.lstrip("/")
            else:
                detail_url = detail_path

            log_msg = f"  详情页: {detail_url}"
            result["log"].append(log_msg)

            # 3. 提取原图URL
            img_url = _extract_image(detail_url, image_regex, image_transform)
            if not img_url:
                log_msg = f"  详情页未提取到图片 (regex: {image_regex[:60]})"
                result["log"].append(log_msg)
                logger.warning(log_msg)
                continue

            log_msg = f"  图片URL: {img_url[:100]}"
            result["log"].append(log_msg)

            # 处理相对路径图片
            if not img_url.startswith("http"):
                from urllib.parse import urljoin
                img_url = urljoin(detail_url, img_url)

            # 4. 下载（加 Referer 防盗链）
            img_headers = dict(IMG_HEADERS)
            referer = detail_url if detail_url.startswith("http") else detail_base
            img_headers["Referer"] = referer

            log_msg = f"  下载图片..."
            result["log"].append(log_msg)

            img_resp = requests.get(
                img_url, headers=img_headers, timeout=30, allow_redirects=True
            )
            img_resp.raise_for_status()

            if len(img_resp.content) < min_bytes:
                log_msg = f"  图片太小 ({len(img_resp.content)} bytes)，跳过"
                result["log"].append(log_msg)
                logger.debug(log_msg)
                continue

            # 5. MD5 去重
            content_hash = compute_hash_from_bytes(img_resp.content)
            if content_hash in existing_hashes:
                log_msg = "  内容重复，跳过"
                result["log"].append(log_msg)
                logger.debug("内容重复，跳过")
                continue

            # 6. 保存
            filename = f"scraper_{today}_{random.randint(100000, 999999)}.jpg"
            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(img_resp.content)

            add_record(
                output_dir, filename, "scraper",
                img_url, "unknown",
                content_hash=content_hash,
                filepath=str(filepath)
            )
            existing_hashes.add(content_hash)
            result["paths"].append(str(filepath))
            success_count += 1
            logger.info(
                "爬虫壁纸已下载 (%d/%d): %s ← %s",
                success_count, count, filepath, detail_url
            )

            time.sleep(1.0)

        except requests.RequestException as e:
            last_error = str(e)
            log_msg = f"  请求失败: {last_error[:100]}"
            result["log"].append(log_msg)
            logger.warning("爬虫下载失败 (attempt %d): %s", attempt + 1, str(e)[:80])
            continue
        except Exception as e:
            last_error = str(e)
            log_msg = f"  未知错误: {last_error[:100]}"
            result["log"].append(log_msg)
            logger.error("爬虫未知错误: %s", str(e)[:80])
            continue

    if success_count < count:
        result["error"] = f"爬虫下载未达目标: {success_count}/{count}（attempts={max_attempts}）。最后错误: {last_error[:100]}"
        logger.warning(result["error"])
    else:
        result["ok"] = True

    return result
