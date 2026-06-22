"""壁纸源管理器 — 加载源配置，分发下载请求到对应下载器。"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

from downloaders import bing, loremflickr, bizhihui, meituji, scraper

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
SOURCES_FILE = BASE_DIR / "sources.json"

_source_cache: Optional[List[Dict]] = None
_source_cache_mtime: float = 0


def _load_sources() -> List[Dict]:
    """加载源配置（带缓存）。"""
    global _source_cache, _source_cache_mtime
    if not SOURCES_FILE.exists():
        return _get_default_sources()

    try:
        mtime = SOURCES_FILE.stat().st_mtime
        if _source_cache is not None and mtime == _source_cache_mtime:
            return _source_cache

        with open(SOURCES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            _source_cache = data
            _source_cache_mtime = mtime
            return data
    except (OSError, json.JSONDecodeError) as e:
        logger.error("加载 sources.json 失败: %s", e)
        return _get_default_sources()


def _get_default_sources() -> List[Dict]:
    """返回内置默认源（兜底）。"""
    return [
        {"id": "bing", "name": "Bing 每日壁纸", "type": "bing",
         "config": {"mkt": "zh-CN", "days": 3}, "builtin": True, "enabled": True},
        {"id": "loremflickr", "name": "LoremFlickr 随机", "type": "loremflickr",
         "config": {"category": "nature", "count": 3}, "builtin": True, "enabled": True},
    ]


def _save_sources(sources: List[Dict]) -> None:
    """保存源配置到文件。"""
    global _source_cache, _source_cache_mtime
    try:
        with open(SOURCES_FILE, "w", encoding="utf-8") as f:
            json.dump(sources, f, ensure_ascii=False, indent=2)
        _source_cache = sources
        _source_cache_mtime = SOURCES_FILE.stat().st_mtime
    except OSError as e:
        logger.error("保存 sources.json 失败: %s", e)
        raise


def get_sources() -> List[Dict]:
    """获取所有壁纸源列表（不含 config 中的敏感信息如 api_key）。"""
    sources = _load_sources()
    result = [
        {"id": "all", "name": "全部源（并发下载）", "type": "all",
         "description": "从所有启用的源同时下载", "builtin": True, "enabled": True},
    ]
    for s in sources:
        item = {
            "id": s["id"],
            "name": s["name"],
            "type": s["type"],
            "description": s.get("description", ""),
            "builtin": s.get("builtin", False),
            "enabled": s.get("enabled", True),
        }
        # 传递非敏感配置
        cfg = s.get("config", {})
        safe_cfg = {k: v for k, v in cfg.items() if k not in ("api_key",)}
        if safe_cfg:
            item["config"] = safe_cfg
        result.append(item)
    return result


def add_source(source: Dict) -> Dict:
    """添加自定义源。"""
    sources = _load_sources()

    # 验证必要字段
    required = ["id", "name", "type"]
    for f in required:
        if not source.get(f):
            raise ValueError(f"缺少必要字段: {f}")

    # 检查 ID 冲突
    if any(s["id"] == source["id"] for s in sources):
        raise ValueError(f"源 ID 已存在: {source['id']}")

    # 验证类型
    valid_types = ("bing", "loremflickr", "picsum", "custom", "wallhaven", "bizhihui", "meituji", "scraper")
    if source["type"] not in valid_types:
        raise ValueError(f"不支持的源类型: {source['type']}，支持: {', '.join(valid_types)}")

    new_source = {
        "id": source["id"],
        "name": source["name"],
        "type": source["type"],
        "description": source.get("description", ""),
        "config": source.get("config", {}),
        "builtin": False,
        "enabled": source.get("enabled", True),
    }

    sources.append(new_source)
    _save_sources(sources)
    return new_source


def delete_source(source_id: str) -> bool:
    """删除自定义源（内置源不可删除）。"""
    sources = _load_sources()
    for s in sources:
        if s["id"] == source_id:
            if s.get("builtin", False):
                raise ValueError(f"内置源不可删除: {source_id}")
            sources.remove(s)
            _save_sources(sources)
            return True
    return False


def update_source(source_id: str, updates: Dict) -> Dict:
    """更新源配置。"""
    sources = _load_sources()
    for s in sources:
        if s["id"] == source_id:
            if "name" in updates:
                s["name"] = updates["name"]
            if "description" in updates:
                s["description"] = updates["description"]
            if "enabled" in updates:
                s["enabled"] = updates["enabled"]
            if "config" in updates:
                existing_cfg = s.get("config", {})
                existing_cfg.update(updates["config"])
                s["config"] = existing_cfg
            _save_sources(sources)
            return s
    raise ValueError(f"源不存在: {source_id}")


def download_from_source(source_id: str, output_dir: str) -> List[dict]:
    """从指定源下载壁纸。返回结果列表 [{"ok": bool, "path": str, "error": str}]。

    source_id 为 "all" 时，从所有启用的源下载。
    """
    sources = _load_sources()

    if source_id == "all":
        all_results = []
        import concurrent.futures
        enabled = [s for s in sources if s.get("enabled", True)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(download_from_source, s["id"], output_dir): s["id"]
                for s in enabled
            }
            for future in concurrent.futures.as_completed(futures):
                try:
                    all_results.extend(future.result())
                except Exception as e:
                    sid = futures[future]
                    all_results.append({"ok": False, "error": str(e), "source": sid})
        return all_results
    source = next((s for s in sources if s["id"] == source_id), None)
    if not source:
        return [{"ok": False, "error": f"未知的源: {source_id}"}]

    if not source.get("enabled", True):
        return [{"ok": False, "error": f"源已禁用: {source['name']}"}]

    cfg = source.get("config", {})
    src_type = source["type"]
    results = []

    try:
        if src_type == "bing":
            days = cfg.get("days", 3)
            mkt = cfg.get("mkt", "zh-CN")
            paths = bing.download_batch(output_dir, mkt=mkt, days=days)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "Bing 没有新壁纸可下载", "source": source_id})

        elif src_type == "loremflickr":
            count = cfg.get("count", 3)
            category = cfg.get("category", "nature")
            paths = loremflickr.download_batch(output_dir, count=count,
                                                category=category)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "LoremFlickr 下载失败", "source": source_id})

        elif src_type == "bizhihui":
            count = cfg.get("count", 3)
            paths = bizhihui.download_batch(output_dir, count=count)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "壁纸汇下载失败", "source": source_id})

        elif src_type == "meituji":
            count = cfg.get("count", 3)
            paths = meituji.download_batch(output_dir, count=count)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "美图集下载失败", "source": source_id})

        elif src_type == "picsum":
            # 保留对旧 Picsum 的支持（虽然国内可能不可用）
            from downloaders import unsplash
            count = cfg.get("count", 3)
            paths = unsplash.download_batch(output_dir, count=count)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "Picsum 下载失败（可能不可用）", "source": source_id})

        elif src_type == "wallhaven":
            api_key = cfg.get("api_key", "")
            if not api_key:
                return [{"ok": False, "error": "Wallhaven 需要配置 API Key，请在源设置中填写", "source": source_id}]
            count = cfg.get("count", 3)
            categories = cfg.get("categories", "100")
            purity = cfg.get("purity", "100")
            atleast = cfg.get("atleast", "1920x1080")
            # Wallhaven 下载通过 search API
            paths = _download_wallhaven(output_dir, api_key, count, categories, purity, atleast)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "Wallhaven 下载失败", "source": source_id})

        elif src_type == "scraper":
            count = cfg.get("count", 3)
            scrape_result = scraper.download_batch(output_dir, config=cfg, count=count)
            if scrape_result.get("ok"):
                for p in scrape_result["paths"]:
                    results.append({"ok": True, "path": p, "source": source_id})
            else:
                # 把详细日志也传回前端
                error_msg = scrape_result.get("error", "爬虫下载失败")
                log_lines = scrape_result.get("log", [])
                detail = "\n".join(log_lines) if log_lines else error_msg
                results.append({"ok": False, "error": error_msg, "detail": detail, "source": source_id})

        elif src_type == "custom":
            url_template = cfg.get("url_template", "")
            if not url_template:
                return [{"ok": False, "error": "自定义源需要配置 URL 模板", "source": source_id}]
            count = cfg.get("count", 1)
            paths = _download_custom(output_dir, url_template, count)
            for p in paths:
                results.append({"ok": True, "path": p, "source": source_id})
            if not paths:
                results.append({"ok": False, "error": "自定义源下载失败", "source": source_id})

        else:
            return [{"ok": False, "error": f"不支持的源类型: {src_type}", "source": source_id}]

    except Exception as e:
        logger.error("下载源 %s 失败: %s", source_id, e)
        results.append({"ok": False, "error": str(e), "source": source_id})

    return results


def _download_wallhaven(output_dir: str, api_key: str, count: int,
                        categories: str, purity: str, atleast: str) -> List[str]:
    """通过 Wallhaven API 下载壁纸。"""
    import random
    import time
    from datetime import datetime

    import requests
    from utils.metadata import add_record, get_all_hashes
    from utils.image_utils import compute_hash_from_bytes

    results = []
    today = datetime.now().strftime("%Y-%m-%d")
    existing_hashes = get_all_hashes(output_dir)

    for i in range(count * 3):
        if len(results) >= count:
            break
        try:
            params = {
                "sorting": "random",
                "categories": categories,
                "purity": purity,
                "atleast": atleast,
            }
            resp = requests.get(
                "https://wallhaven.cc/api/v1/search",
                params=params,
                headers={"User-Agent": "WallpaperDownloader/1.0"},
                timeout=15
            )
            resp.raise_for_status()
            data = resp.json()
            wallpapers = data.get("data", [])

            if not wallpapers:
                logger.warning("Wallhaven 无搜索结果")
                continue

            wp = random.choice(wallpapers)
            img_url = wp.get("path")

            if not img_url:
                continue

            img_resp = requests.get(img_url, headers={"User-Agent": "WallpaperDownloader/1.0"}, timeout=30)
            img_resp.raise_for_status()

            if len(img_resp.content) < 5000:
                continue

            # MD5 去重
            content_hash = compute_hash_from_bytes(img_resp.content)
            if content_hash in existing_hashes:
                continue

            filename = f"wallhaven_{today}_{random.randint(100000, 999999)}.jpg"
            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(img_resp.content)

            add_record(output_dir, filename, "wallhaven", img_url,
                       wp.get("resolution", "unknown"),
                       content_hash=content_hash,
                       filepath=str(filepath))
            existing_hashes.add(content_hash)
            results.append(str(filepath))
            logger.info("Wallhaven 壁纸已下载 (%d/%d): %s", len(results), count, filepath)

            time.sleep(1)
        except Exception as e:
            logger.warning("Wallhaven 下载失败 (%d/%d): %s", len(results) + 1, count, str(e)[:80])
            continue

    return results


def _download_custom(output_dir: str, url_template: str, count: int) -> List[str]:
    """通过自定义 URL 模板下载壁纸。支持 {random} 占位符。"""
    import random
    import time
    from datetime import datetime

    import requests
    from utils.metadata import add_record, get_all_hashes
    from utils.image_utils import compute_hash_from_bytes

    results = []
    today = datetime.now().strftime("%Y-%m-%d")
    existing_hashes = get_all_hashes(output_dir)

    for i in range(count * 3):  # 多尝试避免重复
        if len(results) >= count:
            break
        try:
            url = url_template.replace("{random}", str(random.randint(100000, 999999)))
            url = url.replace("{index}", str(i + 1))

            resp = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"},
                timeout=25,
                allow_redirects=True
            )
            resp.raise_for_status()

            if len(resp.content) < 5000:
                logger.warning("自定义源图片太小，跳过")
                continue

            # MD5 去重
            content_hash = compute_hash_from_bytes(resp.content)
            if content_hash in existing_hashes:
                continue

            filename = f"custom_{today}_{random.randint(100000, 999999)}.jpg"
            filepath = Path(output_dir) / filename
            with open(filepath, "wb") as f:
                f.write(resp.content)

            add_record(output_dir, filename, "custom", url, "unknown",
                       content_hash=content_hash, filepath=str(filepath))
            existing_hashes.add(content_hash)
            results.append(str(filepath))
            logger.info("自定义源壁纸已下载 (%d/%d): %s", len(results), count, filepath)

            time.sleep(0.5)
        except Exception as e:
            logger.warning("自定义源下载失败 (%d/%d): %s", len(results) + 1, count, str(e)[:80])
            continue

    return results
