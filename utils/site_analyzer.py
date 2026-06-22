"""站点智能分析器 — 输入URL，自动检测壁纸站结构并生成配置。

支持检测：
  1. 直接图片页 → 生成 custom 类型 url_template
  2. 列表→详情→图片 两级结构 → 生成 scraper 类型配置
  3. 单页列表（多图同页） → 生成 scraper（单页模式）
"""

import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse

import requests

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

IMG_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

# 常见壁纸站子路径，主页面分析失败时会依次尝试
COMMON_PATHS = [
    "", "/wallpaper", "/wallpapers", "/gallery", "/images", "/photos",
    "/pic", "/pics", "/photo", "/img", "/index", "/list",
    "/category", "/fenlei", "/class", "/type",
]

# 中文壁纸站常见分页模式
PAGINATION_PATTERNS = [
    # 支持任意路径前缀：/page/N、/xxx/page/N 等
    (r'href=["\'](?:https?://[^"\']*?)?(?:/[^"\']*)?/page/(\d+)/?["\']', "/page/{page}/"),
    (r'href=["\'](?:https?://[^"\']*?)?(?:/[^"\']*)?\?page=(\d+)["\']', "?page={page}"),
    (r'href=["\'](?:https?://[^"\']*?)?(?:/[^"\']*)?/p/(\d+)["\']', "/p/{page}"),
    (r'href=["\'](?:https?://[^"\']*?)?(?:/[^"\']*)?&p=(\d+)["\']', "&p={page}"),
    # 支持 /xxx/index_N.html 格式（任意路径前缀）
    (r'href=["\'](?:https?://[^"\']*?)?(?:/[^"\']*)?/index_(\d+)\.html["\']', "/index_{page}.html"),
    (r'href=["\'](?:https?://[^"\']*?)?(?:/[^"\']*)?/list_(\d+)\.html["\']', "/list_{page}.html"),
]

# 放宽后的详情页链接特征（只要 URL 里包含数字且不是图片就纳入候选）
DETAIL_URL_PATTERNS = [
    # 明确详情页路径
    r'/p/\d+\.html?',
    r'/desk[A-Z]{2}/\d+\.html?',
    r'/wallpaper[s]?/\d+',
    r'/photo[s]?/\d+',
    r'/pic[s]?/\d+',
    r'/img[s]?/\d+',
    r'/detail/\d+',
    r'/item/\d+',
    r'/view/\d+',
    r'/show/\d+',
    r'/a/\d+',
    r'/t/\d+',
    r'/\d+\.html?',
    # 短路径 + 数字ID
    r'/\d{4,8}\.html?',
    r'/\d{4,8}$',
    # 带分类的详情页
    r'/[a-z]+/\d+\.html?',
    # 中文站常见：/xx/数字.html
    r'/[^/]+/\d+\.shtml',
]


@dataclass
class SiteAnalysis:
    """站点分析结果。"""
    site_type: str = "unknown"  # "custom" | "scraper" | "unknown"
    confidence: float = 0.0
    suggested_config: Dict = field(default_factory=dict)
    suggested_name: str = ""
    sample_images: List[str] = field(default_factory=list)
    detail_links_sample: List[str] = field(default_factory=list)
    detail_count: int = 0
    has_pagination: bool = False
    page_pattern: str = ""
    messages: List[str] = field(default_factory=list)


def _is_image_url(url: str) -> bool:
    """判断URL是否是图片。"""
    if not url:
        return False
    url_lower = url.lower().split("?")[0].split("#")[0]
    for ext in IMG_EXTENSIONS:
        if url_lower.endswith(ext):
            return True
    # 检查常见 CDN/图片域名
    img_domains = {
        "s.panlai.com", "images.unsplash.com", "picsum.photos",
        "wallpapercave.com", "wallpapers.com", "imgur.com",
        "i.imgur.com", "i.redd.it", "cdn.", "pic.", "img.",
        "wallpaper", "bizhi", "sinaimg", "qpic", "qhimg",
    }
    domain = urlparse(url).netloc.lower()
    if any(d in domain for d in img_domains):
        return True
    return False


def _fetch_html(url: str, timeout: int = 15) -> Optional[str]:
    """抓取页面，返回 HTML 文本，失败返回 None。"""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        logger.debug("抓取失败 %s: %s", url, str(e)[:80])
        return None


