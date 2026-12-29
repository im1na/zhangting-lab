#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日市場數據抓取與滾動重算腳本：
  - 讀取 data/seed_master.json 與 data/history_cache.json
  - 透過 TWSE / TPEx / TAIFEX 官方批次端點、HiStock 夜盤、yfinance 批次下載、
    Kalshi / Polymarket 公開 API 與財經新聞 RSS 抓取最新盤前資料
  - 全程獨立 try/except + timeout 容錯；休市日或端點異常時優雅保留前一交易日數值
  - 更新滾動 20 日收盤 / 5 日法人快取並重算大盤三線門檻、304 檔均線與 51 集團三榜
  - 輸出 data/raw_daily_snapshot.json（並同步回寫 data/history_cache.json）
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import shutil
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Windows 路徑含中文字元時，curl_cffi (yfinance) 無法讀取含非 ASCII 路徑的 certifi CA 檔；
# 自動複製一份至純 ASCII 暫存路徑並設定 CURL_CA_BUNDLE / SSL_CERT_FILE
try:
    import certifi

    _ca_src = certifi.where()
    if not _ca_src.isascii():
        _ca_dst = os.path.join(tempfile.gettempdir(), "zhangting_certifi_cacert.pem")
        if not os.path.exists(_ca_dst):
            shutil.copy2(_ca_src, _ca_dst)
        os.environ["CURL_CA_BUNDLE"] = _ca_dst
        os.environ["SSL_CERT_FILE"] = _ca_dst
except Exception:
    pass

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

try:
    import yfinance as yf
except ImportError:  # pragma: no cover
    yf = None

TZ_TW = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SEED_PATH = DATA_DIR / "seed_master.json"
CACHE_PATH = DATA_DIR / "history_cache.json"
SNAPSHOT_PATH = DATA_DIR / "raw_daily_snapshot.json"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}
HTTP_TIMEOUT = 20

# 財經新聞 RSS 來源（提供給 generate_analysis.py 進行當日新聞精選與專題判讀）
NEWS_RSS_FEEDS = [
    ("經濟日報證券", "https://money.udn.com/rssfeed/news/1001/5590?ch=money"),
    ("經濟日報科技", "https://money.udn.com/rssfeed/news/1001/5591/5612?ch=money"),
    ("中央社財經", "https://feeds.feedburner.com/rsscna/finance"),
    ("GoogleNews台股", "https://news.google.com/rss/search?q=%E5%8F%B0%E8%82%A1+OR+%E5%8F%B0%E7%A9%8D%E9%9B%BB+OR+AI%E4%BC%BA%E6%9C%8D%E5%99%A8+when:1d&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"),
    ("GoogleNews美股科技", "https://news.google.com/rss/search?q=NVIDIA+OR+TSMC+OR+Wall+Street+semiconductors+when:1d&hl=en-US&gl=US&ceid=US:en"),
]


# ---------------------------------------------------------------------------
# 基礎數值與 HTTP 工具
# ---------------------------------------------------------------------------

def parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return None if (math.isnan(val) or math.isinf(val)) else float(val)
    s = str(val).strip().replace(",", "").replace("+", "").replace("−", "-").replace("%", "")
    if not s or s in ("--", "---", "N/A", "除息", "除權", "X"):
        return None
    try:
        v = float(s)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except ValueError:
        return None


def http_get_text(url: str, timeout: int = HTTP_TIMEOUT) -> str:
    if requests is not None:
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def http_get_json(url: str, timeout: int = HTTP_TIMEOUT) -> Any:
    if requests is not None:
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    return json.loads(http_get_text(url, timeout=timeout))


def roc_to_iso(roc_str: str) -> Optional[str]:
    """將民國日期（如 115/12/23）轉為 ISO 日期（2026-12-23）。"""
    m = re.match(r"^\s*(\d{2,3})[/.-](\d{1,2})[/.-](\d{1,2})\s*$", str(roc_str or ""))
    if not m:
        return None
    y = int(m.group(1)) + 1911
    return f"{y:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def iso_to_md(iso_date: str) -> str:
    """2026-12-23 -> 12/23"""
    try:
        dt = datetime.strptime(iso_date, "%Y-%m-%d")
        return f"{dt.month}/{dt.day}"
    except Exception:
        return iso_date


# ---------------------------------------------------------------------------
# 台股升降單位與均線核心演算法（與原站 100% 一致）
# ---------------------------------------------------------------------------

def tw_tick_size(price: float) -> Decimal:
    if price < 10:
        return Decimal("0.01")
    if price < 50:
        return Decimal("0.05")
    if price < 100:
        return Decimal("0.1")
    if price < 500:
        return Decimal("0.5")
    if price < 1000:
        return Decimal("1")
    return Decimal("5")


def next_valid_tw_tick_above(target: float) -> float:
    """回傳嚴格大於 target 的最小合法台股報價升降單位（使用 Decimal 零浮點誤差）。"""
    if target <= 0:
        return 0.01
    t_dec = Decimal(str(target))
    tick = tw_tick_size(target)
    units = (t_dec / tick).to_integral_value(rounding=ROUND_FLOOR) + 1
    cand = units * tick
    tick2 = tw_tick_size(float(cand))
    if tick2 > tick:
        units2 = (t_dec / tick2).to_integral_value(rounding=ROUND_FLOOR) + 1
        cand = units2 * tick2
    return float(cand)


def floor_valid_tw_tick(price: float) -> float:
    """向下取最接近之合法台股報價（用於計算漲停價，使用 Decimal 零浮點誤差）。"""
    if price <= 0:
        return 0.01
    p_dec = Decimal(str(price))
    tick = tw_tick_size(price)
    units = (p_dec / tick).to_integral_value(rounding=ROUND_FLOOR)
    return float(units * tick)


def compute_taiex_thresholds(taiex_20d: List[float]) -> Dict[str, Any]:
    """完全沿用原站 daily1224.js 乘以 100 取整防浮點誤差公式。"""
    vals = taiex_20d[-20:]
    cur_ma = {}
    thresholds = {}
    for n in (5, 10, 20):
        if len(vals) >= n:
            cur_ma[f"ma{n}"] = round(sum(round(x * 100) for x in vals[-n:]) / (n * 100), 2)
            tail_sum_cents = sum(round(x * 100) for x in vals[-(n - 1):])
            thresholds[f"ma{n}_min_close"] = tail_sum_cents // ((n - 1) * 100) + 1
        else:
            cur_ma[f"ma{n}"] = None
            thresholds[f"ma{n}_min_close"] = None
    valid_th = [v for v in thresholds.values() if isinstance(v, int)]
    thresholds["all_three_min_close"] = max(valid_th) if valid_th else None
    return {
        "current_ma": cur_ma,
        "thresholds": thresholds,
        "dropped_ma20_value": vals[0] if len(vals) >= 20 else None,
        "range_low": min(vals) if vals else None,
        "range_high": max(vals) if vals else None,
    }


def compute_stock_ma_metrics(close: Optional[float], trend: List[float], market: str) -> Dict[str, Any]:
    """依近 20 日未還原收盤計算個股 5/10/20 日線與距三線百分比。"""
    if market == "興櫃" or close is None or len(trend) < 20:
        return {
            "ma5": None, "ma10": None, "ma20": None,
            "above": None, "staticTarget": None, "gap": None, "gapPct": None,
            "near5": False, "near10": False, "justAbove": False,
        }
    t20 = trend[-20:]
    ma5 = round(sum(t20[-5:]) / 5.0, 4)
    ma10 = round(sum(t20[-10:]) / 10.0, 4)
    ma20 = round(sum(t20) / 20.0, 4)
    max_ma = max(ma5, ma10, ma20)
    above = close > max_ma
    if above:
        gap = 0.0
        gap_pct = 0.0
        static_target = next_valid_tw_tick_above(max_ma)
    else:
        static_target = next_valid_tw_tick_above(max_ma)
        gap = round(static_target - close, 4)
        gap_pct = round((gap / close) * 100.0, 2) if close > 0 else None
    near5 = (not above) and (gap_pct is not None) and (gap_pct <= 5.0)
    near10 = (not above) and (gap_pct is not None) and (gap_pct <= 10.0)
    # 2. 計算「昨日是否在三線下、今日剛站上三線」(justAbove)
    just_above = False
    if above is True and len(trend) >= 20:
        # 若已有前 20 日資料，比較前一日收盤是否未站上當時 5/10/19(近似20) 日線
        prev_c = trend[-2]
        prev_ma5 = sum(trend[-6:-1]) / 5.0
        prev_ma10 = sum(trend[-11:-1]) / 10.0
        prev_ma20 = sum(trend[-20:-1]) / 19.0
        if prev_c <= max(prev_ma5, prev_ma10, prev_ma20):
            just_above = True

    # 3. 計算下一交易日站穩三線之最小合法報價（動態扣抵最舊一日）
    next_ma_target = None
    if market != "興櫃" and len(trend) >= 20:
        cands = [sum(t20[-(n - 1):]) / (n - 1) for n in (5, 10, 20)]
        next_ma_target = next_valid_tw_tick_above(max(cands))

    return {
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "above": above,
        "staticTarget": static_target,
        "nextTarget": next_ma_target,
        "gap": gap,
        "gapPct": gap_pct,
        "near5": near5,
        "near10": near10,
        "justAbove": just_above,
    }


# ---------------------------------------------------------------------------
# TWSE / TPEx 官方批次抓取函式（所有端點獨立容錯）
# ---------------------------------------------------------------------------

def candidate_tw_dates(now_tw: datetime, max_back: int = 7) -> List[datetime]:
    """回傳最近幾個可能的台股交易日（排除週末，盤前腳本預設從昨日回推）。"""
    # 若為清晨盤前（09:00 前），最新已收盤交易日最早為昨天
    start = now_tw - timedelta(days=1) if now_tw.hour < 14 else now_tw
    out = []
    cur = start
    while len(out) < max_back:
        if cur.weekday() < 5:
            out.append(cur)
        cur -= timedelta(days=1)
    return out


