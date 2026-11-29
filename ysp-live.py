#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ysp-live 替换版 v20261124-anoko10 —— 只走 1080p/2K，源头是 GitHub 项目 ASQ112/ysp-live，分组 8 个、只留 3 轮全过的稳台、/all.txt 分组顺序修好、国内直连线优先
================================================================
v5 改动（加台不用再改源码）：
  * 每次拉源走哪里：启动和每 6 小时、以及访问 /refresh 时，
    读同目录下的 sources.txt，一行一个订阅地址，依次拉下来合并。
    现在是 ANOKO（主源，央视/凤凰/港台）+ Guovin（只取卫视）
    + hk-iptv-auto（香港专源，每天更新）。
  * 加台：改 sources.txt 加一个地址，或改 custom-channels.txt
    加一行“台名,地址”，然后访问一次 /refresh 就生效，不用改
    ysp-live.py，也不用重启。custom-channels.txt 优先于次要源。
  * 只走 1080p：默认自动升码是关的（v4），低码就是 1080p，
    想开高码再加 --enable-high。
================================================================
v4 改动（因为自动升码在实测里更卡）：
  * 默认关闭自动升码：只走低码，不切高码。
  * 想开再开：python3 ysp-live.py 8767 --enable-high
  * 拉黑慢线：CCTV-2 的高码线 222.223.41.27 实测只有 1.1 Mbps，
    一个 6.4MB 分片要下 47 秒，直接拉黑，不再当高码。
  * 低码本身也只有约 5 Mbps：ANOKO 的 1080p 分片约 5.4MB/5秒，
    码率约 8.5 Mbps，CDN 下行只有 5 Mbps 左右，所以偶尔还是会转圈，
    这是公开源的上限，不是网关的问题。想更顺就用 720p/md 线，
    见 README-替换说明.md。
================================================================
原版 Gary's Club 央视频脚本已永久停更，11-24 版发了几天就失效，
央视频 ytpaddr / VDN / JCE 加密接口不再有人修。

这版不再走那套接口，改拉公开直播源（ANOKO / Guovin），
但把原版最核心的机制复刻回来了：

  先出低码 → 停留 10 秒 → 后台预取高码 → 无缝自动切换
  低码丢了（空清单 / 拉不到）→ 立刻切高码，不等 10 秒

原理和原版一样，不是播放器自适应码率，是网关双源 + 时间线：
  * 低码 = 每台的第一条线路（一般是 1080p / 720p，H.264，老盒子能解）
  * 高码 = 每台的第二条线路（有 hd 字样的优先当高码）
    公开源没有央视频那种 10M HEVC 专线，所以这里的“高码”
    是指同一台的另一条备用线路，通常更稳 / 码率更高，
    不是原版那个 10M。48 个台有第二条线路，可以切换；
    剩下 39 个台只有一条线路，就没有高码可切，会在日志里说明。
  * 换台防抖 10 秒：刚切台先出低码秒开，4K 台不防抖（这里没有真 4K 台）。
  * 时间线 LiveTimeline：两条源的 MEDIA-SEQUENCE 本来不连续，
    网关会续上序号，切源时插 #EXT-X-DISCONTINUITY，
    播放器看到的就是同一条连续的流，不用重新选台。

用法和原来一样（Python 3.10+，不用 Node.js）：
    python3 ysp-live.py            # 默认 8767 端口
    python3 ysp-live.py 8767
    python3 ysp-live.py 8767 --zap-debounce 10   # 改防抖秒数，0 关闭

播放器里填（和原来一样的地址）：
    http://127.0.0.1:8767/all.m3u
    http://127.0.0.1:8767/all.txt
    http://127.0.0.1:8767/cctv5.m3u8
    http://127.0.0.1:8767/health
    http://127.0.0.1:8767/refresh

注意：/all.m3u 这版指向的是本机 /<台>.m3u8（和原版一样），
不是直连上游地址，这样低切高才能生效。分片（.ts）仍由播放器
直连上游，不经过本机转码，网关只负责清单，不管视频数据。

原版文件已备份为 ysp-live-original-20261124.py（已失效，仅留作备份）。
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

__version__ = "20261124-anoko10"
# 四川本地台（Guovin 四川频道里的县级台，清单能拉到才留）：
_SICHUAN_NAMES = {"乐至综合", "井研综合", "名山综合", "荥经综合",
                   "金川新闻综合", "雅安新闻综合", "青川综合"}
# 防刷上游：播放器几秒就轮询一次清单，每次都去拉上游会把 jdshipin 这类
# 脆弱的源刷到断连（RemoteDisconnected）。8 秒内直接回上次那份清单。
PLAYLIST_CACHE_SEC = 8.0
# 后台刷失败一次就等 30 秒再试，别 10 秒一次死磕
BASE_DIR = Path(__file__).resolve().parent

