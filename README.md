# Prism 2.0 — 本地全网多源搜片聚合台 & 纸飞机极搜联动

一个本地运行的**全网多源聚合搜索桌面小应用 + Chrome/Edge 浏览器插件**：
- **27 个并发搜索源**（6 大分类：纸飞机极搜、福利姬/Cosplay/创作者、日韩 JAV、主流视频站、3D/动漫、全网搜索引擎兜底）
- **纸飞机极搜 / 快搜联动**：支持连接 `@kuai` / `@jisou` 等任意 Telegram 搜片机器人（扫码/手机号登录、类型筛选、自动翻页、广告过滤、`tg://` 一键直达），也支持免登录公开 TG 检索
- **智能自动翻译搜索**：内置搜片专属词典 + Google Translate 缓存，搜中文自动翻成英文发给海外源、保留中文原词给纸飞机与中文源、番号与英文 ID 自动识别不乱翻，支持卡片外文标题一键译中文
- **独立桌面小应用**：基于 `pywebview`（Edge WebView2）原生深色窗口，内置后端服务，关闭自动退出
- **Chrome / Edge 扩展（MV3）**：划词悬浮搜、右键分分类直达、地址栏 `prism 关键词` / `prism tg 关键词`

## 快速开始

```bash
git clone https://github.com/czh944002-glitch/prism.git
cd prism
pip install -r requirements.txt
```

### 方式一：启动桌面独立小应用（Windows 推荐，无黑框）
- 双击 `Prism.vbs` 或 `启动Prism.bat`
- 或命令行运行 `python app.py`

### 方式二：仅启动本地网页服务

```bash
python server.py
# 浏览器打开 http://127.0.0.1:8765
```

> 要求 Python 3.9+；服务默认跟随系统 `HTTP_PROXY` / `HTTPS_PROXY` 环境变量，也可在界面右上角 `⚙` 自定义代理。

### 安装浏览器插件（Chrome / Edge）
1. 打开 `chrome://extensions` 并开启右上角「开发者模式」；
2. 点击「加载已解压的扩展程序」，选择本仓库目录（`manifest.json` 就在根目录）；
3. 保持桌面小应用或 `server.py` 运行即可使用划词搜索、右键菜单与地址栏 `prism 关键词`。

> 注：所有源码顶部均设置了 `sys.dont_write_bytecode = True`，不会生成 `__pycache__` 触发 Chrome 拦截。

## 27 个聚合源（6 大分类）

| 分类 | 包含源 | 特点 |
|---|---|---|
| **✈ 纸飞机极搜** | `tg_jisou`（`@kuai` / `@jisou` / 自定义机器人）、`tg_web`（TG 公开索引 + 自定义 `t.me/s/` 频道） | 支持扫码/手机号连接纸飞机机器人，筛选视频/图片/频道/最新与自动翻页，带 `✈ 纸飞机直达` 按钮；免登录也能搜公开频道 |
| **🎭 福利姬 / Cos** | NoodleMag、EroMe、Coomer (OnlyFans/Fansly)、Kemono (Patreon/Fanbox/Fantia)、RedGifs | 专攻福利姬、Cosplay、画师合集与全网聚合 |
| **🎌 日韩 / JAV** | MissAV (中字+预览)、Netflav、JAVHD、JavGG | 支持番号、中文标题、中文字幕与悬停预览 |
| **📺 主流视频站** | Pornhub、XVideos、XNXX、xHamster、YouPorn、Tube8、TNAFlix、PornTrex、EPorner、Porn300、RedTube | 欧美主流全覆盖，多数支持悬停 mp4/webm 预览 |
| **🎨 3D / 动漫** | Iwara (3D MMD)、Rule34Video (3D/SFM)、e621 | 3D 动漫与图站视频 |
| **🌐 全网引擎** | 全网网页（无过滤搜索）、全网视频（Bing Videos） | 兜底覆盖 X/Twitter、冷门站点与全网视频 |

## 使用「✈ 纸飞机极搜」

1. **免登录即用**：切换「✈ 纸飞机极搜」分类，其中的「✈ TG公开索引」无需登录即可使用，也可在右上角 `⚙` 添加想直搜的公开频道用户名。
2. **连接 `@kuai` / `@jisou` 完整极搜**：
   - 前往 [my.telegram.org/apps](https://my.telegram.org/apps) 创建一个应用，获取 `api_id` 和 `api_hash`；
   - 点击 Prism 顶栏 **`✈ TG极搜`** → 填入 `api_id`、`api_hash` 与机器人列表（默认 `kuai, jisou`）→ 保存配置；
   - 点击 **「生成登录二维码」**，用手机 Telegram（设置 → 设备 → 连接桌面设备）扫一扫即可完成连接（也支持手机号 + 两步验证）。

## 目录结构

```
prism/
├─ app.py                桌面小应用入口（WebView2 + 内嵌后端）
├─ server.py             HTTP 服务、并发聚合管线、代理、SQLite、设置 API
├─ adapters.py           27 个站点适配器（6 大分类）
├─ tg_client.py          纸飞机极搜 / 快搜 MTProto 客户端
├─ translator.py         搜片词典 + 自动翻译路由模块
├─ static/
│  ├─ index.html         单页前端
│  └─ prism.ico          应用图标
├─ manifest.json / background.js / content.js / content.css / popup.html / popup.js  浏览器插件（MV3）
├─ Prism.vbs / 启动Prism.bat  Windows 一键启动脚本
├─ config.example.json   配置模板（首次运行自动生成本地 config.json）
├─ requirements.txt      可选增强依赖列表
└─ selftest.py           端到端自测脚本
```

## 安全与隐私说明

- 服务仅监听 `127.0.0.1`，不对外网暴露；`/thumb` 与 `/media` 代理仅放行各适配器白名单域名。
- `config.json`、`prism.db`、`*.session` 已全部加入 `.gitignore`，本地搜索记录、收藏与 Telegram 会话仅保存在你本机，不会被上传。
- 内置违禁词全局过滤（命中相关违禁词的条目直接丢弃）。