def fetch_twse_taiex(dates: List[datetime], status: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """抓取證交所 RWD MI_5MINS_HIST 加權指數日線。"""
    for dt in dates[:3]:
        ym = dt.strftime("%Y%m01")
        url = f"https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={ym}&response=json"
        try:
            j = http_get_json(url)
            rows = j.get("data") or []
            if rows:
                last = rows[-1]
                iso = roc_to_iso(last[0])
                o, h, l, c = parse_float(last[1]), parse_float(last[2]), parse_float(last[3]), parse_float(last[4])
                prev_c = parse_float(rows[-2][4]) if len(rows) >= 2 else None
                chg = round(c - prev_c, 2) if (c is not None and prev_c is not None) else None
                chg_pct = round((chg / prev_c) * 100.0, 2) if (chg is not None and prev_c) else None
                status["twse_taiex"] = {"ok": True, "date": iso}
                return {"date": iso, "open": o, "high": h, "low": l, "close": c, "change": chg, "change_pct": chg_pct}
        except Exception as exc:
            status["twse_taiex"] = {"ok": False, "error": str(exc)}
    return None


def fetch_twse_daily_quotes(dates: List[datetime], status: Dict[str, Any]) -> Tuple[Optional[str], Dict[str, Dict[str, Any]]]:
    """抓取證交所 MI_INDEX ALLBUT0999 上市全市場收盤。"""
    for dt in dates[:5]:
        dstr = dt.strftime("%Y%m%d")
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={dstr}&type=ALLBUT0999&response=json"
        try:
            j = http_get_json(url)
            if j.get("stat") != "OK":
                continue
            tables = j.get("tables") or []
            stock_table = None
            for t in tables:
                fields = t.get("fields") or []
                if "證券代號" in fields and "收盤價" in fields:
                    stock_table = t
                    break
            if not stock_table or not stock_table.get("data"):
                continue
            fields = stock_table["fields"]
            idx_code = fields.index("證券代號")
            idx_vol = fields.index("成交股數") if "成交股數" in fields else None
            idx_open = fields.index("開盤價") if "開盤價" in fields else None
            idx_high = fields.index("最高價") if "最高價" in fields else None
            idx_low = fields.index("最低價") if "最低價" in fields else None
            idx_close = fields.index("收盤價")
            idx_sign = fields.index("漲跌(+/-)") if "漲跌(+/-)" in fields else None
            idx_diff = fields.index("漲跌價差") if "漲跌價差" in fields else None

            quotes: Dict[str, Dict[str, Any]] = {}
            for row in stock_table["data"]:
                code = str(row[idx_code]).strip()
                c = parse_float(row[idx_close])
                if c is None:
                    continue
                diff = parse_float(row[idx_diff]) if idx_diff is not None else None
                sign_raw = str(row[idx_sign]) if idx_sign is not None else ""
                if diff is not None and "-" in sign_raw:
                    diff = -abs(diff)
                prev_c = round(c - diff, 4) if diff is not None else None
                chg_pct = round((diff / prev_c) * 100.0, 2) if (diff is not None and prev_c and prev_c > 0) else None
                vol_shares = parse_float(row[idx_vol]) if idx_vol is not None else None
                quotes[code] = {
                    "close": c,
                    "open": parse_float(row[idx_open]) if idx_open is not None else None,
                    "high": parse_float(row[idx_high]) if idx_high is not None else None,
                    "low": parse_float(row[idx_low]) if idx_low is not None else None,
                    "volLots": round(vol_shares / 1000.0, 3) if vol_shares is not None else None,
                    "change": diff,
                    "changePct": chg_pct,
                    "prevClose": prev_c,
                }
            iso = dt.strftime("%Y-%m-%d")
            status["twse_quotes"] = {"ok": True, "date": iso, "count": len(quotes)}
            return iso, quotes
        except Exception as exc:
            status["twse_quotes"] = {"ok": False, "error": str(exc)}
    return None, {}


def fetch_tpex_daily_quotes(dates: List[datetime], status: Dict[str, Any]) -> Tuple[Optional[str], Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """抓取櫃買中心 dailyQuotes 上櫃全市場收盤與櫃買指數。"""
    for dt in dates[:5]:
        dstr = dt.strftime("%Y/%m/%d")
        url = f"https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={dstr}&response=json"
        try:
            j = http_get_json(url)
            tables = j.get("tables") or []
            if not tables:
                continue
            rows = tables[0].get("data") or []
            if not rows:
                continue
            quotes: Dict[str, Dict[str, Any]] = {}
            for row in rows:
                if len(row) < 9:
                    continue
                code = str(row[0]).strip()
                c = parse_float(row[2])
                if c is None:
                    continue
                diff = parse_float(row[3])
                prev_c = round(c - diff, 4) if diff is not None else None
                chg_pct = round((diff / prev_c) * 100.0, 2) if (diff is not None and prev_c and prev_c > 0) else None
                vol_shares = parse_float(row[8])
                quotes[code] = {
                    "close": c,
                    "open": parse_float(row[4]),
                    "high": parse_float(row[5]),
                    "low": parse_float(row[6]),
                    "volLots": round(vol_shares / 1000.0, 3) if vol_shares is not None else None,
                    "change": diff,
                    "changePct": chg_pct,
                    "prevClose": prev_c,
                }
            iso = dt.strftime("%Y-%m-%d")
            tpex_idx = None
            # 嘗試順便抓取櫃買指數
            try:
                idx_j = http_get_json(f"https://www.tpex.org.tw/www/zh-tw/indexInfo/sectinx?date={dstr}&response=json")
                itables = idx_j.get("tables") or []
                if itables and itables[0].get("data"):
                    first = itables[0]["data"][0]
                    tpex_idx = {"close": parse_float(first[1]), "change_pct": parse_float(first[3])}
            except Exception:
                pass
            status["tpex_quotes"] = {"ok": True, "date": iso, "count": len(quotes)}
            return iso, quotes, tpex_idx
        except Exception as exc:
            status["tpex_quotes"] = {"ok": False, "error": str(exc)}
    return None, {}, None


def fetch_twse_t86(trade_date_iso: str, status: Dict[str, Any]) -> Dict[str, Dict[str, int]]:
    """抓取證交所 T86 上市個股三大法人買賣超（轉換為張）。"""
    dstr = trade_date_iso.replace("-", "")
    url = f"https://www.twse.com.tw/rwd/zh/fund/T86?date={dstr}&selectType=ALLBUT0999&response=json"
    out: Dict[str, Dict[str, int]] = {}
    try:
        j = http_get_json(url)
        rows = j.get("data") or []
        fields = j.get("fields") or []
        if not rows or not fields:
            status["twse_t86"] = {"ok": False, "error": "empty data"}
            return out
        idx_code = 0
        idx_foreign = next((i for i, f in enumerate(fields) if "外陸資買賣超股數(不含外資自營商)" in f), 4)
        idx_trust = next((i for i, f in enumerate(fields) if "投信買賣超股數" in f), 10)
        idx_dealer = next((i for i, f in enumerate(fields) if f == "自營商買賣超股數"), 11)
        idx_total = next((i for i, f in enumerate(fields) if "三大法人買賣超股數" in f), -1)
        for r in rows:
            code = str(r[idx_code]).strip()
            f_sh = parse_float(r[idx_foreign]) or 0.0
            t_sh = parse_float(r[idx_trust]) or 0.0
            d_sh = parse_float(r[idx_dealer]) or 0.0
            tot_sh = parse_float(r[idx_total]) if idx_total != -1 else (f_sh + t_sh + d_sh)
            out[code] = {
                "foreign": round(f_sh / 1000.0),
                "trust": round(t_sh / 1000.0),
                "dealer": round(d_sh / 1000.0),
                "total": round((tot_sh or 0.0) / 1000.0),
            }
        status["twse_t86"] = {"ok": True, "count": len(out)}
    except Exception as exc:
        status["twse_t86"] = {"ok": False, "error": str(exc)}
    return out


def fetch_tpex_insti(trade_date_iso: str, status: Dict[str, Any]) -> Dict[str, Dict[str, int]]:
    """抓取櫃買中心上櫃個股三大法人買賣超（轉換為張）。"""
    dstr = trade_date_iso.replace("-", "/")
    url = f"https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?date={dstr}&type=Daily&sect=AL&response=json"
    out: Dict[str, Dict[str, int]] = {}
    try:
        j = http_get_json(url)
        tables = j.get("tables") or []
        if not tables or not tables[0].get("data"):
            status["tpex_insti"] = {"ok": False, "error": "empty data"}
            return out
        for r in tables[0]["data"]:
            if len(r) < 16:
                continue
            code = str(r[0]).strip()
            # 常見欄位：外資淨買賣(10 或 4)、投信淨買賣(13)、自營淨買賣(最後幾欄)、合計(最後欄)
            f_sh = parse_float(r[10]) if len(r) > 10 else 0.0
            t_sh = parse_float(r[13]) if len(r) > 13 else 0.0
            tot_sh = parse_float(r[-1]) or 0.0
            d_sh = tot_sh - (f_sh or 0.0) - (t_sh or 0.0)
            out[code] = {
                "foreign": round((f_sh or 0.0) / 1000.0),
                "trust": round((t_sh or 0.0) / 1000.0),
                "dealer": round(d_sh / 1000.0),
                "total": round(tot_sh / 1000.0),
            }
        status["tpex_insti"] = {"ok": True, "count": len(out)}
    except Exception as exc:
        status["tpex_insti"] = {"ok": False, "error": str(exc)}
    return out


def fetch_twse_bfi82u(trade_date_iso: str, status: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """抓取證交所 BFI82U 上市三大法人買賣金額（億元）。"""
    dstr = trade_date_iso.replace("-", "")
    url = f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?dayDate={dstr}&type=day&response=json"
    try:
        j = http_get_json(url)
        rows = j.get("data") or []
        if not rows:
            status["twse_bfi82u"] = {"ok": False, "error": "empty data"}
            return None
        res = {"foreign": 0.0, "trust": 0.0, "dealer": 0.0, "total": 0.0}
        for r in rows:
            name = str(r[0])
            net = parse_float(r[3]) or 0.0
            if "自營商" in name and "外資" not in name:
                res["dealer"] += net
            elif "投信" in name:
                res["trust"] += net
            elif "外資及陸資(不含外資自營商)" in name:
                res["foreign"] += net
            elif "合計" in name:
                res["total"] = net
        out = {k: round(v / 1e8, 2) for k, v in res.items()}
        status["twse_bfi82u"] = {"ok": True}
        return out
    except Exception as exc:
        status["twse_bfi82u"] = {"ok": False, "error": str(exc)}
        return None


def fetch_twse_margin(trade_date_iso: str, status: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """抓取證交所 MI_MARGN 上市融資餘額（億元）。"""
    dstr = trade_date_iso.replace("-", "")
    url = f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={dstr}&selectType=MS&response=json"
    try:
        j = http_get_json(url)
        tables = j.get("tables") or []
        for t in tables:
            for r in t.get("data") or []:
                if "融資金額" in str(r[0]):
                    prev_k = parse_float(r[4])  # 千元
                    today_k = parse_float(r[5])  # 千元
                    if today_k is not None:
                        bal = round(today_k / 1e5, 2)
                        prev = round(prev_k / 1e5, 2) if prev_k is not None else None
                        chg = round(bal - prev, 2) if prev is not None else None
                        status["twse_margin"] = {"ok": True}
                        return {"balance_billion": bal, "prev_balance_billion": prev, "change_billion": chg}
        status["twse_margin"] = {"ok": False, "error": "margin row not found"}
    except Exception as exc:
        status["twse_margin"] = {"ok": False, "error": str(exc)}
    return None


def fetch_alerts_and_disposal(trade_date_iso: str, status: Dict[str, Any]) -> Tuple[set[str], Dict[str, Tuple[str, str]]]:
    """抓取上市與上櫃注意股、處置股清單。"""
    attention: set[str] = set()
    disposal: Dict[str, Tuple[str, str]] = {}
    d_twse = trade_date_iso.replace("-", "")
    d_tpex = trade_date_iso.replace("-", "/")
    start_iso = (datetime.strptime(trade_date_iso, "%Y-%m-%d") - timedelta(days=45)).strftime("%Y-%m-%d")

    # TWSE 注意
    try:
        j = http_get_json(f"https://www.twse.com.tw/rwd/zh/announcement/notice?startDate={d_twse}&endDate={d_twse}&response=json")
        for r in j.get("data") or []:
            if len(r) >= 2:
                attention.add(str(r[1]).strip())
        status["twse_notice"] = {"ok": True}
    except Exception as exc:
        status["twse_notice"] = {"ok": False, "error": str(exc)}

    # TPEx 注意
    try:
        j = http_get_json(f"https://www.tpex.org.tw/www/zh-tw/bulletin/attention?startDate={d_tpex}&endDate={d_tpex}&response=json")
        for t in j.get("tables") or []:
            for r in t.get("data") or []:
                if r:
                    attention.add(str(r[0]).strip())
        status["tpex_attention"] = {"ok": True}
    except Exception as exc:
        status["tpex_attention"] = {"ok": False, "error": str(exc)}

    # TWSE 處置
    try:
        s_twse = start_iso.replace("-", "")
        j = http_get_json(f"https://www.twse.com.tw/rwd/zh/announcement/punish?startDate={s_twse}&endDate={d_twse}&response=json")
        for r in j.get("data") or []:
            if len(r) >= 7:
                code = str(r[2]).strip()
                period = str(r[6])
                dates_found = re.findall(r"(\d{2,3}/\d{1,2}/\d{1,2})", period)
                if len(dates_found) >= 2:
                    s_iso = roc_to_iso(dates_found[0])
                    e_iso = roc_to_iso(dates_found[1])
                    if s_iso and e_iso and e_iso >= trade_date_iso:
                        disposal[code] = (iso_to_md(s_iso), iso_to_md(e_iso))
        status["twse_punish"] = {"ok": True}
    except Exception as exc:
        status["twse_punish"] = {"ok": False, "error": str(exc)}

    # TPEx 處置（fields: 編號[0], 公布日期[1], 證券代號[2], 證券名稱[3], 累計[4], 處置起訖時間[5]）
    try:
        s_tpex = start_iso.replace("-", "/")
        j = http_get_json(f"https://www.tpex.org.tw/www/zh-tw/bulletin/disposal?startDate={s_tpex}&endDate={d_tpex}&response=json")
        for t in j.get("tables") or []:
            for r in t.get("data") or []:
                if len(r) >= 6:
                    code = str(r[2]).strip()
                    period = str(r[5])
                    dates_found = re.findall(r"(\d{2,3}/\d{1,2}/\d{1,2})", period)
                    if code and len(dates_found) >= 2:
                        s_iso = roc_to_iso(dates_found[0])
                        e_iso = roc_to_iso(dates_found[1])
                        if s_iso and e_iso and e_iso >= trade_date_iso:
                            disposal[code] = (iso_to_md(s_iso), iso_to_md(e_iso))
        status["tpex_disposal"] = {"ok": True, "active_count": len(disposal)}
    except Exception as exc:
        status["tpex_disposal"] = {"ok": False, "error": str(exc)}

    return attention, disposal


def fetch_pbr_and_revenue(trade_date_iso: str, status: Dict[str, Any]) -> Tuple[Dict[str, float], Dict[str, Dict[str, Any]]]:
    """抓取上市櫃 PBR 與最新月營收 OpenAPI。"""
    pbr_map: Dict[str, float] = {}
    rev_map: Dict[str, Dict[str, Any]] = {}
    d_twse = trade_date_iso.replace("-", "")
    d_tpex = trade_date_iso.replace("-", "/")

    # TWSE PBR
    try:
        j = http_get_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date={d_twse}&selectType=ALL&response=json")
        fields = j.get("fields") or []
        idx_pbr = next((i for i, f in enumerate(fields) if "股價淨值比" in f), 5)
        for r in j.get("data") or []:
            v = parse_float(r[idx_pbr])
            if v is not None:
                pbr_map[str(r[0]).strip()] = v
        status["twse_pbr"] = {"ok": True, "count": len(pbr_map)}
    except Exception as exc:
        status["twse_pbr"] = {"ok": False, "error": str(exc)}

    # TPEx PBR
    try:
        j = http_get_json(f"https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate?date={d_tpex}&response=json")
        for t in j.get("tables") or []:
            fields = t.get("fields") or []
            idx_pbr = next((i for i, f in enumerate(fields) if "股價淨值比" in f), 6)
            for r in t.get("data") or []:
                v = parse_float(r[idx_pbr]) if len(r) > idx_pbr else None
                if v is not None:
                    pbr_map[str(r[0]).strip()] = v
        status["tpex_pbr"] = {"ok": True}
    except Exception as exc:
        status["tpex_pbr"] = {"ok": False, "error": str(exc)}

    # TWSE & TPEx 月營收 OpenAPI
    for key, url in [
        ("twse_rev", "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"),
        ("tpex_rev", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"),
    ]:
        try:
            rows = http_get_json(url)
            if isinstance(rows, list):
                for item in rows:
                    code = str(item.get("公司代號") or "").strip()
                    rev_k = parse_float(item.get("營業收入-當月營收"))
                    if code and rev_k is not None:
                        ym_raw = str(item.get("資料年月") or "")
                        ym_iso = None
                        if len(ym_raw) in (5, 6) and ym_raw.isdigit():
                            y = int(ym_raw[:-2]) + 1911
                            m = int(ym_raw[-2:])
                            ym_iso = f"{y:04d}-{m:02d}"
                        rev_map[code] = {
                            "revenue": round(rev_k * 1000.0),
                            "mom": parse_float(item.get("營業收入-上月比較增減(%)")),
                            "yoy": parse_float(item.get("營業收入-去年同月增減(%)")),
                            "revenueYearMonth": ym_iso,
                        }
            status[key] = {"ok": True, "count": len(rev_map)}
        except Exception as exc:
            status[key] = {"ok": False, "error": str(exc)}

    return pbr_map, rev_map


def fetch_day_trading(
    trade_date_iso: str,
    twse_quotes: Dict[str, Dict[str, Any]],
    tpex_quotes: Dict[str, Dict[str, Any]],
    status: Dict[str, Any],
) -> Dict[str, Any]:
    """抓取證交所 TWTB4U 與櫃買中心 intraday/stat 官方現股當沖資料並計算當沖比。"""
    dt_by_code: Dict[str, Dict[str, Any]] = {}
    market_stats: Dict[str, Any] = {"twse_ratio": None, "tpex_ratio": None}
    d_twse = trade_date_iso.replace("-", "")
    d_tpex = trade_date_iso.replace("-", "/")

    # 1. TWSE TWTB4U
    try:
        j = http_get_json(f"https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={d_twse}&response=json")
        tables = j.get("tables") or []
        if len(tables) >= 1 and tables[0].get("data"):
            market_stats["twse_ratio"] = parse_float(tables[0]["data"][0][1])
        if len(tables) >= 2 and tables[1].get("data"):
            for r in tables[1]["data"]:
                code = str(r[0]).strip()
                name = str(r[1]).strip()
                if not re.match(r"^\d{4}$", code):
                    continue
                dt_sh = parse_float(r[3])
                q = twse_quotes.get(code)
                vol_lots = q.get("volLots") if q else None
                if dt_sh is None or not vol_lots or vol_lots <= 0:
                    continue
                dt_lots = round(dt_sh / 1000.0)
                ratio = round(min(100.0, (dt_sh / (vol_lots * 1000.0)) * 100.0), 2)
                dt_by_code[code] = {
                    "code": code,
                    "name": name,
                    "market": "上市",
                    "dt_lots": dt_lots,
                    "vol_lots": round(vol_lots),
                    "ratio": ratio,
                    "source": "https://www.twse.com.tw/zh/trading/day-trading/twtb4u.html",
                }
        status["twse_daytrade"] = {"ok": True, "count": sum(1 for v in dt_by_code.values() if v["market"] == "上市")}
    except Exception as exc:
        status["twse_daytrade"] = {"ok": False, "error": str(exc)}

    # 2. TPEx intraday/stat
    try:
        j = http_get_json(f"https://www.tpex.org.tw/www/zh-tw/intraday/stat?type=Daily&date={d_tpex}&response=json")
        tables = j.get("tables") or []
        if len(tables) >= 1 and tables[0].get("data"):
            market_stats["tpex_ratio"] = parse_float(tables[0]["data"][0][1])
        if len(tables) >= 2 and tables[1].get("data"):
            for r in tables[1]["data"]:
                code = str(r[0]).strip()
                name = str(r[1]).strip()
                if not re.match(r"^\d{4}$", code):
                    continue
                dt_sh = parse_float(r[3])
                q = tpex_quotes.get(code)
                vol_lots = q.get("volLots") if q else None
                if dt_sh is None or not vol_lots or vol_lots <= 0:
                    continue
                dt_lots = round(dt_sh / 1000.0)
                ratio = round(min(100.0, (dt_sh / (vol_lots * 1000.0)) * 100.0), 2)
                dt_by_code[code] = {
                    "code": code,
                    "name": name,
                    "market": "上櫃",
                    "dt_lots": dt_lots,
                    "vol_lots": round(vol_lots),
                    "ratio": ratio,
                    "source": "https://www.tpex.org.tw/zh-tw/mainboard/trading/day-trading/statistics/day.html",
                }
        status["tpex_daytrade"] = {"ok": True, "count": sum(1 for v in dt_by_code.values() if v["market"] == "上櫃")}
    except Exception as exc:
        status["tpex_daytrade"] = {"ok": False, "error": str(exc)}

    qualified_all = [v for v in dt_by_code.values() if v["vol_lots"] >= 1000]
    qualified_all.sort(key=lambda x: (-x["ratio"], -x["vol_lots"]))
    qualified_twse = [v for v in qualified_all if v["market"] == "上市"]

    return {
        "market_stats": market_stats,
        "by_code": dt_by_code,
        "top8_all": qualified_all[:8],
        "top20_twse": qualified_twse[:20],
    }


def compute_strength_and_activity(
    rebuilt_stocks: List[Dict[str, Any]],
    taiex_change_pct: float,
    daytrade_data: Dict[str, Any],
    overnight_baseline: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """從研究名單自動計算強勢股三榜、強勢股當沖交集與個股彈窗 activity28 徽章。"""
    dt_by_code = daytrade_data.get("by_code", {})
    desk_map = overnight_baseline.get("desk_activity", {})
    bench_pct = taiex_change_pct if isinstance(taiex_change_pct, (int, float)) else 0.0

    enriched = []
    for s in rebuilt_stocks:
        tr = s.get("trend") or []
        close = s.get("close")
        chg = s.get("changePct")
        vol = s.get("volLots") or 0
        weekly = round(((tr[-1] - tr[-6]) / tr[-6]) * 100.0, 2) if (len(tr) >= 6 and tr[-6]) else None
        # 計算下一交易日站穩三線之最小整數/合法報價門檻
        next_th = None
        if len(tr) >= 20 and s.get("market") != "興櫃":
            cands = []
            for n in (5, 10, 20):
                tail_sum = sum(tr[-(n - 1):])
                cands.append(tail_sum / (n - 1))
            next_th = next_valid_tw_tick_above(max(cands))
        dt_rec = dt_by_code.get(s["code"])
        enriched.append({
            "code": s["code"],
            "name": s["name"],
            "market": s["market"],
            "close": close,
            "changePct": chg,
            "weeklyPct": weekly,
            "volLots": round(vol) if isinstance(vol, (int, float)) else 0,
            "above": s.get("above"),
            "justAbove": bool(s.get("justAbove")),
            "limitUp": bool(s.get("limitUp")),
            "attention": bool(s.get("attention")),
            "disposition": bool(s.get("disposition")),
            "totalLots": s.get("totalLots"),
            "foreignLots": s.get("foreignLots"),
            "trustLots": s.get("trustLots"),
            "daytrade_ratio": dt_rec["ratio"] if dt_rec else None,
            "daytrade_lots": dt_rec["dt_lots"] if dt_rec else None,
            "daytrade_source": dt_rec["source"] if dt_rec else None,
            "next_threshold": next_th,
        })

    # 強勢股條件：站上三線 + 漲幅 > 大盤 + 成交 >= 3,000 張 + 週漲 > 0
    def is_strong(item: Dict[str, Any], min_chg: float) -> bool:
        return (
            item["above"] is True
            and isinstance(item["changePct"], (int, float)) and item["changePct"] > min_chg
            and item["volLots"] >= 3000
            and isinstance(item["weeklyPct"], (int, float)) and item["weeklyPct"] > 0
        )

    criterion_note = f"日漲幅 > 大盤（{bench_pct:+.2f}%）、成交 ≥ 3,000 張、站上 5／10／20 日線且週漲為正"
    force_0 = [x for x in enriched if is_strong(x, bench_pct)]
    if len(force_0) < 3 and bench_pct > 0:
        force_0 = [x for x in enriched if is_strong(x, 0.0)]
        criterion_note = "日漲幅 > 0%、成交 ≥ 3,000 張、站上 5／10／20 日線且週漲為正"
    force_0.sort(key=lambda x: (-(x["changePct"] or -999), -(x["weeklyPct"] or -999)))

    force_1 = [x for x in force_0 if isinstance(x["totalLots"], (int, float)) and x["totalLots"] > 0]
    force_just = [x for x in force_0 if x.get("justAbove") is True]
    force_2 = sorted(
        [x for x in enriched if x["above"] is not None and isinstance(x["weeklyPct"], (int, float))],
        key=lambda x: -x["weeklyPct"],
    )[:10]

    # 強勢股與當沖交集（給 #daytrade 的 turn-2 分頁）
    turn_2 = sorted(
        [x for x in force_0 if x["daytrade_ratio"] is not None],
        key=lambda x: -x["daytrade_ratio"],
    )

    # 組合 activity28 給前端 selector.js profile28(s) 彈窗顯示
    activity28: Dict[str, Dict[str, Any]] = {}
    strong_codes = {x["code"] for x in force_0}
    for x in enriched:
        code = x["code"]
        rec: Dict[str, Any] = {}
        if code in strong_codes and x["weeklyPct"] is not None:
            rec["weekly"] = x["weeklyPct"]
        if x["daytrade_ratio"] is not None:
            rec["r"] = x["daytrade_ratio"]
            rec["source"] = x["daytrade_source"]
        if code in desk_map:
            rec["desk"] = desk_map[code]
        if rec:
            activity28[code] = rec

    strength_out = {
        "criterion_note": criterion_note,
        "force_0": force_0,
        "force_1": force_1,
        "force_just": force_just,
        "force_2": force_2,
    }
    daytrade_out = {
        "market_stats": daytrade_data.get("market_stats", {}),
        "top8_all": daytrade_data.get("top8_all", []),
        "top20_twse": daytrade_data.get("top20_twse", []),
        "strong_overlap": turn_2,
    }
    return strength_out, daytrade_out, activity28


# 常見隔日沖高頻分點名單（分點代號、分點名稱、歷史隔日賣出參考比率）
KNOWN_OVERNIGHT_BROKERS = [
    ("9268", "凱基台北", "高頻隔日沖主力"),
    ("9227", "凱基城中", "77% 隔日轉賣"),
    ("920F", "凱基站前", "70% 隔日轉賣"),
    ("9898", "元大新莊", "95% 隔日轉賣"),
    ("9658", "富邦建國", "高頻隔日沖主力"),
    ("9217", "凱基松山", "高頻隔日沖主力"),
    ("9822", "元大土城學", "高頻隔日沖主力"),
    ("9875", "元大土城永", "高頻隔日沖主力"),
    ("9897", "元大土城", "高頻隔日沖主力"),
    ("5858", "統一嘉義", "高頻隔日沖主力"),
]
KNOWN_OVERNIGHT_NAMES = {name for _, name, _ in KNOWN_OVERNIGHT_BROKERS} | {
    "國票敦北", "富邦嘉義", "群益金鼎大安", "元大府城", "凱基市政", "元富城東", "美林", "美商高盛", "摩根大通",
}


def fetch_overnight_brokers(
    trade_date_iso: str,
    rebuilt_stocks: List[Dict[str, Any]],
    prev_overnight_buys: List[Dict[str, Any]],
    prev_overnight_date: str,
    baseline: Dict[str, Any],
    status: Dict[str, Any],
) -> Dict[str, Any]:
    """
    即時抓取隔日沖分點資料（低頻輕量請求 + 獨立容錯降級）：
      1. BeRich 隔日沖主力分點排行 + 前 4 大主力分點買超前五名 (/rankings/daytrade-broker-branches & /branch/{code})
      2. Yahoo 股市個股分點買賣超（僅查當日研究名單內「收盤漲停」個股，約 5–15 檔）
    若兩者皆失敗則優雅保留 baseline 不中斷流程。
    """
    out = copy.deepcopy(baseline)
    in_pool = {s["code"] for s in rebuilt_stocks}
    live_date = ""
    top_brokers_live: List[Dict[str, Any]] = []
    branch_top5_list: List[Dict[str, Any]] = []

    # 1. 抓取 BeRich 隔日沖主力分點排行
    ranked_branches: List[Tuple[str, str]] = []
    try:
        r_rank = http_get_text("https://berich.cc/rankings/daytrade-broker-branches", timeout=15)
        dts = re.findall(r"(20\d{2}-\d{2}-\d{2})", r_rank)
        if dts:
            live_date = max(dts)
        seen_b = set()
        for bcode, btxt in re.findall(r'href="/branch/([A-Za-z0-9]+)"[^>]*>(.*?)</a>', r_rank, re.S):
            if bcode in seen_b:
                continue
            seen_b.add(bcode)
            clean_name = re.sub(r"<[^>]+>", "", btxt).strip()
            clean_name = re.sub(r"[（(][A-Za-z0-9]+[）)]", "", clean_name).strip()
            if clean_name:
                ranked_branches.append((bcode, clean_name))
            if len(ranked_branches) >= 4:
                break
        status["berich_rank"] = {"ok": True, "date": live_date, "branches": len(ranked_branches)}
    except Exception as exc:
        status["berich_rank"] = {"ok": False, "error": str(exc)}

    # 補入經典隔日沖分點凱基城中(9227)與元大新莊(9898)確保至少涵蓋前 4 大代表分點
    target_branches = list(ranked_branches)
    for bc, bn, _ in [("9227", "凱基城中", ""), ("920F", "凱基站前", ""), ("9898", "元大新莊", "")]:
        if len(target_branches) >= 5:
            break
        if all(x[0] != bc for x in target_branches):
            target_branches.append((bc, bn))

    # 2. 抓取前 4–5 個主力分點之當日買超前五名
    tag_lookup = {c: tag for c, _, tag in KNOWN_OVERNIGHT_BROKERS}
    for bcode, bname in target_branches[:4]:
        try:
            time.sleep(0.2)
            html_b = http_get_text(f"https://berich.cc/branch/{bcode}", timeout=15)
            dts_b = re.findall(r"(20\d{2}-\d{2}-\d{2})", html_b)
            if dts_b:
                live_date = max([live_date, *dts_b]) if live_date else max(dts_b)
            # 解析該分點買超列表：<a href="/stock/9945">潤泰新</a> ... 1,139 張 0 張 + 1,139 張
            items = []
            seen_st = set()
            for m in re.finditer(r'href="/stock/(\d{4})"[^>]*>(.*?)</a>(.{0,320})', html_b, re.S):
                scode = m.group(1)
                if scode in seen_st:
                    continue
                sname = re.sub(r"<[^>]+>", "", m.group(2)).strip()
                sname = re.sub(r"[（(]\s*\d{4}\s*[）)]", "", sname).strip()
                tail_txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(3))).strip()
                m_net = re.search(r"\+\s*([\d,]+)\s*張", tail_txt)
                if not m_net:
                    continue
                net_lots = int(m_net.group(1).replace(",", ""))
                seen_st.add(scode)
                items.append({
                    "code": scode,
                    "name": sname,
                    "net_lots": net_lots,
                    "in_pool": scode in in_pool,
                })
                if len(items) >= 5:
                    break
            if items:
                branch_top5_list.append({
                    "code": bcode,
                    "name": bname,
                    "url": f"https://berich.cc/branch/{bcode}",
                    "items": items,
                })
                top1 = items[0]
                top_brokers_live.append({
                    "name": bname,
                    "code": bcode,
                    "sell_next_ratio": tag_lookup.get(bcode, "隔日沖主力"),
                    "sample_text": f"BeRich {iso_to_md(live_date or trade_date_iso)} 即時榜",
                    "top_stock_text": f"買超張數最多　{top1['name']} +{top1['net_lots']:,} 張",
                    "bar_pct": 85 if bcode in ("9268", "9898") else 75,
                })
        except Exception:
            continue

    # 3. 抓取當日研究名單內「收盤漲停」個股的 Yahoo 分點買超，比對隔日沖分點
    limit_stocks = [s for s in rebuilt_stocks if s.get("limitUp") is True and s.get("close")]
    limit_buys: List[Dict[str, Any]] = []
    desk_activity: Dict[str, Dict[str, Any]] = {}
    yahoo_ok = 0

    for s in limit_stocks[:15]:
        code = s["code"]
        close = float(s["close"])
        vol_lots = float(s.get("volLots") or 0)
        try:
            time.sleep(0.15)
            y_url = f"https://tw.stock.yahoo.com/quote/{code}/broker-trading"
            y_html = http_get_text(y_url, timeout=15)
            yahoo_ok += 1
            # 解析分點列：<span class="W(34%) Ta(s)">凱基台北</span><span>買</span><span>賣</span><span>淨</span>
            rows = re.findall(
                r'<span class="W\(34%\) Ta\(s\)">([^<]+)</span>'
                r'<span[^>]*>([\d,]+)</span>'
                r'<span[^>]*>([\d,]+)</span>'
                r'<span[^>]*>([+\-]?\d[\d,]*)</span>',
                y_html,
            )
            for bname, _buy_s, _sell_s, net_s in rows:
                bname = bname.strip()
                net_lots = int(net_s.replace(",", "").replace("+", ""))
                if net_lots <= 0:
                    continue
                if bname not in KNOWN_OVERNIGHT_NAMES:
                    continue
                amt_ntd = net_lots * 1000.0 * close
                vol_pct = round((net_lots / vol_lots) * 100.0, 1) if vol_lots > 0 else None
                # 門檻：漲停股單一隔日沖分點淨買超金額 >= 500 萬元（或 >= 30 張）
                if amt_ntd >= 5_000_000 or net_lots >= 30:
                    limit_buys.append({
                        "code": code,
                        "name": s["name"],
                        "above": s.get("above"),
                        "broker": bname,
                        "net_lots": net_lots,
                        "amount_ntd": round(amt_ntd),
                        "vol_pct": vol_pct,
                        "changePct": s.get("changePct"),
                        "source": y_url,
                    })
                    if code not in desk_activity or net_lots > desk_activity[code]["net"]:
                        desk_activity[code] = {"name": bname, "net": net_lots, "source": y_url}
        except Exception:
            continue

    limit_buys.sort(key=lambda x: -x["amount_ntd"])
    status["yahoo_limit_brokers"] = {
        "ok": yahoo_ok > 0 or len(limit_stocks) == 0,
        "checked_limit_stocks": len(limit_stocks),
        "yahoo_fetched": yahoo_ok,
        "matched_overnight_buys": len(limit_buys),
    }

    # 4. T+1 隔日轉賣驗證：檢查前一個交易日大額買超的隔日沖分點，今日是否真的轉賣及股價表現
    prev_sell_checks: List[Dict[str, Any]] = []
    by_code_cur = {s["code"]: s for s in rebuilt_stocks}
    if prev_overnight_buys and prev_overnight_date and prev_overnight_date < trade_date_iso:
        seen_pair = set()
        for prev in prev_overnight_buys[:8]:
            pcode = prev.get("code")
            pbroker = prev.get("broker")
            if not pcode or not pbroker or (pcode, pbroker) in seen_pair:
                continue
            seen_pair.add((pcode, pbroker))
            cur_s = by_code_cur.get(pcode)
            cur_close = cur_s.get("close") if cur_s else None
            cur_pct = cur_s.get("changePct") if cur_s else None
            try:
                time.sleep(0.15)
                y_url = f"https://tw.stock.yahoo.com/quote/{pcode}/broker-trading"
                y_html = http_get_text(y_url, timeout=15)
                rows = re.findall(
                    r'<span class="W\(34%\) Ta\(s\)">([^<]+)</span>'
                    r'<span[^>]*>([\d,]+)</span>'
                    r'<span[^>]*>([\d,]+)</span>'
                    r'<span[^>]*>([+\-]?\d[\d,]*)</span>',
                    y_html,
                )
                matched_net = None
                for bname, _b, _s, net_s in rows:
                    if bname.strip() == pbroker:
                        matched_net = int(net_s.replace(",", "").replace("+", ""))
                        break
                if matched_net is not None:
                    amt = abs(matched_net) * 1000.0 * float(cur_close or 0)
                    prev_sell_checks.append({
                        "code": pcode,
                        "name": prev.get("name") or (cur_s.get("name") if cur_s else pcode),
                        "broker": pbroker,
                        "prev_lots": prev.get("net_lots"),
                        "today_net_lots": matched_net,
                        "today_amount_ntd": round(amt),
                        "today_change_pct": cur_pct,
                        "source": y_url,
                    })
            except Exception:
                continue
    status["overnight_t1_check"] = {"ok": True, "prev_date": prev_overnight_date, "checked": len(prev_sell_checks)}

    if top_brokers_live or limit_buys or branch_top5_list:
        eff_date_md = iso_to_md(live_date or trade_date_iso)
        return {
            "live": True,
            "as_of": eff_date_md,
            "trade_date_iso": trade_date_iso,
            "heading": f"{eff_date_md} 主力隔日沖分點進出與 T+1 轉賣驗證",
            "intro": (
                f"整合 BeRich 隔日沖主力分點排行與 Yahoo 股市分點明細（{eff_date_md} 收盤），"
                "追蹤高頻短線分點在當日漲停股的大額買超、各分點前五大買超，以及前日買超分點今日實際轉賣情形。"
                "單一分點含多位客戶，無法確認同一人隔日賣出，比率亦不可直接預測隔日漲跌。"
            ),
            "brokers": top_brokers_live[:4] if top_brokers_live else out.get("brokers", []),
            "limit_buys": limit_buys[:15],
            "branch_top5": branch_top5_list[:4],
            "prev_sell_date": iso_to_md(prev_overnight_date) if prev_overnight_date else "",
            "prev_sell_checks": prev_sell_checks,
            "desk_activity": desk_activity,
        }

    status["overnight_brokers"] = {"ok": True, "mode": "baseline_fallback", "as_of": out.get("as_of", "")}
    return out


# ---------------------------------------------------------------------------
# 台指期夜盤、美股 yfinance、預測市場與財經新聞 RSS
# ---------------------------------------------------------------------------

def fetch_taifex_and_histock_futures(fallback: Dict[str, Any], status: Dict[str, Any]) -> Dict[str, Any]:
    fut = copy.deepcopy(fallback)
    try:
        html = http_get_text("https://histock.tw/index-tw/FITXP")
        # 優先解析 meta description：「台指期(盤後) (FITXP) 期貨, 指數 38162.0, 漲跌 798.0」
        m_meta = re.search(r"指數\s*([\d,]+(?:\.\d+)?)\s*,\s*漲跌\s*([+\-−]?[\d,]+(?:\.\d+)?)", html)
        if m_meta:
            p = parse_float(m_meta.group(1))
            chg = parse_float(m_meta.group(2))
            if p is not None:
                fut["night_close"] = round(p)
                if chg is not None:
                    fut["night_change"] = round(chg)
                    prev_p = p - chg
                    if prev_p > 0:
                        fut["night_change_pct"] = round((chg / prev_p) * 100.0, 2)
                fut["timestamp"] = datetime.now(TZ_TW).strftime("%m/%d %H:%M").lstrip("0")
                status["histock_fitxp"] = {"ok": True, "night_close": fut["night_close"], "night_change": fut["night_change"]}
                return fut
        status["histock_fitxp"] = {"ok": False, "error": "price pattern not matched, kept fallback"}
    except Exception as exc:
        status["histock_fitxp"] = {"ok": False, "error": str(exc)}
    return fut


def fetch_us_batch_yfinance(
    tickers: List[str],
    baseline_sessions: Dict[str, Any],
    fallback_indices: Dict[str, Any],
    fallback_cross: Dict[str, Any],
    status: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Optional[float], str]:
    """使用 yfinance 批次抓取美股指數、跨資產與 134 檔美股（含優雅降級）。"""
    sessions = copy.deepcopy(baseline_sessions)
    indices = copy.deepcopy(fallback_indices)
    cross = copy.deepcopy(fallback_cross)
    usd_twd = None
    us_trade_date = ""

    if yf is None:
        status["yfinance"] = {"ok": False, "error": "yfinance not installed, using baseline"}
        return sessions, indices, cross, usd_twd, us_trade_date

    macro_syms = ["^SOX", "^IXIC", "^GSPC", "^DJI", "CL=F", "BZ=F", "^VIX", "TWD=X"]
    # 過濾掉明顯非公開掛牌或代碼特殊之個股（保留其 baseline）
    skip_yf = {"ANT", "SPCX", "SKHY", "ECHO", "QNC"}
    eq_syms = [t for t in tickers if t not in skip_yf]
    all_syms = list(dict.fromkeys(macro_syms + eq_syms))

    try:
        df = yf.download(
            tickers=all_syms,
            period="5d",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
        updated_eq = 0
        for sym in all_syms:
            try:
                sub = df[sym] if sym in df.columns.get_level_values(0) else None
                if sub is None or sub.empty:
                    continue
                closes = sub["Close"].dropna()
                if len(closes) < 2:
                    continue
                last_c = float(closes.iloc[-1])
                prev_c = float(closes.iloc[-2])
                chg = round(last_c - prev_c, 2)
                chg_pct = round((chg / prev_c) * 100.0, 2) if prev_c else 0.0
                if not us_trade_date and sym == "^GSPC":
                    us_trade_date = closes.index[-1].strftime("%Y-%m-%d")

                if sym in indices:
                    indices[sym].update({"close": round(last_c, 2), "change": chg, "change_pct": chg_pct})
                elif sym in cross:
                    cross[sym].update({"close": round(last_c, 2), "change_pct": chg_pct})
                elif sym == "TWD=X":
                    usd_twd = round(last_c, 3)
                elif sym in sessions:
                    sessions[sym]["c"] = round(last_c, 2)
                    sessions[sym]["prior"] = round(prev_c, 2)
                    sessions[sym]["pct"] = chg_pct
                    # 若無即時盤後，優雅降級以正式收盤價補齊 ah 欄位
                    sessions[sym]["ah"] = [round(last_c, 2), 0.0, "收盤"]
                    updated_eq += 1
            except Exception:
                continue

        # 嘗試補抓 8 檔焦點股的盤後價（輕量單批 1d 5m prepost）
        try:
            focus_8 = ["NVDA", "AVGO", "TSM", "MU", "AMD", "SNDK"]
            df_ah = yf.download(
                tickers=focus_8, period="1d", interval="5m", prepost=True,
                group_by="ticker", progress=False, threads=True,
            )
            for sym in focus_8:
                try:
                    sub = df_ah[sym] if sym in df_ah.columns.get_level_values(0) else None
                    if sub is None or sub.empty:
                        continue
                    closes = sub["Close"].dropna()
                    if len(closes) >= 1 and sym in sessions and sessions[sym].get("c"):
                        ah_p = round(float(closes.iloc[-1]), 2)
                        reg_c = float(sessions[sym]["c"])
                        ah_pct = round(((ah_p - reg_c) / reg_c) * 100.0, 2) if reg_c else 0.0
                        ts_tw = closes.index[-1].tz_convert(TZ_TW).strftime("%H:%M") if closes.index[-1].tzinfo else "盤後"
                        sessions[sym]["ah"] = [ah_p, ah_pct, ts_tw]
                except Exception:
                    continue
        except Exception:
            pass

        status["yfinance"] = {"ok": True, "updated_equities": updated_eq, "us_trade_date": us_trade_date}
    except Exception as exc:
        status["yfinance"] = {"ok": False, "error": str(exc)}

    return sessions, indices, cross, usd_twd, us_trade_date


def fetch_prediction_markets(fallback_odds: List[Dict[str, Any]], status: Dict[str, Any]) -> List[Dict[str, Any]]:
    """嘗試讀取 Polymarket / Kalshi 公開 API；若失敗則優雅保留上一次數值。"""
    odds = copy.deepcopy(fallback_odds)
    updated = 0
    for item in odds:
        for lk in item.get("links", []):
            href = lk.get("href", "")
            if "polymarket.com/event/" in href:
                slug = href.rstrip("/").split("/event/")[-1].split("/")[0]
                try:
                    j = http_get_json(f"https://gamma-api.polymarket.com/events?slug={slug}", timeout=12)
                    if isinstance(j, list) and j and j[0].get("markets"):
                        m0 = j[0]["markets"][0]
                        prices = m0.get("outcomePrices")
                        if isinstance(prices, str):
                            prices = json.loads(prices)
                        if isinstance(prices, list) and prices:
                            prob = round(float(prices[0]) * 100)
                            item["probability"] = f"{prob}%"
                            updated += 1
                            break
                except Exception:
                    continue
    status["prediction_markets"] = {"ok": True, "updated_contracts": updated}
    return odds


def fetch_news_rss(status: Dict[str, Any], limit_per_feed: int = 8) -> List[Dict[str, str]]:
    """抓取台灣與國際財經 RSS 最新標題與摘要供 AI 分析。"""
    items: List[Dict[str, str]] = []
    feed_stats = {}
    for source_name, url in NEWS_RSS_FEEDS:
        cnt = 0
        try:
            xml_txt = http_get_text(url, timeout=15)
            root = ET.fromstring(xml_txt)
            for node in root.findall(".//item")[:limit_per_feed]:
                title = (node.findtext("title") or "").strip()
                link = (node.findtext("link") or "").strip()
                desc = re.sub(r"<[^>]+>", "", (node.findtext("description") or "")).strip()[:280]
                pub = (node.findtext("pubDate") or "").strip()
                if title and link:
                    items.append({
                        "source": source_name,
                        "title": title,
                        "url": link,
                        "summary": desc,
                        "published": pub,
                    })
                    cnt += 1
            feed_stats[source_name] = cnt
        except Exception as exc:
            feed_stats[source_name] = f"err: {str(exc)[:60]}"
    status["news_rss"] = {"ok": True, "total": len(items), "feeds": feed_stats}
    return items


# ---------------------------------------------------------------------------
# 51 集團三榜重算（三線達標家數 / 單日漲跌 / 近五日漲跌）
# ---------------------------------------------------------------------------

def compute_taiwan_groups_51(
    groups_51: List[Dict[str, Any]],
    stock_trends: Dict[str, List[float]],
    latest_quotes: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    rows_summary = []
    for g in groups_51:
        members_eval = []
        for m in g.get("members", []):
            code = m["code"]
            tr = stock_trends.get(code, [])
            q = latest_quotes.get(code, {})
            close = q.get("close") if q.get("close") is not None else (tr[-1] if tr else None)
            if close is None:
                continue
            day_pct = q.get("changePct")
            if day_pct is None and len(tr) >= 2 and tr[-2]:
                day_pct = round(((tr[-1] - tr[-2]) / tr[-2]) * 100.0, 2)
            five_pct = round(((tr[-1] - tr[-6]) / tr[-6]) * 100.0, 2) if (len(tr) >= 6 and tr[-6]) else None
            above = False
            if len(tr) >= 20:
                ma5 = sum(tr[-5:]) / 5.0
                ma10 = sum(tr[-10:]) / 10.0
                ma20 = sum(tr[-20:]) / 20.0
                above = tr[-1] > max(ma5, ma10, ma20)
            members_eval.append({
                "code": code,
                "name": m["name"],
                "above": above,
                "day_pct": day_pct,
                "five_pct": five_pct,
            })
        n = len(members_eval)
        if n == 0:
            continue
        above_list = [x for x in members_eval if x["above"]]
        day_vals = [x["day_pct"] for x in members_eval if x["day_pct"] is not None]
        five_vals = [x["five_pct"] for x in members_eval if x["five_pct"] is not None]
        day_avg = round(sum(day_vals) / len(day_vals), 2) if day_vals else 0.0
        five_avg = round(sum(five_vals) / len(five_vals), 2) if five_vals else 0.0
        ratio = round(100.0 * len(above_list) / n, 2)
        rows_summary.append({
            "name": g["name"],
            "sample_count": n,
            "above_count": len(above_list),
            "above_ratio": ratio,
            "day_avg": day_avg,
            "five_avg": five_avg,
            "above_names": [x["name"] for x in sorted(above_list, key=lambda z: -(z["day_pct"] or -999))],
            "members_by_day": sorted(members_eval, key=lambda z: -(z["day_pct"] if z["day_pct"] is not None else -999)),
            "members_by_five": sorted(members_eval, key=lambda z: -(z["five_pct"] if z["five_pct"] is not None else -999)),
            "sources": g.get("sources", []),
        })

    # 1. 三線達標家數榜（家數相同並列，顯示至第 5 名含並列）
    ma_sorted = sorted(rows_summary, key=lambda x: (-x["above_count"], -x["above_ratio"], -x["day_avg"]))
    board_ma = []
    rank = 0
    prev_cnt = None
    for idx, item in enumerate(ma_sorted, 1):
        if item["above_count"] != prev_cnt:
            rank = idx
            prev_cnt = item["above_count"]
        if rank > 5:
            break
        board_ma.append({**item, "rank": rank})

    # 2. 單日漲跌前 5 名
    day_sorted = sorted(rows_summary, key=lambda x: -x["day_avg"])[:5]
    board_day = [{**item, "rank": i + 1} for i, item in enumerate(day_sorted)]

    # 3. 近五日漲跌前 5 名
    five_sorted = sorted(rows_summary, key=lambda x: -x["five_avg"])[:5]
    board_five = [{**item, "rank": i + 1} for i, item in enumerate(five_sorted)]

    return {
        "total_groups": len(groups_51),
        "board_ma": board_ma,
        "board_day": board_day,
        "board_five": board_five,
    }


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="抓取台美股盤前市場數據並重算均線與集團排行")
    parser.add_argument("--offline", action="store_true", help="離線模式：跳過外部網路請求，直接以既有快取重建 snapshot")
    args = parser.parse_args()

    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    now_tw = datetime.now(TZ_TW)
    status: Dict[str, Any] = {"run_at_taipei": now_tw.isoformat(), "offline": args.offline}

    prev_snap = cache["last_market_snapshot"]
    tw_trade_date = cache["last_trade_date"]
    taiex_info = None
    twse_quotes: Dict[str, Dict[str, Any]] = {}
    tpex_quotes: Dict[str, Dict[str, Any]] = {}
    tpex_idx = None
    twse_t86: Dict[str, Dict[str, int]] = {}
    tpex_insti: Dict[str, Dict[str, int]] = {}
    bfi82u = None
    margin = None
    attention_set: set[str] = set()
    disposal_map: Dict[str, Tuple[str, str]] = {}
    pbr_map: Dict[str, float] = {}
    rev_map: Dict[str, Dict[str, Any]] = {}
    daytrade_raw: Dict[str, Any] = {"market_stats": {}, "by_code": {}, "top8_all": [], "top20_twse": []}
    news_feed: List[Dict[str, str]] = []

    if not args.offline:
        dates = candidate_tw_dates(now_tw)
        taiex_info = fetch_twse_taiex(dates, status)
        twse_d, twse_quotes = fetch_twse_daily_quotes(dates, status)
        tpex_d, tpex_quotes, tpex_idx = fetch_tpex_daily_quotes(dates, status)
        if twse_d:
            tw_trade_date = twse_d
        elif tpex_d:
            tw_trade_date = tpex_d

        # 僅在取到有效台股收盤日時補抓當日籌碼、融資、注意處置、PBR 與月營收
        if twse_quotes or tpex_quotes:
            time.sleep(0.5)
            twse_t86 = fetch_twse_t86(tw_trade_date, status)
            tpex_insti = fetch_tpex_insti(tw_trade_date, status)
            bfi82u = fetch_twse_bfi82u(tw_trade_date, status)
            margin = fetch_twse_margin(tw_trade_date, status)
            attention_set, disposal_map = fetch_alerts_and_disposal(tw_trade_date, status)
            pbr_map, rev_map = fetch_pbr_and_revenue(tw_trade_date, status)
            daytrade_raw = fetch_day_trading(tw_trade_date, twse_quotes, tpex_quotes, status)

        futures = fetch_taifex_and_histock_futures(prev_snap["futures"], status)
        us_sessions, us_indices, cross_assets, usd_twd, us_trade_date = fetch_us_batch_yfinance(
            seed["us_watchlist"]["tickers"],
            seed["us_watchlist"]["baseline_sessions"],
            prev_snap["us_indices"],
            prev_snap["cross_assets"],
            status,
        )
        odds = fetch_prediction_markets(prev_snap.get("odds", []), status)
        news_feed = fetch_news_rss(status)
    else:
        futures = copy.deepcopy(prev_snap["futures"])
        us_sessions = copy.deepcopy(seed["us_watchlist"]["baseline_sessions"])
        us_indices = copy.deepcopy(prev_snap["us_indices"])
        cross_assets = copy.deepcopy(prev_snap["cross_assets"])
        usd_twd = prev_snap.get("usd_twd")
        us_trade_date = cache.get("last_us_trade_date", tw_trade_date)
        odds = copy.deepcopy(prev_snap.get("odds", []))

    # 合併上市 + 上櫃行情與法人
    all_quotes = {**tpex_quotes, **twse_quotes}
    all_insti = {**tpex_insti, **twse_t86}

    # 判斷是否為新交易日（決定是否將新收盤推進 20 日滾動視窗）
    is_new_tw_day = (tw_trade_date > cache["last_trade_date"]) and bool(all_quotes)
    taiex_20d = list(cache["taiex_20d"])
    trade_dates_20d = list(cache["trade_dates_20d"])
    stock_trends = {k: list(v) for k, v in cache["stock_trends"].items()}
    insti_5d = copy.deepcopy(cache["insti_5d"])

    if is_new_tw_day:
        trade_dates_20d = (trade_dates_20d + [tw_trade_date])[-20:]
        if taiex_info and taiex_info.get("close") is not None:
            taiex_20d = (taiex_20d + [float(taiex_info["close"])])[-20:]
        for code, tr in stock_trends.items():
            q = all_quotes.get(code)
            if q and q.get("close") is not None:
                stock_trends[code] = (tr + [float(q["close"])])[-20:]
        for code, rec in insti_5d.items():
            ins = all_insti.get(code)
            if ins is not None:
                rows = [r for r in rec.get("daily_rows", []) if r.get("date") != tw_trade_date]
                rows.append({"date": tw_trade_date, **ins})
                rec["daily_rows"] = rows[-5:]
        cache["last_trade_date"] = tw_trade_date
        cache["trade_dates_20d"] = trade_dates_20d
        cache["taiex_20d"] = taiex_20d
        cache["stock_trends"] = stock_trends
        cache["insti_5d"] = insti_5d

    # 重算大盤三線與門檻
    taiex_calc = compute_taiex_thresholds(taiex_20d)

    # 重組 304 檔個股完整資料（100% 相容 window.lab1210.stocks）
    rebuilt_stocks: List[Dict[str, Any]] = []
    for base in seed["stocks_master"]:
        s = copy.deepcopy(base)
        code = s["code"]
        market = s["market"]
        q = all_quotes.get(code)
        tr = stock_trends.get(code, [])

        # 收盤與漲跌
        if q and q.get("close") is not None:
            s["close"] = q["close"]
            s["open"] = q.get("open")
            s["high"] = q.get("high")
            s["low"] = q.get("low")
            s["volLots"] = q.get("volLots")
            s["changePct"] = q.get("changePct")
            prev_c = q.get("prevClose")
        else:
            s["close"] = tr[-1] if tr else s.get("baseline_close")
            s["changePct"] = s.get("baseline_changePct")
            prev_c = tr[-2] if len(tr) >= 2 else None

        s.pop("baseline_close", None)
        s.pop("baseline_changePct", None)

        # 漲停判定與次日漲停價
        if s["close"] is not None and market != "興櫃":
            s["nextLimit"] = floor_valid_tw_tick(s["close"] * 1.10)
            if prev_c and prev_c > 0:
                today_limit = floor_valid_tw_tick(prev_c * 1.10)
                s["limitUp"] = s["close"] >= (today_limit - 1e-6)
            else:
                s["limitUp"] = bool(s.get("changePct") is not None and s["changePct"] >= 9.85)
        else:
            s["nextLimit"] = None
            s["limitUp"] = False

        # 均線與三線判定
        s["trend"] = tr[-20:] if tr else []
        s.update(compute_stock_ma_metrics(s["close"], s["trend"], market))

        # PBR 與月營收更新
        if code in pbr_map:
            s["pbr"] = pbr_map[code]
            s["pbrBase"] = s["close"]
        if code in rev_map:
            rv = rev_map[code]
            s["revenue"] = rv["revenue"]
            if rv.get("mom") is not None:
                s["mom"] = rv["mom"]
            if rv.get("yoy") is not None:
                s["yoy"] = rv["yoy"]
            if rv.get("revenueYearMonth"):
                s["revenueYearMonth"] = rv["revenueYearMonth"]

        # 三大法人單日與近五日
        ins_rec = insti_5d.get(code, {})
        daily_rows = ins_rec.get("daily_rows", [])
        if code in all_insti:
            d_ins = all_insti[code]
            s["foreignLots"] = d_ins["foreign"]
            s["trustLots"] = d_ins["trust"]
            s["dealerLots"] = d_ins["dealer"]
            s["totalLots"] = d_ins["total"]
        elif daily_rows:
            last_r = daily_rows[-1]
            s["foreignLots"] = last_r["foreign"]
            s["trustLots"] = last_r["trust"]
            s["dealerLots"] = last_r["dealer"]
            s["totalLots"] = last_r["total"]
        else:
            s["foreignLots"] = s["trustLots"] = s["dealerLots"] = s["totalLots"] = None

        if len(daily_rows) >= 5:
            s["foreignFive"] = sum(r["foreign"] for r in daily_rows[-5:])
            s["trustFive"] = sum(r["trust"] for r in daily_rows[-5:])
            s["dealerFive"] = sum(r["dealer"] for r in daily_rows[-5:])
            s["totalFive"] = sum(r["total"] for r in daily_rows[-5:])
        else:
            bf = ins_rec.get("baseline_five", {})
            s["foreignFive"] = bf.get("foreign")
            s["trustFive"] = bf.get("trust")
            s["dealerFive"] = bf.get("dealer")
            s["totalFive"] = bf.get("total")

        # 注意與處置
        if not args.offline and (status.get("twse_notice", {}).get("ok") or status.get("tpex_attention", {}).get("ok")):
            s["attention"] = code in attention_set
        else:
            s["attention"] = bool(s.get("attention", False))

        if not args.offline and (status.get("twse_punish", {}).get("ok") or status.get("tpex_disposal", {}).get("ok")):
            if code in disposal_map:
                s["disposition"] = True
                s["dispositionStart"], s["dispositionEnd"] = disposal_map[code]
            else:
                s["disposition"] = False
                s["dispositionStart"] = None
                s["dispositionEnd"] = None
        else:
            s["disposition"] = bool(s.get("disposition", False))

        rebuilt_stocks.append(s)

    # 重建額外報價股（如 CES 補充報價：智易 3596、中磊 5388，不計入 304 檔選股統計）
    quote_only_stocks: List[Dict[str, Any]] = []
    for extra in seed.get("ces_2027", {}).get("extra_stocks", []):
        ex = copy.deepcopy(extra)
        code = ex["code"]
        market = ex["market"]
        q = all_quotes.get(code)
        tr = stock_trends.get(code, [])
        if q and q.get("close") is not None:
            ex["close"] = q["close"]
            ex["changePct"] = q.get("changePct")
        else:
            ex["close"] = tr[-1] if tr else ex.get("baseline_close")
            if len(tr) >= 2 and tr[-2]:
                ex["changePct"] = round(((tr[-1] - tr[-2]) / tr[-2]) * 100.0, 2)
            else:
                ex["changePct"] = ex.get("baseline_changePct")
        ex.pop("baseline_close", None)
        ex.pop("baseline_changePct", None)
        ex["trend"] = tr[-20:] if tr else []
        ex.update(compute_stock_ma_metrics(ex["close"], ex["trend"], market))
        quote_only_stocks.append(ex)

    # 重建 26 組美股題材報價（供 selector.js renderRank 與 quoteGroup 使用）
    rebuilt_groups = []
    for g in seed["groups"]:
        g_out = copy.deepcopy(g)
        qs = []
        ah_qs = []
        for tk in g.get("tickers", []):
            sess = us_sessions.get(tk)
            if not sess or sess.get("c") is None or sess.get("pct") is None:
                continue
            qs.append([tk, sess["pct"], sess["c"]])
            ah = sess.get("ah")
            if isinstance(ah, list) and len(ah) >= 3:
                ah_qs.append([tk, ah[1], ah[0], ah[2]])
        g_out["quotes"] = qs
        g_out["closingQuotes"] = qs
        g_out["afterQuotes"] = ah_qs
        rebuilt_groups.append(g_out)

    # 統計 stats
    stats = {
        "n": len(rebuilt_stocks),
        "prices": sum(1 for s in rebuilt_stocks if s.get("close") is not None),
        "ma": sum(1 for s in rebuilt_stocks if s.get("above") is not None),
        "above": sum(1 for s in rebuilt_stocks if s.get("above") is True),
        "limit": sum(1 for s in rebuilt_stocks if s.get("limitUp") is True),
        "buy": sum(1 for s in rebuilt_stocks if s.get("totalLots") is not None),
        "five": sum(1 for s in rebuilt_stocks if s.get("totalFive") is not None),
        "attention": sum(1 for s in rebuilt_stocks if s.get("attention") is True),
        "disposition": sum(1 for s in rebuilt_stocks if s.get("disposition") is True),
        "near5": sum(1 for s in rebuilt_stocks if s.get("near5") is True),
        "near10": sum(1 for s in rebuilt_stocks if s.get("near10") is True),
        "us": len(seed["us_watchlist"]["baseline_usInfo"]),
        "after": sum(1 for v in us_sessions.values() if isinstance(v.get("ah"), list) and len(v["ah"]) >= 2),
    }

    # 重算 51 集團三榜
    groups_51_ranked = compute_taiwan_groups_51(seed["taiwan_groups_51"], stock_trends, all_quotes)

    # 重算強勢股三榜、當沖三榜、隔日沖底稿與 activity28
    taiex_chg_pct_eff = (
        taiex_info["change_pct"]
        if (taiex_info and taiex_info.get("change_pct") is not None)
        else prev_snap["taiex_change_pct"]
    )
    if not args.offline:
        prev_ov = cache.get("prev_overnight") or {}
        overnight_out = fetch_overnight_brokers(
            tw_trade_date,
            rebuilt_stocks,
            prev_ov.get("limit_buys", []),
            prev_ov.get("date", ""),
            seed["evergreen_topics"].get("overnight_baseline", {}),
            status,
        )
        # 儲存今日大額隔日沖買超供下一個交易日 T+1 轉賣驗證
        if overnight_out.get("live") and overnight_out.get("limit_buys"):
            if prev_ov.get("date") != tw_trade_date:
                cache["prev_overnight"] = {
                    "date": tw_trade_date,
                    "limit_buys": overnight_out["limit_buys"][:10],
                }
    else:
        overnight_out = copy.deepcopy(seed["evergreen_topics"].get("overnight_baseline", {}))
        status["overnight_brokers"] = {"ok": True, "mode": "offline_baseline"}
    strength_out, daytrade_out, activity28 = compute_strength_and_activity(
        rebuilt_stocks, taiex_chg_pct_eff, daytrade_raw, overnight_out
    )

    # 整理當日市場總覽摘要
    tsmc = next((s for s in rebuilt_stocks if s["code"] == "2330"), {})
    market_summary = {
        "report_date": now_tw.strftime("%Y-%m-%d") if not args.offline else seed["baseline_report_date"],
        "report_updated_taipei": now_tw.strftime("%H:%M") if not args.offline else "06:04",
        "tw_trade_date": tw_trade_date,
        "tw_trade_day_md": iso_to_md(tw_trade_date),
        "us_trade_date": us_trade_date or cache.get("last_us_trade_date", tw_trade_date),
        "us_trade_day_md": iso_to_md(us_trade_date or cache.get("last_us_trade_date", tw_trade_date)),
        "trend_range_label": f"{iso_to_md(trade_dates_20d[0])} 至 {iso_to_md(trade_dates_20d[-1])}",
        "five_day_range_label": f"{iso_to_md(trade_dates_20d[-5])} 至 {iso_to_md(trade_dates_20d[-1])}" if len(trade_dates_20d) >= 5 else "近五日",
        "taiex_close": (taiex_info["close"] if taiex_info and taiex_info.get("close") else taiex_20d[-1]),
        "taiex_change": (taiex_info["change"] if taiex_info and taiex_info.get("change") is not None else prev_snap["taiex_change"]),
        "taiex_change_pct": (taiex_info["change_pct"] if taiex_info and taiex_info.get("change_pct") is not None else prev_snap["taiex_change_pct"]),
        "taiex_low": (taiex_info["low"] if taiex_info and taiex_info.get("low") is not None else prev_snap["taiex_low"]),
        "taiex_calc": taiex_calc,
        "tpex_close": (tpex_idx["close"] if tpex_idx and tpex_idx.get("close") else prev_snap["tpex_close"]),
        "tpex_change_pct": (tpex_idx["change_pct"] if tpex_idx and tpex_idx.get("change_pct") is not None else prev_snap["tpex_change_pct"]),
        "tsmc_close": tsmc.get("close", prev_snap["tsmc_close"]),
        "tsmc_change": (all_quotes.get("2330", {}).get("change") if "2330" in all_quotes else prev_snap["tsmc_change"]),
        "tsmc_change_pct": tsmc.get("changePct", prev_snap["tsmc_change_pct"]),
        "tsmc_low": tsmc.get("low", prev_snap["tsmc_low"]),
        "usd_twd": usd_twd if usd_twd is not None else prev_snap["usd_twd"],
        "usd_twd_note": prev_snap["usd_twd_note"] if usd_twd is None else "最新即期匯率參考",
        "futures": futures,
        "insti_totals_billion": bfi82u if bfi82u else prev_snap["insti_totals_billion"],
        "margin": {
            **prev_snap["margin"],
            **(margin or {}),
        },
        "us_indices": us_indices,
        "cross_assets": cross_assets,
        "odds": odds,
    }

    # 回寫更新後的快取
    cache["last_us_trade_date"] = market_summary["us_trade_date"]
    cache["last_market_snapshot"] = {
        k: market_summary[k]
        for k in (
            "taiex_close", "taiex_change", "taiex_change_pct", "taiex_low",
            "tpex_close", "tpex_change_pct", "tsmc_close", "tsmc_change", "tsmc_change_pct", "tsmc_low",
            "usd_twd", "usd_twd_note", "futures", "insti_totals_billion", "margin",
            "us_indices", "cross_assets", "odds",
        )
    }
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    snapshot = {
        "schema_version": "1.0",
        "fetch_status": status,
        "market_summary": market_summary,
        "taiex_20d": taiex_20d,
        "trade_dates_20d": trade_dates_20d,
        "stats": stats,
        "stocks": rebuilt_stocks,
        "quote_only": quote_only_stocks,
        "groups": rebuilt_groups,
        "sessions": us_sessions,
        "taiwan_groups_51_ranked": groups_51_ranked,
        "strength": strength_out,
        "daytrade": daytrade_out,
        "overnight": overnight_out,
        "activity28": activity28,
        "news_feed": news_feed,
    }
    SNAPSHOT_PATH.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {SNAPSHOT_PATH} ({SNAPSHOT_PATH.stat().st_size:,} bytes)")
    print(f"  TW trade date: {tw_trade_date} | US trade date: {market_summary['us_trade_date']}")
    print(f"  Stats: {stats}")
    print(f"  TAIEX thresholds: {taiex_calc['thresholds']}")
    print(f"  News RSS fetched: {len(news_feed)}")


if __name__ == "__main__":
    main()