M3U_SOURCES = [
    "https://iptv-zb-zy.pages.dev/output/ipv4/result.m3u",
    "https://raw.githubusercontent.com/ANOKO1122/iptv-zb-zy/master/output/ipv4/result.m3u",
    "https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/ipv4/result.m3u",
]
TXT_SOURCES = [
    "https://iptv-zb-zy.pages.dev/output/ipv4/result.txt",
    "https://raw.githubusercontent.com/ANOKO1122/iptv-zb-zy/master/output/ipv4/result.txt",
    "https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/ipv4/result.txt",
]
SOURCES_FILE = BASE_DIR / "sources.txt"
CUSTOM_FILE = BASE_DIR / "custom-channels.txt"
# GitHub 源头：每次刷新先去这里拉 sources.txt / custom-channels.txt，
# 我在 GitHub 上改了，你这边 /refresh 或等 6 小时就生效，不用换包、不用改代码
GITHUB_REPO = "ASQ112/ysp-live"
REMOTE_SOURCES_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/sources.txt"
REMOTE_CUSTOM_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/custom-channels.txt"
DEFAULT_SOURCES = [
    ("https://raw.githubusercontent.com/ASQ112/ysp-live/main/live-source.m3u", ""),
    ("https://iptv-zb-zy.pages.dev/output/ipv4/result.m3u", ""),
    ("https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/ipv4/result.m3u", "卫视"),
    ("https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/ipv4/result.m3u", "四川频道"),
    ("https://cdn.jsdelivr.net/gh/sammy0101/hk-iptv-auto@main/hk_live.m3u", ""),
]
CACHE_M3U = BASE_DIR / "live-source-cache.m3u"
CACHE_TXT = BASE_DIR / "live-source-cache.txt"
SNAPSHOT_M3U = BASE_DIR / "live-source.m3u"
SNAPSHOT_TXT = BASE_DIR / "live-source.txt"
REFRESH_INTERVAL = 6 * 3600
ZAP_DEBOUNCE = 10.0  # 换台防抖秒数，可用 --zap-debounce 改
AUTO_HIGH = False  # 默认关闭自动升码，用 --enable-high 开启
# 实测慢到没法用的高码线，直接拉黑（CCTV-2 那条 1.1 Mbps）
SLOW_HIGH_HOSTS = ("222.223.41.27", "222.223.")

server_start_time = time.time()
_lock = threading.Lock()
_log_ring: list[str] = []
_state = {"m3u": "", "txt": "", "source": "", "updated_at": "", "last_error": "", "fetch_count": 0}
# name -> {slug, urls, low, high, group, logo, tvg_id}
_channels: dict[str, dict] = {}
_slugs: dict[str, str] = {}  # slug -> name


def log(msg: str, min_interval: float = 0.0) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with _lock:
        _log_ring.append(line)
        del _log_ring[:-120]


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.strip().lower().replace("+", "p"))


KNOWN_SLUGS = {
    "cctv-1": "cctv1", "cctv-2": "cctv2", "cctv-3": "cctv3", "cctv-4": "cctv4",
    "cctv-5": "cctv5", "cctv-5+": "cctv5p", "cctv-6": "cctv6", "cctv-7": "cctv7",
    "cctv-8": "cctv8", "cctv-9": "cctv9", "cctv-10": "cctv10", "cctv-11": "cctv11",
    "cctv-12": "cctv12", "cctv-13": "cctv13", "cctv-14": "cctv14", "cctv-15": "cctv15",
    "cctv-16": "cctv16", "cctv-17": "cctv17", "cctv-4k": "cctv4k", "cctv-8k": "cctv8k",
    # 大陆卫视（Guovin 补的，ANOKO 里没有）
    "湖南卫视": "hnws", "浙江卫视": "zjws", "东方卫视": "dfws", "江苏卫视": "jsws",
    "北京卫视": "bjws", "广东卫视": "gdws", "山东卫视": "sdws", "湖北卫视": "hbws",
    "安徽卫视": "ahws", "河南卫视": "henanws", "四川卫视": "scws", "重庆卫视": "cqws",
    "天津卫视": "tjws", "辽宁卫视": "lnws", "河北卫视": "hebws", "江西卫视": "jxws",
    "福建卫视": "fjws", "广西卫视": "gxws", "贵州卫视": "gzws", "云南卫视": "ynws",
    "陕西卫视": "saxws", "山西卫视": "shanxiws", "吉林卫视": "jlws", "黑龙江卫视": "hljws",
    "海南卫视": "hainanws", "甘肃卫视": "gsws", "青海卫视": "qhws", "宁夏卫视": "nxws",
    "内蒙古卫视": "nmgws", "新疆卫视": "xjws", "西藏卫视": "xizangws", "深圳卫视": "szws",
    "东南卫视": "dnws", "广东体育": "gdty", "海峡卫视": "hxws",
}

# ---------- v8：分组、重名、死台、线路排序 ----------
# 重名合并：上游三个源对同一个台叫法不一样（翡翠台一个台就有 7 个名字），
# 这里统一成一个台名，线路全并到一起当备用线。
_ALIAS_RAW = {
    "TVB翡翠台": "翡翠台", "TVB翡翠台 1080P": "翡翠台", "翡翠台4K": "翡翠台",
    "翡翠台北美版": "翡翠台", "华丽翡翠台": "翡翠台", "翡翠台 backup": "翡翠台",
    "TVB明珠台": "明珠台",
    "凤凰中文高清": "凤凰中文", "凤凰卫视台": "凤凰中文",
    "凤凰资讯台": "凤凰资讯", "凤凰资讯高清": "凤凰资讯",
    "凤凰香港台": "凤凰香港", "凤凰香港高清": "凤凰香港",
    "RTHK31": "港台电视31", "RTHK32": "港台电视32",
    "无线新闻": "无线新闻台", "無綫新聞台": "无线新闻台",
    "TVB无线新闻": "无线新闻台", "TVB无线新闻（备用）": "无线新闻台",
    "有線新聞台": "有线新闻台",
    "VIUTV": "ViuTV", "VIUTV1": "ViuTV",
    # 注意：美亚电影、千禧经典、TVB星河是死台，已在 _DROP_RAW 里删，
    # 别再往这里加它们的别名（v9 自检发现的表脏问题）。
}
# 死台：两轮全量测试都播不了的，直接不进清单（TVB Plus 主清单是空的，J2 和它同线）
_DROP_RAW = {
    "CGTN", "TVB Plus", "J2", "千禧经典", "千禧经典台", "TVB生活台",
    "香港卫视", "星空卫视", "耀才财经", "美亚电影", "美亚电影台",
    "咪咕视频4K", "咪咕视频4K-2", "福建海峡卫视", "凤凰电影",
    "TVB无线星河", "TVB星河",
    # 四川频道里清单拉不到的两个（剑阁、广元公共，2026-11-29 实测断连）
    "剑阁综合", "广元公共",
    # v10 稳定性测试（2026-11-29 21:12-21:16，三轮，每轮 91 个台全试）：
    # 0/3 全挂：ViuTV（空清单）、澳门卫视（断连）；
    # 1-2/3 时好时坏：凤凰中文、TVB娱乐新闻台、亚洲武侠、广东珠江、澳视卫星。
    # 用户只留稳台，这 7 个全去掉。
    "ViuTV", "澳门卫视", "凤凰中文", "TVB娱乐新闻台",
    "亚洲武侠", "广东珠江", "澳视卫星",
}
# 线路排序：用户家里是按 ISP + 域名分流的，国内直连线放前面（不走梯子），
# 海外 IP 线和 jdshipin/cdn6 这类走梯子的线放后面当备用，1080 线优先。
_DOMESTIC_HOSTS = ("221.7.", "218.13.", "120.76.", "49.70.", "183.129.", "112.27.",
                    "58.54.", "124.228.", "101.66.", "112.123.", "110.72.")