def _extract_all_links(html: str, base_url: str) -> List[str]:
    """从 HTML 中提取所有链接（去重、绝对路径）。"""
    parsed = urlparse(base_url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    links = set()
    # 提取所有 href 和 src
    for attr in ("href", "src"):
        for m in re.findall(rf'{attr}=["\']([^"\']+)["\']', html, re.IGNORECASE):
            if m.startswith("#") or m.startswith("javascript:"):
                continue
            full = urljoin(base_url, m)
            # 只保留同域
            if urlparse(full).netloc == parsed.netloc:
                links.add(full)
    return list(links)


def _looks_like_detail_page(url: str) -> bool:
    """判断 URL 是否像详情页（包含数字ID）。"""
    # 排除图片文件
    if _is_image_url(url):
        return False
    # 包含数字段（详情页ID）
    if re.search(r'/\d{3,8}', url):
        return True
    # 包含 .html 且中间有数字
    if re.search(r'/\d+\.html?', url):
        return True
    return False


def _find_detail_links(html: str, base_url: str) -> List[str]:
    """从 HTML 中提取详情页链接（放宽规则）。"""
    parsed = urlparse(base_url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    detail_links = []
    seen = set()

    # 方法1：用明确的正则匹配
    for pattern in DETAIL_URL_PATTERNS:
        matches = re.findall(rf'href=["\']([^"\']*{pattern}[^"\']*)["\']', html, re.IGNORECASE)
        for m in matches:
            full = urljoin(base_url, m)
            if full not in seen and urlparse(full).netloc == parsed.netloc:
                seen.add(full)
                detail_links.append(full)

    # 方法2：如果方法1找到的不够，放宽规则——找所有含数字的路径
    if len(detail_links) < 5:
        all_links = _extract_all_links(html, base_url)
        for link in all_links:
            if link in seen:
                continue
            if _looks_like_detail_page(link):
                seen.add(link)
                detail_links.append(link)

    return detail_links


def _find_image_in_detail(html: str, detail_url: str) -> Optional[str]:
    """在详情页 HTML 中提取最可能的壁纸图片 URL。"""

    # 优先级1：og:image（最可靠）
    m = re.search(r'<meta[^>]*property="og:image"[^>]*content="([^"]+)"', html, re.IGNORECASE)
    if m:
        return m.group(1)

    # 优先级2：twitter:image
    m = re.search(r'<meta[^>]*name="twitter:image"[^>]*content="([^"]+)"', html, re.IGNORECASE)
    if m:
        return m.group(1)

    # 优先级3：带 id="contpic" 或类似关键字的 img
    for kw in ("contpic", "bigpic", "wallpaper", "wp-img", "pic-full"):
        m = re.search(rf'<img[^>]*(?:id|class)=["\'][^"\']*{kw}[^"\']*["\'][^>]*src=["\']([^"\']+)["\']', html, re.IGNORECASE)
        if m:
            return m.group(1)
        # src 在 id 前面的情况
        m = re.search(rf'<img[^>]*src=["\']([^"\']+)["\'][^>]*(?:id|class)=["\'][^"\']*{kw}[^"\']*["\']', html, re.IGNORECASE)
        if m:
            return m.group(1)

    # 优先级4：img-lightbox 类
    m = re.search(r'<img[^>]*class=["\'][^"\']*lightbox[^"\']*["\'][^>]*src=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m:
        return m.group(1)

    # 优先级5：包含 large/full/original/big 的 img src
    m = re.search(r'<img[^>]*(?:data-src|src)=["\']([^"\']*(?:large|full|original|big|high)[^"\']*\.(?:jpg|jpeg|png|webp))["\']', html, re.IGNORECASE)
    if m:
        return m.group(1)

    # 优先级6：data-src（懒加载）
    m = re.search(r'<img[^>]*data-src=["\']([^"\']+\.(?:jpg|jpeg|png|webp))["\']', html, re.IGNORECASE)
    if m:
        return m.group(1)

    # 优先级7：srcset 中取最大图
    m = re.search(r'srcset=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if m:
        # srcset 格式: "url1 1x, url2 2x" 或 "url1 200w, url2 400w"
        candidates = re.findall(r'([^,\s]+\.(?:jpg|jpeg|png|webp))', m.group(1))
        if candidates:
            return candidates[-1]  # 取最后一个（通常最大）

    # 优先级8：任意 img 的 src（取第一个看起来像壁纸的）
    imgs = re.findall(r'<img[^>]*src=["\']([^"\']+\.(?:jpg|jpeg|png|webp))["\']', html, re.IGNORECASE)
    for img in imgs:
        # 排除明显是图标/缩略图的
        if any(kw in img.lower() for kw in ("icon", "logo", "thumb", "small", "avatar", "btn")):
            continue
        return img

    return None


def _detect_pagination(html: str, base_url: str) -> tuple:
    """检测页面是否有分页，返回 (has_pagination, listing_url_template)。"""
    parsed = urlparse(base_url)
    base = f"{parsed.scheme}://{parsed.netloc}"

    for pattern, template in PAGINATION_PATTERNS:
        m = re.search(pattern, html)
        if not m:
            continue

        # 从原始 HTML 中提取匹配到的完整 href，把数字替换成 {page}
        # 用 search 找到的匹配文本，提取其中的数字部分并替换
        full_match = m.group(0)
        # 在完整匹配中找到数字并替换
        page_num = m.group(1)  # 第一个捕获组是页码数字
        placeholder_href = full_match.replace(page_num, "{page}", 1)

        # 从 href="..." 中提取 URL 部分
        href_m = re.search(r'href=["\']([^"\']+)["\']', full_match)
        if not href_m:
            continue
        href_url = href_m.group(1)

        # 把 URL 里的数字替换成 {page}
        # 找到页码数字在 URL 中的位置
        placeholder_url = href_url.replace(page_num, "{page}", 1)

        # 拼完整 URL
        if placeholder_url.startswith("http"):
            listing_template = placeholder_url
        else:
            listing_template = urljoin(base_url, placeholder_url)

        return True, listing_template

    return False, ""


def _estimate_max_page(html: str) -> int:
    """从HTML中估算最大页码。"""
    numbers = re.findall(r'/page/(\d+)/', html)
    numbers += re.findall(r'[?&]page=(\d+)', html)
    numbers += re.findall(r'/index_(\d+)\.html', html)
    if numbers:
        max_n = max(int(n) for n in numbers)
        return max_n if max_n > 2 else 30
    return 30


def _generate_url_template(img_url: str) -> Optional[str]:
    """从图片 URL 生成带占位符的模板。"""
    if not img_url:
        return None

    # 把 URL 中的数字段替换为 {random} 或 {index}
    # 策略：找最长的纯数字段（最有可能是ID）
    result = re.sub(r'(\d{6,})', '{random}', img_url, count=1)
    if result != img_url:
        return result

    # 找不到长数字，尝试短数字
    result = re.sub(r'/\d+\.(jpg|jpeg|png|webp)', r'/{random}.\1', img_url, count=1, flags=re.IGNORECASE)
    if result != img_url:
        return result

    return None


def analyze_url(url: str) -> SiteAnalysis:
    """分析壁纸站URL，返回推荐配置。"""

    analysis = SiteAnalysis()

    if not url.startswith("http"):
        url = "https://" + url

    parsed = urlparse(url)
    domain = parsed.netloc
    base = f"{parsed.scheme}://{domain}"

    analysis.suggested_name = domain.replace("www.", "").split(".")[0]

    tried_urls = []
    html = None
    final_url = url

    # 1. 先尝试主页面
    analysis.messages.append(f"正在分析: {url}")
    html = _fetch_html(url)
    tried_urls.append(url)

    # 2. 主页面失败或无结果，尝试常见子路径
    if html is None or _is_homepage_empty(html):
        analysis.messages.append("主页面分析效果不佳，尝试常见子路径...")
        for sub in COMMON_PATHS[1:]:  # 跳过空字符串（主页）
            test_url = base.rstrip("/") + sub
            if test_url in tried_urls:
                continue
            tried_urls.append(test_url)
            html = _fetch_html(test_url)
            if html and len(html) > 500:
                final_url = test_url
                analysis.messages.append(f"✓ 找到有效页面: {test_url}")
                break

    if html is None:
        analysis.messages.append("❌ 无法抓取页面，请检查网址是否正确、网站是否可访问")
        return analysis

    # 3. 检测分页
    has_page, page_pattern = _detect_pagination(html, final_url)
    analysis.has_pagination = has_page
    analysis.page_pattern = page_pattern
    if has_page:
        max_page = _estimate_max_page(html)
        analysis.messages.append(f"✓ 检测到分页（约 {max_page} 页）")

    # 4. 找详情页链接
    detail_links = _find_detail_links(html, final_url)
    analysis.detail_count = len(detail_links)
    analysis.detail_links_sample = detail_links[:10]

    if detail_links:
        analysis.messages.append(f"✓ 发现 {len(detail_links)} 个可能的详情页链接")

    # 5. 分析详情页，提取图片
    image_regex = None
    image_transform = None
    sample_images = []
    detail_regex = None

    if detail_links:
        # 取前3个详情页分析
        for detail_url in detail_links[:3]:
            try:
                det_html = _fetch_html(detail_url, timeout=10)
                if not det_html:
                    continue

                # 找详情页 URL 的规律
                if not detail_regex:
                    # 从样本详情页 URL 推导正则
                    detail_regex = _infer_detail_regex(detail_links[:5])

                # 提取图片
                img_url = _find_image_in_detail(det_html, detail_url)
                if img_url:
                    full_img = urljoin(detail_url, img_url)
                    if full_img not in sample_images:
                        sample_images.append(full_img)

                # 检查缩略图后缀
                if img_url and ("-arthumbs" in img_url or "-thumb" in img_url.lower()):
                    suffix = "-arthumbs" if "-arthumbs" in img_url else "-thumb"
                    image_transform = f"remove_suffix:{suffix}"
                    analysis.messages.append(f"✓ 检测到缩略图后缀 ({suffix})")

                time.sleep(0.3)
            except Exception as e:
                logger.debug("分析详情页失败: %s → %s", detail_url, str(e)[:60])

    # 6. 判断类型
    if detail_regex and sample_images:
        analysis.site_type = "scraper"
        if has_page and len(detail_links) >= 5:
            analysis.confidence = 0.9
        elif len(detail_links) >= 3:
            analysis.confidence = 0.75
        else:
            analysis.confidence = 0.6

        analysis.suggested_config = {
            "listing_url_template": page_pattern or (base + "/page/{page}/"),
            "detail_regex": detail_regex,
            "image_regex": r'<img[^>]*src=["\']([^"\']+\.(?:jpg|jpeg|png|webp))["\']',
            "max_page": _estimate_max_page(html) if has_page else 2,
            "detail_base": base,
            "count": 3,
        }
        if image_transform:
            analysis.suggested_config["image_transform"] = image_transform
        analysis.sample_images = sample_images[:10]
        analysis.messages.append("→ 推荐使用 scraper（爬虫）模式，已自动生成配置")
        return analysis

    # 7. 没有详情页结构 → 尝试 custom 直链模式
    # 在页面上直接找图片
    all_imgs = re.findall(r'<img[^>]*(?:data-src|src)=["\']([^"\']+)["\']', html, re.IGNORECASE)
    direct_images = []
    for iu in all_imgs:
        full = urljoin(final_url, iu)
        if _is_image_url(full) or re.search(r'\.(?:jpg|jpeg|png|webp)', full, re.IGNORECASE):
            if full not in direct_images:
                direct_images.append(full)

    if direct_images:
        analysis.site_type = "custom"
        analysis.sample_images = direct_images[:10]
        analysis.confidence = 0.5

        # 尝试生成 URL 模板
        template = _generate_url_template(direct_images[0])
        if template:
            analysis.suggested_config = {
                "url_template": template,
                "count": 3,
            }
            analysis.messages.append("→ 推荐使用 custom（直链）模式，已生成 URL 模板")
            analysis.confidence = 0.7
        else:
            analysis.messages.append("⚠ 找到图片链接，但无法自动生成 URL 模板")
            analysis.messages.append("💡 提示：请在 URL 模板中手动用 {random} 或 {index} 替换数字部分")
            # 仍然给出第一个图片 URL 作为参考
            analysis.suggested_config = {
                "url_template": direct_images[0],
                "count": 3,
            }
    else:
        analysis.messages.append("⚠ 未找到明确的壁纸图片链接")
        analysis.messages.append("💡 该站可能需要登录、有反爬保护，或图片通过 JavaScript 动态加载")
        analysis.messages.append("   建议：尝试输入具体的列表页 URL（如 site.com/gallery）再分析")

    return analysis


def _is_homepage_empty(html: str) -> bool:
    """判断页面内容是否太少（可能是反爬页面或加载失败）。"""
    if not html:
        return True
    # 检查是否有足够的内容
    if len(html) < 500:
        return True
    # 检查是否有常见的壁纸站关键词
    keywords = ["wallpaper", "壁纸", "gallery", "photo", "pic", "image", "下载", "高清"]
    html_lower = html.lower()
    has_content = any(kw in html_lower for kw in keywords)
    has_links = html.count("<a") > 3
    return not (has_content and has_links)


def _infer_detail_regex(detail_urls: List[str]) -> str:
    """从详情页 URL 列表中推导正则。"""
    if not detail_urls:
        return r'/\d+\.html'

    sample = detail_urls[0]
    path = urlparse(sample).path

    # 提取路径中的数字部分，生成正则
    # 例如 /p/21568.html → r'/p/\d+\.html'
    pattern = ""
    for segment in path.split("/"):
        if re.match(r'\d+', segment):
            ext = ""
            if "." in segment:
                ext = "." + segment.split(".")[-1]
                pattern += r'/\d+' + re.escape(ext)
            else:
                pattern += r'/\d+'
        elif segment:
            pattern += "/" + re.escape(segment)

    if not pattern:
        return r'/\d+\.html'

    return pattern + (r'\??' if '?' not in path else '')  # 允许可选查询参数
