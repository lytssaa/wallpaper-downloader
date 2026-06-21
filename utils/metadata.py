"""元数据管理：将所有壁纸信息写入一个 JSON 文件（平铺模式）。"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional


METADATA_FILE = "wallpapers_meta.json"


def load_metadata(output_dir: str) -> list[dict]:
    """读取已有的元数据文件，不存在时返回空列表。"""
    path = Path(output_dir) / METADATA_FILE
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return []
    return []


def save_metadata(output_dir: str, records: list[dict]) -> None:
    """将元数据列表写回 JSON 文件。"""
    path = Path(output_dir) / METADATA_FILE
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def add_record(output_dir: str, filename: str, source: str,
               url: str, resolution: Optional[str] = None) -> dict:
    """添加一条壁纸下载记录并追加到元数据文件。"""
    records = load_metadata(output_dir)

    # 按文件名去重（同一文件视为重复下载）
    for r in records:
        if r.get("filename") == filename:
            r["updated_at"] = datetime.now().isoformat()
            r["url"] = url
            save_metadata(output_dir, records)
            return r

    record = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "filename": filename,
        "source": source,
        "url": url,
        "resolution": resolution or "unknown",
        "downloaded_at": datetime.now().isoformat(),
    }
    records.append(record)
    save_metadata(output_dir, records)
    return record