_FOREIGN_HOSTS = ("63.141.", "107.150.", "74.91.", "173.208.", "198.204.", "192.151.",
                   "204.12.", "104.152.", "38.75.", "38.64.", "153.0.", "61.221.",
                   "61.10.", "222.223.")


def _fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def _parse_m3u_meta(text: str):
    """返回 (channels, meta)。channels: name -> [urls]；meta: name -> {group, logo, tvg_id}"""
    channels: dict[str, list[str]] = {}
    meta: dict[str, dict] = {}
    name = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            name = line.rsplit(",", 1)[-1].strip()
            attrs = dict(re.findall(r'([a-z-]+)="([^"]*)"', line))
            meta.setdefault(name, {"group": attrs.get("group-title", "央视频道"),
                                   "logo": attrs.get("tvg-logo", ""),
                                   "tvg_id": attrs.get("tvg-id", name)})
        elif line.startswith("http") and name:
            # 过滤快手录播链接（kwimgs / txmov2）：序号从 0 开始的点播切片，不是直播
            # 过滤已过期的 163189 线（返回 expired.html）和 .ts/.flv 直链（不是 m3u8 清单）
            if ("kwimgs.com" in line or "txmov2" in line or "163189.xyz" in line or "264788.xyz" in line
                    or urllib.parse.urlsplit(line).path.lower().endswith((".ts", ".flv"))):
                continue
            urls = channels.setdefault(name, [])
            if line not in urls:
                urls.append(line)
            # 注意：这里不清空 name，一个 #EXTINF 下面可以跟多条线路
            # （合并后的 live-source.m3u 就是这种写法）
    return channels, meta


def _pick_high(urls: list[str]) -> str | None:
    cands = [u for u in urls[1:] if not any(h in u for h in SLOW_HIGH_HOSTS)]
    if not cands:
        return None
    for u in cands:
        if "hd" in u.lower() or "1080" in u:
            return u
    return cands[0]


def _rebuild_channels(m3u_text: str) -> None:
    channels, meta = _parse_m3u_meta(m3u_text)
    new: dict[str, dict] = {}
    slugs: dict[str, str] = {}
    for idx, (name, urls) in enumerate(channels.items(), 1):
        if re.match(r"^\d{4}-\d{2}-\d{2}", name) or "更新时间" in meta.get(name, {}).get("group", ""):
            continue  # 源文件第一行的“更新时间”不是频道
        name = _canonical_name(name)
        if _norm_name(name) in _DROP_NORM:
            continue
        if name in new:  # 合并后重名，线路并到一起
            for u in urls:
                if u not in new[name]["urls"]:
                    new[name]["urls"].append(u)
            new[name]["urls"] = _sort_urls(new[name]["urls"])
            new[name]["low"] = new[name]["urls"][0]
            new[name]["high"] = _pick_high(new[name]["urls"])
            continue
        urls = _sort_urls(urls)
        slug = KNOWN_SLUGS.get(name) or _slugify(name) or f"ch{idx:03d}"
        if slug in slugs:  # 重名就加序号
            slug = f"{slug}{idx}"
        slugs[slug] = name
        new[name] = {
            "slug": slug, "urls": urls, "low": urls[0], "high": _pick_high(urls),
            "group": _clean_group(name),
            "logo": meta.get(name, {}).get("logo", ""),
            "tvg_id": meta.get(name, {}).get("tvg_id", name),
            # --- 双源运行时状态 ---
            "zap_time": 0.0, "last_access": 0.0,
            "low_segs": [], "high_segs": [], "high_ready": False,
            "timeline_source": None, "timeline_next": 0, "timeline_last_first": 0,
            "timeline_offset": 0, "timeline_disc": 0, "published": "",
            "last_ok": 0.0, "last_error": "", "bg_started": False,
        }
    with _lock:
        _channels.clear(); _channels.update(new)
        _slugs.clear(); _slugs.update(slugs)


GROUP_ORDER = ["央视频道", "卫视频道", "四川频道", "香港频道", "台湾频道", "澳门频道", "凤凰频道", "其他频道"]


def _m3u_to_txt(text: str) -> str:
    channels, meta = _parse_m3u_meta(text)
    # 按分组出 txt：每组一个 #genre# 头，不再全塞进“央视频道”
    grouped: dict[str, list[str]] = {g: [] for g in GROUP_ORDER}
    for name, urls in channels.items():
        g = _clean_group(_canonical_name(name))
        grouped.setdefault(g, []).append(f"{_canonical_name(name)},{'#'.join(urls[:3])}")
    out: list[str] = []
    for g in GROUP_ORDER:
        if grouped.get(g):
            out.append(f"{g},#genre#")
            out.extend(grouped[g])
    return "\n".join(out) + "\n"


