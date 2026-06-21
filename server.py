"""
壁纸后端 API 服务 — 下载、管理、设置桌面壁纸。

用法:
    python server.py                   启动服务 (默认 http://localhost:8080)
    python server.py --port 3000       指定端口

API:
    GET   /api/meta                    获取所有壁纸元数据 (JSON)
    GET   /api/images                  获取壁纸文件列表 (JSON)
    GET   /api/today                   获取今日壁纸 (JSON)
    GET   /api/favorites               获取收藏壁纸列表 (JSON)
    GET   /api/stats                   获取统计信息 (JSON)
    POST  /api/download                触发下载 (Body: {"source":"bing","resolution":"1920x1080"})
    POST  /api/set-wallpaper           设置桌面壁纸 (Body: {"filename": "xxx.jpg"})
    POST  /api/rotate                  随机换一张壁纸
    POST  /api/favorites               收藏/取消收藏 (Body: {"filename": "xxx.jpg"})
    DELETE /api/wallpapers/<filename>   删除壁纸文件
"""

import argparse
import ctypes
import json
import logging
import random
import sys
import threading
import time
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse


class ThreadedHTTPServer(HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        t = threading.Thread(target=self._handle_safe, args=(request, client_address))
        t.daemon = True
        t.start()

    def _handle_safe(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:
            pass
        finally:
            try:
                self.shutdown_request(request)
            except Exception:
                pass

BASE_DIR = Path(__file__).resolve().parent
WALLPAPERS_DIR = BASE_DIR / "wallpapers"
META_FILE = WALLPAPERS_DIR / "wallpapers_meta.json"

_log = logging.getLogger("api")

_CACHE = {
    'meta': None,
    'meta_mtime': 0,
    'stats': None,
    'stats_mtime': 0,
}

# ── 自动轮换状态 ──────────────────────────────────────
_auto_rotate_running = False
_auto_rotate_interval = 0  # 分钟
_auto_rotate_download = False  # 是否在换壁纸前自动下载新壁纸
_auto_rotate_download_last = 0.0  # 上次自动下载时间戳
_auto_rotate_timer: 'threading.Timer | None' = None


def _auto_rotate_worker():
    """定时随机换壁纸的工作线程。"""
    global _auto_rotate_running, _auto_rotate_timer, _auto_rotate_download_last
    if not _auto_rotate_running:
        return

    # 如果开启了自动下载，每小时最多下载一次，避免被屏蔽
    if _auto_rotate_download:
        now = time.time()
        if now - _auto_rotate_download_last > 3600:  # 至少间隔1小时
            _auto_rotate_download_last = now
            try:
                from downloaders import bing, unsplash
                bing.download_batch(str(WALLPAPERS_DIR), days=1)
                unsplash.download_batch(str(WALLPAPERS_DIR), count=2, resolution="1920x1080")
                _log.info("自动下载壁纸完成")
            except Exception as e:
                _log.warning("自动下载壁纸出错: %s", e)

    # 随机选一张壁纸
    try:
        images = []
        if WALLPAPERS_DIR.exists():
            for f in WALLPAPERS_DIR.glob("*.*"):
                if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    images.append(f)
        if images:
            chosen = random.choice(images)
            ok, _ = _set_windows_wallpaper(str(chosen.resolve()))
            if ok:
                _log.info("自动换壁纸 → %s", chosen.name)
            else:
                _log.warning("自动换壁纸失败: %s", chosen.name)
    except Exception as e:
        _log.error("自动换壁纸出错: %s", e)

    # 安排下一次
    if _auto_rotate_running:
        _auto_rotate_timer = threading.Timer(_auto_rotate_interval * 60, _auto_rotate_worker)
        _auto_rotate_timer.daemon = True
        _auto_rotate_timer.start()


class WallpaperAPIHandler(SimpleHTTPRequestHandler):
    """纯后端 API 处理器。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    # ── CORS 预检 ───────────────────────────────────────

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    # ── GET ──────────────────────────────────────────────

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/wallpapers/"):
            self._serve_wallpaper_file(path[len("/wallpapers/"):])
            return

        if path == "/api/meta":
            self._send_meta()
        elif path == "/api/images":
            self._send_images()
        elif path == "/api/today":
            self._send_today()
        elif path == "/api/favorites":
            self._send_favorites()
        elif path == "/api/stats":
            self._send_stats()
        elif path == "/api/auto-rotate/status":
            self._send_auto_rotate_status()
        else:
            # 静态文件服务：返回 index.html 或其他静态文件
            self._serve_static_file(path)

    # ── POST ─────────────────────────────────────────────

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/set-wallpaper":
            self._handle_set_wallpaper()
        elif path == "/api/download":
            self._handle_download()
        elif path == "/api/rotate":
            self._handle_rotate()
        elif path == "/api/auto-rotate/start":
            self._handle_auto_rotate_start()
        elif path == "/api/auto-rotate/stop":
            self._handle_auto_rotate_stop()
        elif path == "/api/favorites":
            self._handle_toggle_favorite()
        else:
            self._send_json({"ok": False, "error": "Not Found"}, 404)

    # ── DELETE ───────────────────────────────────────────

    def do_DELETE(self):
        path = urlparse(self.path).path
        prefix = "/api/wallpapers/"
        if path.startswith(prefix):
            filename = path[len(prefix):]
            self._handle_delete(filename)
        else:
            self._send_json({"ok": False, "error": "Not Found"}, 404)

    # ── 壁纸图片文件服务 ────────────────────────────────

    def _serve_wallpaper_file(self, filename: str) -> None:
        """返回 wallpapers/ 目录下的图片文件。"""
        import urllib.parse
        from urllib.parse import unquote

        filename = unquote(filename)

        # 安全检查：防止路径穿越
        if ".." in filename or "/" in filename or "\\" in filename:
            self._send_json({"ok": False, "error": "非法文件名"}, 400)
            return

        file_path = WALLPAPERS_DIR / filename
        if not file_path.exists() or not file_path.is_file():
            self._send_json({"ok": False, "error": f"文件不存在: {filename}"}, 404)
            return

        suffix = file_path.suffix.lower()
        mime_map = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }
        mime = mime_map.get(suffix, "application/octet-stream")

        try:
            with open(file_path, "rb") as f:
                content = f.read()

            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(content)
        except OSError as e:
            self._send_json({"ok": False, "error": f"读取失败: {e}"}, 500)

    # ── 静态文件服务 ──────────────────────────────────

    STATIC_FILES = {".html": "text/html; charset=utf-8",
                    ".js": "application/javascript; charset=utf-8",
                    ".css": "text/css; charset=utf-8",
                    ".json": "application/json; charset=utf-8",
                    ".svg": "image/svg+xml",
                    ".png": "image/png",
                    ".ico": "image/x-icon"}

    def _serve_static_file(self, path: str) -> None:
        """返回项目目录下的静态文件（index.html, script.js, styles.css 等）。"""
        # 根路径默认返回 index.html
        if path == "/":
            path = "/index.html"

        # 安全检查：防止路径穿越
        filename = path.lstrip("/")
        if ".." in filename:
            self._send_json({"ok": False, "error": "非法的路径"}, 400)
            return

        file_path = BASE_DIR / filename
        if not file_path.exists() or not file_path.is_file():
            self._send_json({"ok": False, "error": "Not Found"}, 404)
            return

        suffix = file_path.suffix.lower()
        mime = self.STATIC_FILES.get(suffix, "application/octet-stream")

        try:
            with open(file_path, "rb") as f:
                content = f.read()

            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(content)
        except OSError as e:
            self._send_json({"ok": False, "error": f"读取失败: {e}"}, 500)

    # ── API: 元数据 ──────────────────────────────────────

    def _send_meta(self):
        if not META_FILE.exists():
            self._send_json([])
            return
        try:
            mtime = META_FILE.stat().st_mtime
            if _CACHE['meta'] is not None and mtime == _CACHE['meta_mtime']:
                self._send_json(_CACHE['meta'])
                return
            with open(META_FILE, "rb") as f:
                data = json.load(f)
                _CACHE['meta'] = data
                _CACHE['meta_mtime'] = mtime
                self._send_json(data)
        except (OSError, json.JSONDecodeError):
            self._send_json([])

    # ── API: 图片文件列表 ─────────────────────────────────

    def _send_images(self):
        images = []
        if WALLPAPERS_DIR.exists():
            for f in sorted(WALLPAPERS_DIR.glob("*.*"),
                            key=lambda p: p.stat().st_mtime, reverse=True):
                if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    stat = f.stat()
                    images.append({
                        "name": f.name,
                        "size_kb": round(stat.st_size / 1024, 1),
                        "path": str(f.resolve()),
                    })
        self._send_json(images)

    # ── API: 今日壁纸 ─────────────────────────────────────

    def _send_today(self):
        """返回今天下载的壁纸列表。"""
        today = datetime.now().strftime("%Y-%m-%d")
        meta = self._load_meta()
        today_wallpapers = [m for m in meta if m.get("date") == today]
        self._send_json(today_wallpapers)

    # ── API: 收藏壁纸 ────────────────────────────────────

    def _send_favorites(self):
        """返回所有收藏的壁纸。"""
        meta = self._load_meta()
        favorites = [m for m in meta if m.get("favorite", False)]
        self._send_json(favorites)

    # ── API: 统计 ────────────────────────────────────────

    def _send_stats(self):
        """返回壁纸库统计信息。"""
        meta = self._load_meta()
        total = len(meta)
        total_size = 0
        source_count = {}
        for m in meta:
            src = m.get("source", "unknown")
            source_count[src] = source_count.get(src, 0) + 1

        # 统计实际文件大小
        if WALLPAPERS_DIR.exists():
            for f in WALLPAPERS_DIR.glob("*.*"):
                if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    total_size += f.stat().st_size

        favorite_count = sum(1 for m in meta if m.get("favorite", False))

        self._send_json({
            "total": total,
            "total_size_mb": round(total_size / 1024 / 1024, 2),
            "by_source": source_count,
            "favorites": favorite_count,
            "wallpapers_dir": str(WALLPAPERS_DIR.resolve()),
        })

    # ── API: 设置桌面壁纸 ─────────────────────────────────

    def _handle_set_wallpaper(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            try:
                data = json.loads(body)
                filename = data.get("filename", "")
            except (json.JSONDecodeError, TypeError):
                self._send_json({"ok": False, "error": "无效的 JSON"}, 400)
                return

            if not filename:
                self._send_json({"ok": False, "error": "缺少 filename"}, 400)
                return

            file_path = WALLPAPERS_DIR / filename
            if not file_path.exists():
                self._send_json({"ok": False, "error": f"文件不存在: {filename}"}, 404)
                return

            ok, msg = _set_windows_wallpaper(str(file_path.resolve()))
            self._send_json({"ok": ok, "error": msg if not ok else None})
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._send_json({"ok": False, "error": f"服务器错误: {e}"}, 500)

    # ── API: 触发下载 ────────────────────────────────────

    def _handle_download(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            source = "all"
            resolution = "1280x720"
            if body:
                try:
                    data = json.loads(body)
                    source = data.get("source", "all")
                    resolution = data.get("resolution", "1280x720")
                except (json.JSONDecodeError, TypeError):
                    pass

            from downloaders import bing, unsplash

            results = []
            threads = []
            result_lock = threading.Lock()

            def _run_bing():
                try:
                    paths = bing.download_batch(str(WALLPAPERS_DIR), days=3)
                    with result_lock:
                        for p in paths:
                            results.append({"source": "bing", "ok": True, "path": p})
                        if not paths:
                            results.append({"source": "bing", "ok": False, "error": "没有新壁纸可下载"})
                except Exception as e:
                    with result_lock:
                        results.append({"source": "bing", "ok": False, "error": str(e)})

            def _run_unsplash():
                try:
                    paths = unsplash.download_batch(
                        str(WALLPAPERS_DIR), count=3, resolution=resolution
                    )
                    with result_lock:
                        for p in paths:
                            results.append({"source": "unsplash", "ok": True, "path": p})
                        if not paths:
                            results.append({"source": "unsplash", "ok": False, "error": "没有新壁纸可下载"})
                except Exception as e:
                    with result_lock:
                        results.append({"source": "unsplash", "ok": False, "error": str(e)})

            tasks = []
            if source in ("bing", "all"):
                tasks.append(_run_bing)
            if source in ("unsplash", "all"):
                tasks.append(_run_unsplash)

            for task in tasks:
                t = threading.Thread(target=task)
                t.daemon = True
                threads.append(t)
                t.start()

            for t in threads:
                t.join(timeout=120)

            self._send_json({"ok": True, "results": results})
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._send_json({"ok": False, "error": f"服务器错误: {e}"}, 500)

    # ── API: 删除壁纸 ────────────────────────────────────

    def _handle_delete(self, filename: str):
        # 安全检查：防止路径穿越
        if ".." in filename or "/" in filename or "\\" in filename:
            self._send_json({"ok": False, "error": "非法的文件名"}, 400)
            return

        file_path = WALLPAPERS_DIR / filename
        if not file_path.exists():
            self._send_json({"ok": False, "error": f"文件不存在: {filename}"}, 404)
            return

        try:
            file_path.unlink()
        except OSError as e:
            self._send_json({"ok": False, "error": f"删除失败: {e}"}, 500)
            return

        # 同步从元数据中移除
        if META_FILE.exists():
            try:
                with open(META_FILE, "r", encoding="utf-8") as f:
                    all_meta = json.load(f)
                all_meta = [m for m in all_meta if m.get("filename") != filename]
                with open(META_FILE, "w", encoding="utf-8") as f:
                    json.dump(all_meta, f, ensure_ascii=False, indent=2)
            except (OSError, json.JSONDecodeError):
                pass

        self._send_json({"ok": True, "deleted": filename})

    # ── API: 随机换壁纸 ──────────────────────────────────

    def _handle_rotate(self):
        """从已下载壁纸中随机选一张设为桌面。"""
        try:
            images = []
            if WALLPAPERS_DIR.exists():
                for f in WALLPAPERS_DIR.glob("*.*"):
                    if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                        images.append(f)

            if not images:
                self._send_json({"ok": False, "error": "没有可用的壁纸"}, 404)
                return

            chosen = random.choice(images)
            ok, msg = _set_windows_wallpaper(str(chosen.resolve()))
            self._send_json({
                "ok": ok,
                "filename": chosen.name,
                "path": str(chosen.resolve()),
                "error": msg if not ok else None,
            })
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._send_json({"ok": False, "error": f"服务器错误: {e}"}, 500)

    # ── API: 自动轮换 ────────────────────────────────────

    def _send_auto_rotate_status(self):
        """返回自动轮换状态。"""
        self._send_json({
            "ok": True,
            "running": _auto_rotate_running,
            "interval": _auto_rotate_interval,
            "download": _auto_rotate_download,
        })

    def _handle_auto_rotate_start(self):
        """启动自动轮换。Body: {"interval": 5, "download": false} (分钟)"""
        global _auto_rotate_running, _auto_rotate_interval, _auto_rotate_download, _auto_rotate_timer

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        try:
            data = json.loads(body)
            interval = int(data.get("interval", 5))
            download = bool(data.get("download", False))
        except (json.JSONDecodeError, TypeError, ValueError):
            self._send_json({"ok": False, "error": "缺少有效的 interval (分钟)"}, 400)
            return

        if interval < 1:
            self._send_json({"ok": False, "error": "间隔至少 1 分钟"}, 400)
            return

        # 停止旧的定时器
        if _auto_rotate_timer:
            _auto_rotate_timer.cancel()
            _auto_rotate_timer = None

        _auto_rotate_running = True
        _auto_rotate_interval = interval
        _auto_rotate_download = download

        # 启动新的定时器
        _auto_rotate_timer = threading.Timer(interval * 60, _auto_rotate_worker)
        _auto_rotate_timer.daemon = True
        _auto_rotate_timer.start()

        _log.info("自动换壁纸已启动，间隔 %d 分钟，自动下载=%s", interval, download)
        self._send_json({
            "ok": True,
            "running": True,
            "interval": interval,
            "download": download,
        })

    def _handle_auto_rotate_stop(self):
        """停止自动轮换。"""
        global _auto_rotate_running, _auto_rotate_download, _auto_rotate_timer

        _auto_rotate_running = False
        _auto_rotate_download = False
        if _auto_rotate_timer:
            _auto_rotate_timer.cancel()
            _auto_rotate_timer = None

        _log.info("自动换壁纸已停止")
        self._send_json({
            "ok": True,
            "running": False,
            "interval": 0,
        })

    # ── API: 收藏/取消收藏 ────────────────────────────────

    def _handle_toggle_favorite(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        try:
            data = json.loads(body)
            filename = data.get("filename", "")
        except (json.JSONDecodeError, TypeError):
            self._send_json({"ok": False, "error": "无效的 JSON"}, 400)
            return

        if not filename:
            self._send_json({"ok": False, "error": "缺少 filename"}, 400)
            return

        meta = self._load_meta()
        found = None
        for m in meta:
            if m.get("filename") == filename:
                m["favorite"] = not m.get("favorite", False)
                found = m
                break

        if not found:
            self._send_json({"ok": False, "error": f"壁纸不存在: {filename}"}, 404)
            return

        self._save_meta(meta)
        self._send_json({
            "ok": True,
            "filename": filename,
            "favorite": found["favorite"],
        })

    # ── 元数据读写辅助 ──────────────────────────────────

    def _load_meta(self) -> list:
        """读取元数据 JSON。"""
        if not META_FILE.exists():
            return []
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return []

    def _save_meta(self, data: list) -> None:
        """写入元数据 JSON。"""
        try:
            with open(META_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            _CACHE['meta'] = None
            _CACHE['stats'] = None
        except OSError:
            pass

    # ── 通用 JSON 响应 ───────────────────────────────────

    def _send_json(self, data, status=200):
        try:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                self.send_error(500, f"响应失败: {e}")
            except Exception:
                pass

    # ── 日志（兼容 GBK） ──────────────────────────────────

    def log_message(self, fmt, *args):
        msg = f"  [{args[1]}] {args[0]} {args[2]}\n"
        try:
            sys.stderr.write(msg)
        except UnicodeEncodeError:
            sys.stderr.write(
                msg.encode("utf-8", errors="replace").decode("gbk", errors="replace")
            )


# ── Windows 设置壁纸 ─────────────────────────────────────

def _set_windows_wallpaper(image_path: str) -> tuple[bool, str]:
    """用 ctypes 直接调用 Win32 API 设置桌面壁纸（更稳定）。"""
    import ctypes
    from pathlib import Path
    import traceback

    try:
        abs_path = str(Path(image_path).resolve())
        # SPI_SETDESKWALLPAPER = 0x0014, SPIF_UPDATE = 0x02
        result = ctypes.windll.user32.SystemParametersInfoW(0x0014, 0, abs_path, 0x02)
        if result:
            return (True, "")
        else:
            error_code = ctypes.GetLastError()
            return (False, f"设置壁纸失败 (错误码: {error_code})")
    except Exception as e:
        traceback.print_exc()
        return (False, f"设置壁纸出错: {e}")


# ── 启动入口 ─────────────────────────────────────────────

def main():
    # 如果是 pythonw 运行（无控制台），隐藏控制台窗口
    try:
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="壁纸后端 API 服务")
    parser.add_argument("--port", "-p", type=int, default=8080,
                        help="端口号 (默认: 8080)")
    args = parser.parse_args()

    server = ThreadedHTTPServer(("127.0.0.1", args.port), WallpaperAPIHandler)
    print(f"\n  壁纸 API 服务已启动 -> http://127.0.0.1:{args.port}")
    print(f"  API 列表:")
    print(f"    GET   /api/meta                    壁纸元数据")
    print(f"    GET   /api/images                  壁纸文件列表")
    print(f"    GET   /api/today                   今日壁纸")
    print(f"    GET   /api/favorites               收藏壁纸")
    print(f"    GET   /api/stats                   壁纸统计")
    print(f"    POST  /api/download                触发下载")
    print(f"    POST  /api/set-wallpaper           设置桌面壁纸")
    print(f"    POST  /api/rotate                  随机换壁纸")
    print(f"    POST  /api/favorites               收藏/取消收藏")
    print(f"    DELETE /api/wallpapers/&lt;filename&gt;   删除壁纸")
    print(f"  按 Ctrl+C 停止\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  服务已关闭")
        server.server_close()


if __name__ == "__main__":
    main()
