# AmazonSpider

Windows 亚马逊 / TikTok Shop 数据采集器，提供桌面版与本地 Web 版，基于对 20 多个开源项目的调研重新实现。

- 桌面版（tkinter）与 Web 版（浏览器访问 `127.0.0.1`）
- 22 个亚马逊站点；TikTok Shop 美区商品搜索
- 任务：商品搜索 / 商品详情 / 商品评论
- 4 种采集引擎，可按抗封强度切换
- 导出：CSV / Excel / JSON / SQLite
- Cookie 可手动填、导入 cookies.txt / JSON，或直接从 Chrome / Edge / Firefox 读取
- 代理池、QPS 限速、随机 UA、货币固定、软验证自动通过、空壳页检测

## Web 版（浏览器界面）

![Web 首页](docs/screenshots/web-01-home.png)

![Web 采集结果](docs/screenshots/web-02-results.png)

![Cookie 导入](docs/screenshots/web-03-cookie.png)

启动后浏览器打开 `http://127.0.0.1:8765/`，数据与日志实时刷新，任务结束后直接下载 CSV / Excel / JSON / SQLite。

```powershell
python web_main.py
```

或双击仓库根目录的 `启动Web版.bat`（自动使用 `scrapling` 虚拟环境并打开浏览器）。端口被占用时会自动顺延，也可指定：

```powershell
python web_main.py --port 9000
```

Web 版特性：

- 左侧配置任务，右侧实时显示统计、进度、结果表格、运行日志和下载按钮
- Cookie 三种导入方式：浏览器读取（Chrome / Edge / Firefox，走 DPAPI 解密）、文件导入（Netscape `cookies.txt`、EditThisCookie / Playwright JSON）、手动粘贴
- 结果支持 `?task=<id>` 重新打开，例如 `http://127.0.0.1:8765/?task=c2c6a23ad6e8`
- 只监听 `127.0.0.1`，不对外网开放

TikTok Shop 说明：只开放美国商店，出口 IP 不在美国会返回 `404` 或 Security Check。请在美国代理环境运行，并把代理填到「高级设置 → 代理列表」。当前实现走页面同款 SSR 数据接口（`?__loader=...`），无需 X-Bogus 签名；翻页依赖接口返回的 `page_token`，部分关键词只有首屏数据。

## 桌面版

![主界面与运行日志](docs/screenshots/01-main.png)

![结果数据](docs/screenshots/02-results.png)

![四种采集引擎](docs/screenshots/03-engines.png)

## 快速开始

仓库不包含打包产物，先安装依赖并从源码运行：

```powershell
python -m pip install -r requirements.txt
python web_main.py     # Web 版
python main.py         # 桌面版
```

需要单文件 exe 时按下方「重新打包」生成 `dist\AmazonSpider.exe`，双击即可（首次启动约 5–15 秒）。

界面中：

1. 选任务类型与站点
2. 搜索任务填关键词（每行一个）；详情/评论填 ASIN 或商品链接
3. 设置页数、导出格式
4. 点「开始采集」

结果实时显示在「结果数据」页，同时写入输出目录。

## 采集引擎

| 引擎 | 速度 | 抗封 | 说明 |
|------|------|------|------|
| 标准 HTTP | 1–5 秒/页 | 中 | curl_cffi Chrome TLS 指纹，自动提交亚马逊软验证表单 |
| Scrapling HTTP | 1–5 秒/页 | 中高 | Scrapling 的 stealthy headers + 指纹伪装 |
| Patchright 隐身浏览器 | 20–60 秒/页 | 高 | Scrapling StealthySession，Chromium 反检测 |
| Camoufox 隐身浏览器 | 20–40 秒/页 | 最高 | 本地 Camoufox（Firefox 定制指纹），自动点击/提交软验证页 |

桌面版默认「标准 HTTP」，Web 版默认「Scrapling HTTP」（实测在部分 IP 上标准 HTTP 会拿到空壳页）。大量抓取或频繁遇到验证页时，用「Camoufox」。Camoufox 引擎需要本机浏览器路径，程序会自动查找 `C:\tools\camoufox\*\camoufox.exe`，也可在界面中手动选择。

## 参数说明