_TRAD2SIMP = str.maketrans({"電": "电", "視": "视", "無": "无", "綫": "线", "線": "线",
                             "資": "资", "訊": "讯", "臺": "台", "廣": "广", "開": "开",
                             "歡": "欢", "樂": "乐", "體": "体", "育": "育", "財": "财",
                             "經": "经", "濟": "济", "衛": "卫", "鳳": "凤", "華": "华",
                             "麗": "丽", "萬": "万", "國": "国", "際": "际"})


def _norm_name(name: str) -> str:
    """台名归一化：繁体转简体、去空格，港台電視31 和 港台电视31 才认成同一个台。"""
    return name.translate(_TRAD2SIMP).replace(" ", "").replace("　", "")


_ALIAS_NORM = {_norm_name(k): v for k, v in _ALIAS_RAW.items()}
_DROP_NORM = {_norm_name(n) for n in _DROP_RAW}


def _canonical_name(name: str) -> str:
    return _ALIAS_NORM.get(_norm_name(name), name)


def _clean_group(name: str) -> str:
    """只留 8 个分组，不再用上游那 12 个带 emoji 的乱分组。"""
    if name in _SICHUAN_NAMES:
        return "四川频道"
    if name.startswith("CCTV") or name == "CGTN":
        return "央视频道"
    if "凤凰" in name:
        return "凤凰频道"
    if "澳门" in name or name.startswith("澳视"):
        return "澳门频道"
    if "卫视" in name:
        return "卫视频道"
    if any(k in name for k in ("TVB", "翡翠", "明珠", "Viu", "HOY", "RTHK", "港台",
                                "无线", "無綫", "千禧", "星河", "耀才", "香港", "有线新闻")):
        return "香港频道"
    if any(k in name for k in ("TVBS", "台视", "三立", "大立", "八大", "纬来", "人间", "亚洲武侠")):
        return "台湾频道"
    return "其他频道"


def _line_score(url: str) -> int:
    """线路排序分：国内直连线 +10（不走梯子），海外 IP 线 -10（要走梯子），
    jdshipin/cdn6 这类走梯子又爱断的 -5，含 hd/1080 的 +5。"""
    host = urllib.parse.urlsplit(url).hostname or ""
    s = 0
    if any(host.startswith(p) for p in _DOMESTIC_HOSTS):
        s += 10
    if "cztv.com" in host or "mgtv.com" in host or host.endswith(".cn"):
        s += 10
    if "hd" in url.lower() or "1080" in url:
        s += 5
    if any(host.startswith(p) for p in _FOREIGN_HOSTS):
        s -= 10
    if "jdshipin.com" in host or "cc.cd" in host or "indevs.in" in host:
        s -= 5
    return s


def _sort_urls(urls: list[str]) -> list[str]:
    return sorted(urls, key=_line_score, reverse=True)


