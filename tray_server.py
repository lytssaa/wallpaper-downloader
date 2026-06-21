"""
壁纸服务 - 系统托盘版 (win32gui)
使用 Windows 原生 API，比 pystray 稳定且快速。
"""
import os
import sys
import threading
import webbrowser
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = str(BASE_DIR / "tray_debug.log")


def log(msg: str):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


log("=== 壁纸托盘服务启动 (win32) ===")

try:
    import server as sv
    log("server.py 导入成功")
except Exception as e:
    log(f"server.py 导入失败: {e}")
    raise

SERVER_PORT = 8080

# ── win32gui 托盘 ───────────────────────────────────


class WallStreamTray:
    """使用 win32gui 创建原生 Windows 托盘图标。"""

    def __init__(self):
        import win32gui
        import win32con
        import win32api

        self.win32gui = win32gui
        self.win32con = win32con
        self.win32api = win32api

        # 注册窗口类
        hinst = win32api.GetModuleHandle(None)
        wc = win32gui.WNDCLASS()
        wc.hInstance = hinst
        wc.lpszClassName = "WallStreamTrayClass"
        wc.lpfnWndProc = self._wnd_proc
        self.class_atom = win32gui.RegisterClass(wc)

        # 创建隐藏窗口
        self.hwnd = win32gui.CreateWindowEx(
            0, self.class_atom, "WallStream", 0,
            0, 0, 0, 0, 0, 0, hinst, None
        )
        win32gui.UpdateWindow(self.hwnd)

        # 加载图标
        try:
            from PIL import Image, ImageDraw
            img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.ellipse([2, 2, 30, 30], fill=(16, 185, 129, 255))
            draw.polygon([(16, 5), (27, 16), (16, 27), (5, 16)], fill="white")

            # 写入临时 ICO 文件再加载（最可靠的方式）
            ico_path = str(BASE_DIR / "tray_icon.ico")
            img.save(ico_path, format="ICO", sizes=[(32, 32)])
            self.hicon = win32gui.LoadImage(
                0, ico_path, win32con.IMAGE_ICON, 32, 32, win32con.LR_LOADFROMFILE
            )
        except Exception as e:
            log(f"图标加载失败: {e}")
            self.hicon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)

        # 添加托盘图标
        flags = 2 | 4 | 1  # NIF_ICON | NIF_TIP | NIF_MESSAGE
        self.nid = (self.hwnd, 0, flags,
                    win32con.WM_USER + 1, self.hicon, "壁纸服务运行中")
        win32gui.Shell_NotifyIcon(0, self.nid)  # NIM_ADD = 0

        log("托盘图标已添加")

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        if msg == self.win32con.WM_USER + 1:
            if lparam == self.win32con.WM_RBUTTONUP:
                self._show_menu(hwnd)
            elif lparam == self.win32con.WM_LBUTTONDBLCLK:
                webbrowser.open(f"http://127.0.0.1:{SERVER_PORT}")
        elif msg == self.win32con.WM_DESTROY:
            self.win32gui.PostQuitMessage(0)
        return self.win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _show_menu(self, hwnd):
        menu = self.win32gui.CreatePopupMenu()
        self.win32gui.AppendMenu(menu, self.win32con.MF_STRING, 1, "打开浏览器(&O)")
        self.win32gui.AppendMenu(menu, self.win32con.MF_SEPARATOR, 0, "")
        self.win32gui.AppendMenu(menu, self.win32con.MF_STRING, 2, "退出(&X)")

        pos = self.win32gui.GetCursorPos()
        self.win32gui.SetForegroundWindow(hwnd)
        cmd = self.win32gui.TrackPopupMenu(
            menu, self.win32con.TPM_LEFTALIGN | self.win32con.TPM_RETURNCMD,
            pos[0], pos[1], 0, hwnd, None
        )
        self.win32gui.PostMessage(hwnd, self.win32con.WM_NULL, 0, 0)

        if cmd == 1:
            webbrowser.open(f"http://127.0.0.1:{SERVER_PORT}")
        elif cmd == 2:
            self.win32gui.Shell_NotifyIcon(2, self.nid)  # NIM_DELETE = 2
            self.win32gui.DestroyWindow(hwnd)
            os._exit(0)

        self.win32gui.DestroyMenu(menu)

    def run(self):
        """运行消息循环。"""
        self.win32gui.PumpMessages()


def main():
    # 隐藏控制台窗口（python.exe 运行时自动隐藏）
    try:
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    except Exception:
        pass

    sv._log.disabled = True

    # 启动 HTTP 服务
    srv = sv.ThreadedHTTPServer(("127.0.0.1", SERVER_PORT), sv.WallpaperAPIHandler)
    log(f"HTTP 服务已启动 -> http://127.0.0.1:{SERVER_PORT}")

    # 启动服务器线程
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    # 创建并运行托盘图标（主线程消息循环）
    tray = WallStreamTray()
    log("消息循环开始")
    tray.run()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"FATAL: {e}")
        raise
