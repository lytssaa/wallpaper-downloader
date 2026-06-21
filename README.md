# WallStream — 桌面壁纸管理工具

自动下载、浏览、管理 Windows 桌面壁纸，支持定时自动换壁纸。

![screenshot](https://img.shields.io/badge/Platform-Windows-blue)
![Python](https://img.shields.io/badge/Python-3.13%2B-purple)

## 功能

- **壁纸下载** — 一键拉取 Bing 每日壁纸 + Unsplash 随机图片
- **画廊浏览** — 缩略图网格，懒加载，按全部/今日/收藏筛选
- **设为桌面** — 点击图片即可设为 Windows 桌面壁纸
- **定时换壁纸** — 设置间隔（1分钟~2小时），后台自动轮换
- **自动下载** — 定时换壁纸前自动从 Bing/Unsplash 下载新壁纸
- **收藏管理** — 标记收藏壁纸，方便快速筛选
- **删除管理** — 不满意直接删除
- **系统托盘** — 后台运行不占终端，右下角绿色图标，右键菜单操作

## 快速开始

### 环境要求

- Python 3.13+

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

## 项目结构

```
wallpaper-downloader/
├── server.py              # 后端 API 服务
├── tray_server.py         # 系统托盘启动器
├── index.html             # 前端页面
├── script.js              # 前端交互
├── styles.css             # 界面样式
├── 启动壁纸服务.bat        # 后台启动脚本
├── 停止壁纸服务.bat        # 停止脚本
├── downloaders/
│   ├── bing.py            # Bing 壁纸下载器
│   └── unsplash.py        # Unsplash 下载器
├── utils/
│   └── metadata.py        # 元数据管理
└── wallpapers/            # 下载的壁纸文件
```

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
| POST | `/api/favorites` | 收藏/取消收藏 |
| DELETE | `/api/wallpapers/<filename>` | 删除壁纸 |

## License

MIT