- **页数**：搜索任务为结果页数（每页约 16–22 个商品）；评论任务为评论页数；详情任务忽略。
- **并发**：HTTP 引擎建议 3–6。隐身浏览器引擎强制单线程。
- **QPS**：全局请求速率上限，0 表示不限。被限流时填 1–2。
- **重试**：单请求失败后的最大尝试次数，含验证码与空壳页。
- **代理**：每行一个，`http://ip:port`、`http://user:pass@ip:port` 或 `socks5://...`，每次请求轮换。
- **货币**：桌面版默认跟随出口 IP；Web 版默认 USD。选其他币种会通过 `i18n-prefs` Cookie 固定。
- **Cookie**：评论任务必须。Web 版可在「导入 Cookie」里从浏览器读取或导入文件；桌面版直接粘贴 Cookie 字符串。

## 输出

输出目录默认是 exe 同级的 `output`。文件名格式：

```
<前缀>_<站点任务>_<时间戳>.csv / .xlsx / .json / .db
```

同时生成 `<前缀>_log.txt` 运行日志。表格最多显示 3000 行，导出包含全部数据。

字段：

- 搜索：ASIN、标题、价格、评分、评论数、广告、图片、链接
- 详情：ASIN、标题、价格、评分、评论数、品牌、库存状态、卖家、主图、五点描述、链接
- 评论：ASIN、评论ID、标题、评分、日期、作者、已验证、有用数、页码、内容、链接

## 关于评论

2026 年起亚马逊已对未登录访问下线公开评论页（`/product-reviews/...` 返回 404 或跳转登录）。因此：

- 评论任务**必须填写登录后的 Cookie**；
- 未填 Cookie 时程序仍会尝试详情页评论与 AJAX 接口，但通常拿不到数据；
- 拿不到时日志会明确提示，不会静默失败。

获取 Cookie：浏览器登录 amazon 站点 → F12 → Network → 任意请求 → 复制 Request Headers 里的 `Cookie` 整行。

## 从源码运行

```powershell
python main.py
```

需要浏览器引擎时，另装 Scrapling 的浏览器与 Camoufox：

```powershell
pip install "scrapling[all]"
scrapling install --force
pip install camoufox
```

Camoufox 浏览器本体可放在任意目录，程序会自动探测 `C:\tools\camoufox\*\camoufox.exe`，也可在界面中手动选择。

## 重新打包

```powershell
build.bat
```

或手动：

```powershell
python -m PyInstaller --noconfirm --clean --onefile --windowed --name AmazonSpider --collect-all curl_cffi --collect-all scrapling --collect-all camoufox --collect-all patchright --collect-submodules playwright --hidden-import bs4 --hidden-import lxml --hidden-import openpyxl --exclude-module tests main.py
```

## 自检

```powershell
dist\AmazonSpider.exe --selftest
```

结果写入 exe 同目录的 `selftest.txt`，可确认依赖是否随包。

## 目录结构

```
main.py                 入口（GUI / --selftest）
web_main.py             Web 版入口（Flask，默认 127.0.0.1:8765）
app/
  config.py             站点映射、引擎、货币、列定义
  headers.py            UA 池、请求头、风控特征
  fetcher.py            四引擎请求层、代理池、限速、软验证、空壳检测
  parsers.py            搜索/详情/评论多级选择器解析
  engine.py             任务编排、线程池、去重、统计
  exporter.py           CSV/Excel/JSON/SQLite 导出
  gui.py                tkinter 界面
  web.py                Flask 接口、任务管理、Cookie 导入
  cookies.py            cookies.txt / JSON / 浏览器 Cookie 解析
  tiktok.py             TikTok Shop 美区商品搜索
web/                    Web 前端（原生 HTML/CSS/JS，无构建步骤）
tests/                  离线解析测试、线上探测、端到端测试
docs/                   调研分析、界面截图
build.bat               打包脚本
```

## 已知限制

- 亚马逊风控与出口 IP 强相关。同一 IP 连续请求会提高验证页概率，长时间任务建议配代理并降低 QPS。Web 版默认用 Scrapling HTTP 引擎，标准 HTTP 在部分 IP 上会拿到空壳页。
- TikTok Shop 仅对美国出口开放，非美区 IP 会 404；商品翻页受接口 `page_token` 限制，不保证能拿到全部页。
- 页面结构改版可能导致部分字段为空，选择器集中在 `app/parsers.py`，便于维护。
- 隐身浏览器引擎单线程，速度慢；Camoufox 首次启动会加载浏览器，约 10–20 秒。
- 评论数据依赖登录 Cookie，且亚马逊可能随时调整评论接口。