def _parse_source_lines(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        url, _, filt = line.partition("|")
        out.append((url.strip(), filt.strip()))
    return out


def _load_source_list() -> list[tuple[str, str]]:
    """读源列表，优先级：GitHub 上的 sources.txt > 本地 sources.txt > 内置默认。
    一行一个源：地址 [| 只取含这些字的台]。"""
    try:
        text = _fetch(REMOTE_SOURCES_URL, timeout=10)
        out = _parse_source_lines(text)
        if out:
            log(f"源列表从 GitHub 拉到: {REMOTE_SOURCES_URL}")
            return out
    except Exception as e:
        log(f"GitHub 源列表拉不到，用本地: {e}")
    if SOURCES_FILE.exists():
        out = _parse_source_lines(SOURCES_FILE.read_text(encoding="utf-8"))
        if out:
            return out
    return list(DEFAULT_SOURCES)


def _load_custom_lines() -> list[tuple[str, str]]:
    """自加频道：GitHub 上的 custom-channels.txt + 本地 custom-channels.txt 都并进来。"""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for text in (_remote_custom_text(), _local_custom_text()):
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "," not in line:
                continue
            name, url = line.split(",", 1)
            item = (name.strip(), url.strip())
            if item[0] and item[1].startswith("http") and item not in seen:
                seen.add(item)
                out.append(item)
    return out


def _remote_custom_text() -> str:
    try:
        return _fetch(REMOTE_CUSTOM_URL, timeout=10)
    except Exception:
        return ""


def _local_custom_text() -> str:
    try:
        return CUSTOM_FILE.read_text(encoding="utf-8") if CUSTOM_FILE.exists() else ""
    except Exception:
        return ""


def _merge_m3u_text(merged: dict, text: str, filt: str = "") -> int:
    """把一份 m3u 并进 merged：新台名加进来，已有台追加线路（去重）。
    merged key 是归一化台名，值是 {name, urls, group, logo, tvg_id}。返回新增线路数。"""
    channels, meta = _parse_m3u_meta(text)
    added = 0
    for name, urls in channels.items():
        if re.match(r"^\d{4}-\d{2}-\d{2}", name) or "更新时间" in meta.get(name, {}).get("group", ""):
            continue
        # 过滤字匹配台名或原分组（“四川频道”这种按分组取的才筛得出来）
        if filt and filt not in name and filt not in meta.get(name, {}).get("group", ""):
            continue
        name = _canonical_name(name)
        if _norm_name(name) in _DROP_NORM:
            continue  # 死台不进清单
        key = _norm_name(name)
        ent = merged.get(key)
        if ent is None:
            merged[key] = {"name": name, "urls": list(urls),
                           "group": _clean_group(name),
                           "logo": meta.get(name, {}).get("logo", ""),
                           "tvg_id": meta.get(name, {}).get("tvg_id", name)}
            added += len(urls)
        else:
            for u in urls:
                if u not in ent["urls"]:
                    ent["urls"].append(u)
                    added += 1
    return added


def _build_merged_m3u(merged: dict) -> str:
    lines = ["#EXTM3U"]
    for ent in merged.values():
        lines.append(f'#EXTINF:-1 tvg-id="{ent["tvg_id"]}" tvg-name="{ent["name"]}" tvg-logo="{ent["logo"]}" group-title="{ent["group"]}",{ent["name"]}')
        lines.extend(ent["urls"])
    return "\n".join(lines) + "\n"


def refresh_source() -> bool:
    # 每次都重读 sources.txt / custom-channels.txt：改配置文件 + /refresh 就生效，不用改代码、不用重启
    sources = _load_source_list()
    merged: dict = {}
    used, last_err = "", ""
    for url, filt in sources:
        try:
            text = _fetch(url)
            if "http" not in text:
                last_err = f"{url} 内容不对"
                continue
            n = _merge_m3u_text(merged, text, filt)
            if not used:
                used = url
            log(f"源 {url} 拉到 {n} 条线路（过滤: {filt or '无'}）")
        except Exception as e:
            last_err = f"{url}: {e}"
            log(f"源拉取失败: {last_err}")
    # 自加频道：GitHub 上的 custom-channels.txt + 本地文件都并进来
    try:
        custom_items = _load_custom_lines()
        if custom_items:
            custom_m3u = ["#EXTM3U"]
            for name, url in custom_items:
                custom_m3u.append(f'#EXTINF:-1 tvg-name="{name}" group-title="自加频道",{name}')
                custom_m3u.append(url)
            n = _merge_m3u_text(merged, "\n".join(custom_m3u) + "\n")
            log(f"自加频道并入 {n} 条线路（GitHub + 本地）")
    except Exception as e:
        log(f"自加频道读取失败: {e}")
    if not merged or "CCTV-5" not in merged and "CCTV-1" not in merged:
        # 主源丢了就保留旧缓存，别把台清空
        if not merged:
            log(f"拉直播源失败，保留旧缓存: {last_err}")
            with _lock:
                _state["last_error"] = last_err
            return False
    for ent in merged.values():
        ent["urls"] = _sort_urls(ent["urls"])
    m3u_text = _build_merged_m3u(merged)
    txt_text = _m3u_to_txt(m3u_text)
    _rebuild_channels(m3u_text)
    with _lock:
        _state.update({"m3u": m3u_text, "txt": txt_text,
                       "source": f"{len(sources)} 个源（见 sources.txt），主源 {used}",
                       "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "last_error": "", "fetch_count": _state["fetch_count"] + 1})
    try:
        CACHE_M3U.write_text(m3u_text, encoding="utf-8")
        CACHE_TXT.write_text(txt_text, encoding="utf-8")
    except Exception:
        pass
    n_high = sum(1 for c in _channels.values() if c["high"])
    n_ws = sum(1 for c in _channels if "卫视" in c)
    n_hk = sum(1 for c in _channels.values() if c["group"] in ("香港频道", "台湾频道", "澳门频道"))
    log(f"直播源已更新：{len(_channels)} 个频道名，其中 {n_high} 个有高码线路，大陆卫视 {n_ws} 个，香港/台湾/澳门相关 {n_hk} 个，CCTV-5: {'有' if 'CCTV-5' in _channels else '无'}")
    return True


def _load_snapshot() -> None:
    for m3u_path, txt_path in ((CACHE_M3U, CACHE_TXT), (SNAPSHOT_M3U, SNAPSHOT_TXT)):
        if m3u_path.exists():
            try:
                text = m3u_path.read_text(encoding="utf-8")
                if "CCTV-1" in text:
                    _rebuild_channels(text)
                    with _lock:
                        _state.update({"m3u": text, "txt": txt_path.read_text(encoding="utf-8") if txt_path.exists() else _m3u_to_txt(text),
                                       "source": f"本地快照 {m3u_path.name}"})
                    log(f"已载入本地快照: {m3u_path.name}，{len(_channels)} 个频道名")
                    return
            except Exception:
                pass


# ---------- 取流：低码 / 高码 ----------
def _fetch_upstream_playlist(url: str, timeout: int = 15):
    """拉一条上游 m3u8，返回 (segments, targetduration)。
    segments: [(dur, 绝对地址), ...]。空清单抛 RuntimeError('empty m3u8')，和原版日志一致。"""
    text = _fetch(url, timeout=timeout)
    # 主清单（多码率）就挑 BANDWIDTH 最大的那路，和原版 highest_muxed_variant 一样，
    # 但跳过 HEVC（hev1/hvc1）：老盒子硬解不了 HEVC，会有声无画面，只挑 H.264（avc1）
    for _ in range(4):
        lines = [s.strip() for s in text.splitlines() if s.strip()]
        variants = []
        for tag, uri in zip(lines, lines[1:]):
            if tag.startswith("#EXT-X-STREAM-INF:") and not uri.startswith("#"):
                if "hev1" in tag or "hvc1" in tag:
                    continue
                bw = re.search(r"BANDWIDTH=(\d+)", tag)
                res = re.search(r"RESOLUTION=(\d+)x(\d+)", tag)
                w = int(res.group(1)) if res else 0
                variants.append((int(bw.group(1)) if bw else 0, w, uri))
        if not variants:
            # 只有 HEVC 可选（或主清单本身就是 HEVC）就报出来，让上层换下一条线
            if any("#EXT-X-STREAM-INF:" in s and ("hev1" in s or "hvc1" in s) for s in lines):
                raise RuntimeError("HEVC only, no H.264 variant (老盒子解不了)")
            break
        # 强制 1080/2K：先挑 1920 或 2560 宽的，没有再挑 BANDWIDTH 最大的
        preferred = [v for v in variants if v[1] in (1920, 2560)]
        best = max(preferred or variants, key=lambda x: x[0])[2]
        url = urllib.parse.urljoin(url, best)
        text = _fetch(url, timeout=timeout)
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    if "#EXTM3U" not in text:
        raise RuntimeError("empty m3u8")
    target = 6
    m = re.search(r"#EXT-X-TARGETDURATION:(\d+)", text)
    if m:
        target = int(m.group(1))
    first = 0
    m = re.search(r"#EXT-X-MEDIA-SEQUENCE:(\d+)", text)
    if m:
        first = int(m.group(1))
    segs, dur = [], 6.0
    for line in lines:
        if line.startswith("#EXTINF:"):
            try:
                dur = float(line.split(":", 1)[1].split(",")[0])
            except Exception:
                dur = 6.0
        elif not line.startswith("#"):
            # 分片是 .jpg/.png 的不是视频（HEVC fMP4 伪装成图片后缀的线），跳过
            if urllib.parse.urlsplit(line).path.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp")):
                continue
            segs.append((dur, urllib.parse.urljoin(url, line)))
    if not segs:
        raise RuntimeError("empty m3u8")
    return segs, target, first


def _try_any(ch: dict):
    """按顺序试这台的所有线路，第一条能出 H.264 清单的就用它。
    之前只试低码+高码两条，第 3、4 条能播的台（明珠台、内蒙古、宁夏）也被判成死台。"""
    last_err = ""
    for i, url in enumerate(ch["urls"]):
        try:
            # 第一条线给 15 秒，后面的备用线只给 10 秒：死台别拖太久
            segs, target, first = _fetch_upstream_playlist(url, timeout=15 if i == 0 else 10)
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            continue
        ch["last_ok"] = time.time()
        ch["last_error"] = ""
        src = "low" if i == 0 else f"line{i + 1}"
        if i > 0:
            log(f"[{ch['slug']}] 低码/高码都失败，走第 {i + 1} 条备用线: {url[:70]}")
        return _publish(ch, src, segs, target, first)
    ch["last_error"] = last_err or "all lines failed"
    log(f"[{ch['slug']}] 所有线路都失败: {ch['last_error']}")
    return None


def _publish(ch: dict, source: str, segs, target: int, first: int) -> str:
    """时间线：把两条源的序号续成一条连续的流，切源时插 DISCONTINUITY。
    和原版 LiveTimeline.publish 一个思路的简化版。"""
    switched = ch["timeline_source"] is not None and source != ch["timeline_source"]
    if switched or first < ch["timeline_last_first"]:
        ch["timeline_offset"] = ch["timeline_next"] - first
        ch["timeline_disc"] += 1
    local_first = first + ch["timeline_offset"]
    # 只发最近 12 片，留 1 片 holdback，和原版 build_playlist 差不多
    use = segs[-13:-1] if len(segs) >= 4 else segs
    out = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{target}",
           f"#EXT-X-MEDIA-SEQUENCE:{local_first}"]
    if ch["timeline_disc"]:
        out.append(f"#EXT-X-DISCONTINUITY-SEQUENCE:{ch['timeline_disc']}")
    if switched:
        out.append("#EXT-X-DISCONTINUITY")
    for dur, url in use:
        out.append(f"#EXTINF:{dur:.3f},")
        out.append(url)
    ch["timeline_next"] = local_first + len(use)
    ch["timeline_last_first"] = first
    ch["timeline_source"] = source
    ch["published"] = "\n".join(out) + "\n"
    return ch["published"]


def _try_low(ch: dict):
    try:
        segs, target, first = _fetch_upstream_playlist(ch["low"])
    except Exception as e:
        ch["last_error"] = f"{type(e).__name__}: {e}"
        log(f"[{ch['slug']}] 1080p 刷新异常: {ch['last_error']}")
        return None
    ch["low_segs"] = segs
    ch["last_ok"] = time.time()
    ch["last_error"] = ""
    return _publish(ch, "low", segs, target, first)


def _try_high(ch: dict, publish: bool = True):
    if not ch["high"]:
        return None
    try:
        segs, target, first = _fetch_upstream_playlist(ch["high"])
    except Exception as e:
        ch["last_error"] = f"{type(e).__name__}: {e}"
        return None
    ch["high_segs"] = segs
    ch["high_ready"] = True
    ch["last_ok"] = time.time()
    ch["last_error"] = ""
    if not publish:
        # 后台预取只验证线路通、记下分片，不动时间线：
        # 时间线必须等播放器下一次轮询才切，否则 DISCONTINUITY 标记
        # 会发在玩家没收到的那份清单里，玩家就看不到切源点。
        ch["high_target"] = target
        ch["high_first"] = first
        return "prefetched"
    return _publish(ch, "high", segs, target, first)


def _background(ch: dict) -> None:
    """后台线程：每 10 秒刷一次当前源；开着自动升码时，换台 10 秒后预取高码。"""
    name, slug = ch["slug"], ch["slug"]
    if not AUTO_HIGH:
        # 高码已关：只刷低码，不预取高码；刷失败就等 30 秒再试，别死磕
        while time.time() - ch["last_access"] < 120:
            time.sleep(10)
            if time.time() - ch["last_access"] >= 120:
                break
            if time.time() - ch["last_ok"] < PLAYLIST_CACHE_SEC:
                continue
            ok = _try_low(ch)
            if not ok:
                time.sleep(20)
        return
    # 等防抖结束再预取高码
    time.sleep(max(0.0, ZAP_DEBOUNCE))
    if time.time() - ch["last_access"] > 120:
        return
    if ch["high"] and not ch["high_ready"]:
        log(f"[{slug}] 正在向备用线路请求直播源…")
        pl = _try_high(ch, publish=False)
        if pl:
            log(f"[{slug}] 直播源获取成功 (清晰度: 高码率)")
            log(f"[{slug}] 高码率后台预取完成, 继续停留将自动升级")
        else:
            log(f"[{slug}] 高码率预取失败，继续用低码")
    while time.time() - ch["last_access"] < 120:
        time.sleep(10)
        if time.time() - ch["last_access"] >= 120:
            break
        # 正在播高码就刷高码，否则刷低码
        if ch["timeline_source"] == "high" and ch["high"]:
            _try_high(ch)
        else:
            _try_low(ch)


def _refresh_loop() -> None:
    while True:
        time.sleep(REFRESH_INTERVAL)
        refresh_source()


def _serve_channel(ch: dict):
    """一次 /<台>.m3u8 请求的完整决策，和原版 Handler 那个分支对应。"""
    slug, name = ch["slug"], ch["slug"]
    now = time.time()
    ch["last_access"] = now
    if not ch["bg_started"]:
        ch["bg_started"] = True
        ch["zap_time"] = now
        threading.Thread(target=_background, args=(ch,), daemon=True).start()
    # 8 秒内拉过就直接回上次那份清单：播放器轮询很勤，每次都拉上游
    # 会把 jdshipin 这类脆弱的源刷到断连（RemoteDisconnected）
    if ch.get("published") and now - ch["last_ok"] < PLAYLIST_CACHE_SEC:
        return ch["published"], ch["timeline_source"] or "low"
    elapsed = now - ch["zap_time"]
    # 0) 高码已关（默认）：只走低码，低码丢了就按顺序试所有备用线
    if not AUTO_HIGH:
        pl = _try_low(ch)
        if pl:
            return pl, "low"
        log(f"[{slug}] 低码丢了，正在按顺序试备用线路…")
        pl = _try_any(ch)
        if pl:
            return pl, ch["timeline_source"]
        raise RuntimeError(ch["last_error"] or "low and high both failed")
    # 1) 防抖期内：先出低码
    if ZAP_DEBOUNCE > 0 and elapsed < ZAP_DEBOUNCE and ch["timeline_source"] != "high":
        log(f"[{slug}] 换台防抖: 先出 1080p, 停留后自动升码率")
        pl = _try_low(ch)
        if pl:
            return pl, "low"
        # 低码丢了：不等 10 秒，立刻切高码
        log(f"[{slug}] 正在向备用线路请求直播源…")
        pl = _try_high(ch)
        if pl:
            log(f"[{slug}] 直播源获取成功 (清晰度: 高码率)")
            return pl, "high"
        raise RuntimeError(ch["last_error"] or "low and high both failed")
    # 2) 防抖过了：高码就绪就切高码
    if ch["high"]:
        if ch["high_ready"]:
            prev = ch["timeline_source"]
            pl = _try_high(ch)
            if pl:
                if prev in ("low", None) and prev != "high":
                    log(f"[{slug}] 直播播放列表已自动切换到高码率")
                return pl, "high"
        else:
            pl = _try_high(ch)
            if pl:
                log(f"[{slug}] 直播源获取成功 (清晰度: 高码率)")
                log(f"[{slug}] 直播播放列表已自动切换到高码率")
                return pl, "high"
    # 3) 没有高码 / 高码失败：回低码
    pl = _try_low(ch)
    if pl:
        if not ch["high"]:
            log(f"[{slug}] 只有一条线路，无高码率可切")
        return pl, "low"
    raise RuntimeError(ch["last_error"] or "no playlist")


class Handler(BaseHTTPRequestHandler):
    server_version = f"ysp-live/{__version__}"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="text/plain; charset=utf-8", head_only=False):
        data = body.encode("utf-8") if isinstance(body, str) else body
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-cache, no-store, max-age=0")
            self.end_headers()
            if not head_only:
                self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self):
        self.do_GET(head_only=True)

    def do_GET(self, head_only=False):
        parts = urllib.parse.urlsplit(self.path)
        path = parts.path
        if path in ("/", "/index.html"):
            host = self.headers.get("Host", "localhost:8767")
            with _lock:
                n = len(_channels)
                n_high = sum(1 for c in _channels.values() if c["high"])
                src, upd = _state["source"], _state["updated_at"]
            text = (
                "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>ysp-live IPTV 直播网关（替换版）</title>"
                "<style>body{font-family:-apple-system,Helvetica,Arial,sans-serif;max-width:720px;margin:0 auto;padding:24px;line-height:1.7}</style></head><body>"
                f"<h2>ysp-live IPTV 直播网关运行中（替换版 {__version__}）</h2>"
                f"<p>直播源：{src or '加载中'}<br>源更新时间：{upd or '-'}<br>频道：{n} 个，其中 {n_high} 个有高码线路<br>自动升码：{'开' if AUTO_HIGH else '关，只走低码'}，换台防抖：{ZAP_DEBOUNCE} 秒</p>"
                "<ul>"
                f"<li>全频道订阅: <a href='http://{host}/all.m3u'>http://{host}/all.m3u</a></li>"
                f"<li>分组文本订阅: <a href='http://{host}/all.txt'>http://{host}/all.txt</a></li>"
                f"<li>系统健康度: <a href='http://{host}/health'>http://{host}/health</a></li>"
                f"<li>实时诊断日志: <a href='http://{host}/diag'>http://{host}/diag</a></li>"
                f"<li>手动刷新源: <a href='http://{host}/refresh'>http://{host}/refresh</a></li>"
                "</ul><p>原央视频接口已停更，本版改拉 ANOKO / Guovin 公开源，低码先出、高码自动切换。</p>"
                "</body></html>"
            )
            self._send(200, text, "text/html; charset=utf-8", head_only)
            return
        if path == "/favicon.ico":
            self._send(200, "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>📺</text></svg>", "image/svg+xml", head_only)
            return
        if path == "/health":
            with _lock:
                n = len(_channels)
                n_high = sum(1 for c in _channels.values() if c["high"])
            self._send(200, json.dumps({
                "ok": True, "version": __version__, "source": _state["source"],
                "source_updated_at": _state["updated_at"], "channels": n,
                "channels_with_high": n_high, "cctv5": "CCTV-5" in _channels,
                "cctv5_high": bool(_channels.get("CCTV-5", {}).get("high")),
                "zap_debounce_sec": ZAP_DEBOUNCE,
                "auto_high": AUTO_HIGH,
                "uptime_sec": int(time.time() - server_start_time),
                "last_error": _state["last_error"],
                "routes": ["/", "/all.m3u", "/all.txt", "/health", "/diag", "/refresh", "/<channel>.m3u8"],
            }, ensure_ascii=False, indent=2), "application/json; charset=utf-8", head_only)
            return
        if path == "/all.m3u":
            host = self.headers.get("Host", "localhost:8767")
            proto = self.headers.get("X-Forwarded-Proto", "http").split(",")[0].strip().lower() or "http"
            lines = ['#EXTM3U x-tvg-url="https://epg.zsdc.eu.org/t.xml.gz"',
                     "#EXT-X-APTV-PREVIEW: FALSE", "#EXT-X-APTV-LATENCY: FALSE"]
            for name, c in _channels.items():
                lines.append(f'#EXTINF:-1 tvg-id="{c["tvg_id"]}" tvg-name="{name}" tvg-logo="{c["logo"]}" group-title="{c["group"]}",{name}')
                lines.append(f"{proto}://{host}/{c['slug']}.m3u8")
            self._send(200, "\n".join(lines) + "\n", "application/vnd.apple.mpegurl", head_only)
            return
        if path == "/all.txt":
            host = self.headers.get("Host", "localhost:8767")
            proto = self.headers.get("X-Forwarded-Proto", "http").split(",")[0].strip().lower() or "http"
            groups: dict[str, list] = {}
            for name, c in _channels.items():
                groups.setdefault(c["group"], []).append((name, c["slug"]))
            # v10 修：之前按频道出现顺序出分组，卫视/四川跑到最后；
            # 现在固定按 GROUP_ORDER 出，不在表里的组（比如自加频道）放最后
            lines = []
            for gname in GROUP_ORDER + [g for g in groups if g not in GROUP_ORDER]:
                chs = groups.get(gname)
                if not chs:
                    continue
                lines.append(f"{gname},#genre#")
                for name, slug in chs:
                    lines.append(f"{name},{proto}://{host}/{slug}.m3u8")
            self._send(200, "\n".join(lines) + "\n", "text/plain; charset=utf-8", head_only)
            return
        if path == "/refresh":
            ok = refresh_source()
            self._send(200, f"刷新{'成功' if ok else '失败，保留旧缓存'}，频道 {len(_channels)} 个，源：{_state['source']}\n", head_only=head_only)
            return
        if path == "/diag":
            with _lock:
                n = len(_channels)
                n_high = sum(1 for c in _channels.values() if c["high"])
            lines = [
                f"ysp-live {__version__} 诊断报告（运行 {int(time.time() - server_start_time)}s）",
                f"直播源：{_state['source']}",
                f"源更新时间：{_state['updated_at']}",
                f"频道数：{n}，有高码线路：{n_high}，CCTV-5：{'有' if 'CCTV-5' in _channels else '无'}",
                f"自动升码：{'开' if AUTO_HIGH else '关，只走低码'}, 换台防抖：{ZAP_DEBOUNCE}s",
                f"上次错误：{_state['last_error'] or '无'}",
                "--- 最近日志 ---",
                *_log_ring[-30:],
            ]
            self._send(200, "\n".join(lines) + "\n", head_only=head_only)
            return
        m = re.match(r"^/([\w\-]+)\.m3u8$", path)
        if m:
            slug = m.group(1).lower()
            name = _slugs.get(slug)
            if not name:
                # 也允许 /CCTV-5.m3u8 这种直接用台名访问
                cand = urllib.parse.unquote(slug).upper()
                if cand in _channels:
                    name = cand
            if not name:
                self._send(404, f"没有这个台：{slug}，先看 /all.m3u\n", head_only=head_only)
                return
            ch = _channels[name]
            try:
                pl, _src = _serve_channel(ch)
                self._send(200, pl, "application/vnd.apple.mpegurl", head_only)
            except Exception as e:
                self._send(503, f"频道 {name} 暂无数据 ({e})，请稍后重试\n", head_only=head_only)
            return
        self._send(404, "404，先看 /all.m3u\n", head_only=head_only)


