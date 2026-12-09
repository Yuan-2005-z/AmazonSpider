# -*- coding: utf-8 -*-
"""全局配置：站点映射、请求常量。"""

APP_NAME = "AmazonSpider"
APP_TITLE = "AmazonSpider - 亚马逊数据采集器"
APP_VERSION = "1.0.0"

# 站点 -> (域名, Accept-Language)
SITES = {
    "美国 (amazon.com)":        ("www.amazon.com",    "en-US,en;q=0.9"),
    "英国 (amazon.co.uk)":      ("www.amazon.co.uk",  "en-GB,en;q=0.9"),
    "德国 (amazon.de)":         ("www.amazon.de",     "de-DE,de;q=0.9"),
    "法国 (amazon.fr)":         ("www.amazon.fr",     "fr-FR,fr;q=0.9"),
    "意大利 (amazon.it)":       ("www.amazon.it",     "it-IT,it;q=0.9"),
    "西班牙 (amazon.es)":       ("www.amazon.es",     "es-ES,es;q=0.9"),
    "加拿大 (amazon.ca)":       ("www.amazon.ca",     "en-CA,en;q=0.9"),
    "日本 (amazon.co.jp)":      ("www.amazon.co.jp",  "ja-JP,ja;q=0.9"),
    "中国 (amazon.cn)":         ("www.amazon.cn",     "zh-CN,zh;q=0.9"),
    "印度 (amazon.in)":         ("www.amazon.in",     "en-IN,en;q=0.9"),
    "巴西 (amazon.com.br)":     ("www.amazon.com.br", "pt-BR,pt;q=0.9"),
    "墨西哥 (amazon.com.mx)":   ("www.amazon.com.mx", "es-MX,es;q=0.9"),
    "澳大利亚 (amazon.com.au)": ("www.amazon.com.au", "en-AU,en;q=0.9"),
    "荷兰 (amazon.nl)":         ("www.amazon.nl",     "nl-NL,nl;q=0.9"),
    "瑞典 (amazon.se)":         ("www.amazon.se",     "sv-SE,sv;q=0.9"),
    "波兰 (amazon.pl)":         ("www.amazon.pl",     "pl-PL,pl;q=0.9"),
    "新加坡 (amazon.sg)":       ("www.amazon.sg",     "en-SG,en;q=0.9"),
    "阿联酋 (amazon.ae)":       ("www.amazon.ae",     "en-AE,ar;q=0.9"),
    "沙特 (amazon.sa)":         ("www.amazon.sa",     "ar-SA,en;q=0.9"),
    "土耳其 (amazon.com.tr)":   ("www.amazon.com.tr", "tr-TR,tr;q=0.9"),
    "埃及 (amazon.eg)":         ("www.amazon.eg",     "ar-EG,en;q=0.9"),
    "比利时 (amazon.com.be)":   ("www.amazon.com.be", "nl-BE,fr;q=0.9"),
}

DEFAULT_SITE = "美国 (amazon.com)"

# 任务类型
TASK_SEARCH = "商品搜索"
TASK_PRODUCT = "商品详情"
TASK_REVIEW = "商品评论"
TASKS = [TASK_SEARCH, TASK_PRODUCT, TASK_REVIEW]

# TikTok Shop 商品搜索（独立平台，Web 版使用）
TASK_TIKTOK = "TikTok 商品"
COLUMNS_TIKTOK = [
    "商品ID", "标题", "品牌", "价格", "原价", "折扣", "币种",
    "评分", "评论数", "销量", "店铺", "店铺ID", "图片", "链接", "关键词", "页码",
]

# 结果表列定义
COLUMNS_SEARCH = ["ASIN", "标题", "价格", "评分", "评论数", "广告", "图片", "链接"]
COLUMNS_PRODUCT = ["ASIN", "标题", "价格", "评分", "评论数", "品牌", "库存状态", "卖家", "主图", "五点描述", "链接"]
COLUMNS_REVIEW = ["ASIN", "评论ID", "标题", "评分", "日期", "作者", "已验证", "有用数", "页码", "内容", "链接"]

COLUMNS = {
    TASK_SEARCH: COLUMNS_SEARCH,
    TASK_PRODUCT: COLUMNS_PRODUCT,
    TASK_REVIEW: COLUMNS_REVIEW,
    TASK_TIKTOK: COLUMNS_TIKTOK,
}

# 采集引擎
ENGINES = {
    "标准 HTTP（最快，curl_cffi）": "http",
    "Scrapling HTTP（指纹伪装）": "scrapling",
    "隐身浏览器 Patchright（较慢）": "stealth",
    "Camoufox 隐身浏览器（最稳）": "camoufox",
}
DEFAULT_ENGINE_LABEL = "标准 HTTP（最快，curl_cffi）"

# 货币偏好（通过 i18n-prefs Cookie 生效，仅对支持该 Cookie 的站点有效）
CURRENCY_AUTO = "自动（跟随 IP）"
CURRENCIES = [
    CURRENCY_AUTO, "USD", "CNY", "EUR", "GBP", "JPY", "CAD", "AUD",
    "INR", "BRL", "MXN", "SGD", "AED", "SAR", "TRY", "SEK", "PLN", "EGP",
]

# 并发与重试默认值
DEFAULT_WORKERS = 4
DEFAULT_PAGES = 1
DEFAULT_TIMEOUT = 25
DEFAULT_RETRIES = 3
DEFAULT_DELAY_MIN = 1.0
DEFAULT_DELAY_MAX = 3.0
MAX_WORKERS = 16
