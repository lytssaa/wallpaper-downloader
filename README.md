# WallStream — 桌面壁纸管理工具

自动下载、浏览、管理 Windows 桌面壁纸，支持定时自动换壁纸。

![Platform](https://img.shields.io/badge/Platform-Windows-blue)
![Python](https://img.shields.io/badge/Python-3.13%2B-purple)
![License](https://img.shields.io/badge/License-MIT-green)

---

## 它是什么

WallStream 是一个运行在本地的 Windows 壁纸管理工具。它从 **Bing 每日精选**、**Unsplash**、**必汇壁纸**、**美图集**、**LoremFlickr** 等多个来源自动拉取高质量图片，通过浏览器界面管理你的壁纸库，支持定时自动换壁纸，以系统托盘方式后台静默运行，不占用终端窗口。

---

## 适合谁用

| 人群 | 场景 |
|------|------|
| 🖥️ **重度 PC 用户** | 每天盯着桌面几个小时，厌倦了一成不变的壁纸，想让桌面保持新鲜感 |
| 📸 **摄影 / 美学爱好者** | 希望欣赏 Bing 世界级风景图和 Unsplash 高清摄影，而不是随便找张图 |
| 💻 **开发者 / 折腾党** | 想要一个轻量、可控的本地工具，而不是装个臃肿的第三方软件 |
| 🎨 **设计师** | 需要灵感参考图，顺手收藏几张喜欢的构图和配色 |
| 🏢 **办公室白领** | 展示机、陈列屏需要定时自动更换壁纸，无人值守也能正常轮播 |

---

## 使用场景

**场景一：每天自动刷新桌面**  
早上开电脑，WallStream 已经在后台悄悄下好了今天的 Bing 日历图。不用手动操作，桌面每天都是新的。

**场景二：定时轮换壁纸**  
在公司展示屏或家里的副屏上，设置 30 分钟自动换一张，图片全部来自 Unsplash 高清库，视觉效果远好于截图。

**场景三：建立个人壁纸收藏库**  
浏览画廊时，对某张图片一眼喜欢，点收藏。以后筛选「收藏」直接设为桌面，不用翻文件夹找图。

**场景四：精简管理，手动清理**  
下了一批图，有几张不满意，直接在界面里删掉，清爽。

---

## 功能

- **壁纸下载** — 一键拉取 Bing 每日壁纸 + Unsplash 随机图片 + 必汇壁纸 + 美图集 + LoremFlickr
- **画廊浏览** — 缩略图网格，懒加载，按全部 / 今日 / 收藏筛选
- **设为桌面** — 点击图片即可设为 Windows 桌面壁纸
- **定时换壁纸** — 设置间隔（1 分钟 ~ 2 小时），后台自动轮换
- **自动下载** — 定时换壁纸前自动从 Bing / Unsplash 下载新壁纸
- **收藏管理** — 标记收藏壁纸，方便快速筛选
- **删除管理** — 不满意直接删除
- **系统托盘** — 后台运行不占终端，右下角绿色图标，右键菜单操作

---

## 快速开始

### 环境要求

- Python 3.13+
- Windows 10 / 11

### 安装

```bash
# 安装依赖
pip install requests

# 启动服务（终端模式）
python server.py

# 浏览器打开
http://localhost:8080
```

### 后台运行（推荐）

双击 **`启动壁纸服务.bat`**，右下角任务栏出现绿色 W 图标，表示服务已运行。

右键图标可打开浏览器或退出服务。

---

## 项目结构

```
wallpaper-downloader/
├── server.py              # 后端 API 服务
├── tray_server.py         # 系统托盘启动器
├── index.html             # 前端页面
├── script.js              # 前端交互
├── styles.css             # 界面样式
├── sources.json           # 壁纸源配置
├── tray_icon.ico          # 托盘图标
├── 启动壁纸服务.bat        # 后台启动脚本
├── 停止壁纸服务.bat        # 停止脚本
├── downloaders/
│   ├── __init__.py
│   ├── bing.py            # Bing 壁纸下载器
│   ├── unsplash.py        # Unsplash 下载器
│   ├── bizhihui.py        # 必汇壁纸下载器
│   ├── loremflickr.py      # LoremFlickr 下载器
│   ├── meituji.py          # 美图集下载器
│   ├── scraper.py          # 通用爬虫
│   └── source_manager.py   # 壁纸源管理
├── utils/
│   ├── __init__.py
│   ├── metadata.py        # 元数据管理
│   ├── image_utils.py     # 图片工具
│   └── site_analyzer.py    # 网站分析工具
└── wallpapers/            # 下载的壁纸文件
```

---

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/meta` | 壁纸元数据 |
| GET | `/api/images` | 壁纸文件列表 |
| GET | `/api/today` | 今日壁纸 |
| GET | `/api/favorites` | 收藏壁纸 |
| GET | `/api/stats` | 壁纸统计 |
| GET | `/api/auto-rotate/status` | 自动轮换状态 |
| POST | `/api/download` | 触发下载 |
| POST | `/api/set-wallpaper` | 设置桌面壁纸 |
| POST | `/api/rotate` | 随机换壁纸 |
| POST | `/api/auto-rotate/start` | 启动定时换壁纸 |
| POST | `/api/auto-rotate/stop` | 停止定时换壁纸 |
| POST | `/api/favorites` | 收藏 / 取消收藏 |
| DELETE | `/api/wallpapers/<filename>` | 删除壁纸 |

---

## License

MIT