def main() -> None:
    global ZAP_DEBOUNCE, AUTO_HIGH
    ap = argparse.ArgumentParser(description="ysp-live 替换版：默认只走低码")
    ap.add_argument("port", nargs="?", type=int, default=8767)
    ap.add_argument("--zap-debounce", type=float, default=10.0, help="换台防抖秒数（只在 --enable-high 时生效）")
    ap.add_argument("--enable-high", action="store_true", help="开启自动升码：停留 10 秒后后台预取高码并自动切换（实测高码线普遍更卡，默认关闭）")
    args = ap.parse_args()
    ZAP_DEBOUNCE = args.zap_debounce
    AUTO_HIGH = bool(args.enable_high)
    _load_snapshot()
    refresh_source()
    threading.Thread(target=_refresh_loop, daemon=True).start()
    print(f"ysp-live {__version__} 启动成功：{len(_channels)} 个频道，其中 {sum(1 for c in _channels.values() if c['high'])} 个有高码线路，自动升码：{'开' if AUTO_HIGH else '关（只走低码）'}", flush=True)
    print(f"订阅：http://127.0.0.1:{args.port}/all.m3u（局域网把 127.0.0.1 换成本机 IP）", flush=True)
    print(f"健康检查：http://127.0.0.1:{args.port}/health", flush=True)
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
