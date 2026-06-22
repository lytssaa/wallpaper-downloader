"""图片处理工具：尺寸归一化、内容哈希去重。"""

import hashlib
import logging
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image

logger = logging.getLogger(__name__)


def get_image_hash(filepath: str) -> str:
    """计算图片文件的 MD5 哈希（只读前 64KB 加速，大文件也够唯一）。"""
    hasher = hashlib.md5()
    try:
        with open(filepath, "rb") as f:
            # 读前 8KB + 中间 8KB + 后 8KB，兼顾速度和唯一性
            chunk = f.read(8192)
            hasher.update(chunk)
            f.seek(-8192, 2)  # 从末尾往前 8KB
            size = f.tell()
            mid = max(0, size // 2 - 4096)
            f.seek(mid)
            chunk = f.read(8192)
            hasher.update(chunk)
            f.seek(-8192, 2)
            chunk = f.read(8192)
            hasher.update(chunk)
        return hasher.hexdigest()
    except OSError as e:
        logger.error("计算图片哈希失败: %s", e)
        return ""


def compute_hash_from_bytes(data: bytes) -> str:
    """从内存中的图片数据计算 MD5。"""
    return hashlib.md5(data).hexdigest()


def normalize_image(filepath: str, target_w: int, target_h: int,
                    quality: int = 92) -> Tuple[bool, str]:
    """将图片裁剪/缩放至目标尺寸（居中裁剪保持比例，无边白边）。

    返回 (是否已修改, 消息)。
    """
    try:
        img = Image.open(filepath)
        orig_w, orig_h = img.size

        # 已经匹配目标尺寸，无需处理
        if orig_w == target_w and orig_h == target_h:
            return (False, f"尺寸已匹配 {target_w}×{target_h}，无需处理")

        # 如果图片太小（小于目标的 60%），警告但不强制放大（会模糊）
        if orig_w < target_w * 0.6 or orig_h < target_h * 0.6:
            logger.warning(
                "图片尺寸过小 (%d×%d)，目标 %d×%d，仍将裁剪填充",
                orig_w, orig_h, target_w, target_h
            )

        target_ratio = target_w / target_h
        orig_ratio = orig_w / orig_h

        # 居中裁剪到目标比例
        if abs(orig_ratio - target_ratio) > 0.01:
            if orig_ratio > target_ratio:
                # 原图更宽 → 裁左右
                new_w = int(orig_h * target_ratio)
                new_h = orig_h
                left = (orig_w - new_w) // 2
                upper = 0
            else:
                # 原图更高 → 裁上下
                new_w = orig_w
                new_h = int(orig_w / target_ratio)
                left = 0
                upper = (orig_h - new_h) // 2

            img = img.crop((left, upper, left + new_w, upper + new_h))
            logger.debug("居中裁剪: %d×%d → %d×%d", orig_w, orig_h, new_w, new_h)

        # 缩放到目标尺寸
        img = img.resize((target_w, target_h), Image.LANCZOS)

        # 转换 RGBA → RGB（防止 PNG 透明通道导致保存失败）
        if img.mode in ("RGBA", "P"):
            background = Image.new("RGB", img.size, (0, 0, 0))
            if img.mode == "RGBA":
                background.paste(img, mask=img.split()[3])
            else:
                background.paste(img)
            img = background

        img.save(filepath, "JPEG", quality=quality, optimize=True)
        return (True, f"已归一化: {orig_w}×{orig_h} → {target_w}×{target_h}")

    except Exception as e:
        logger.error("图片归一化失败 %s: %s", filepath, e)
        return (False, f"归一化失败: {e}")
