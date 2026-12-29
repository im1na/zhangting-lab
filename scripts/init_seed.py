#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一次性初始化腳本：
從本機備份的 full_archive.json、site_assets/market1224.js（及可選的 group_radar_data.js）
拆出兩個供每日排程使用的資料檔：
  1. data/seed_master.json    — 靜態基準底稿（304 檔股池、27 題材、134 檔美股、51 集團、中長線專題底稿）
  2. data/history_cache.json  — 近 20 日滾動收盤快取（大盤 + 304 檔 + 集團成員）與近 5 日法人籌碼滾動快取
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_PATH = ROOT / "full_archive.json"
MARKET_JS_PATH = ROOT / "site_assets" / "market1224.js"
GROUP_JS_PATH = ROOT / "site_assets" / "group_radar_data.js"
DATA_DIR = ROOT / "data"
SEED_PATH = DATA_DIR / "seed_master.json"
CACHE_PATH = DATA_DIR / "history_cache.json"

# 2026-11-26 至 2026-12-23 之 20 個台股交易日（依原站圖表 11/26 至 12/23 標註）
INITIAL_20D_DATES = [
    "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02",
    "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09",
    "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16",
    "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23",
]

# 保留在 seed_master.json 的靜態/低頻欄位（其餘每日行情欄位由 fetch_market_data.py 重算）
STATIC_STOCK_FIELDS = [
    "code", "name", "market", "groups", "roles", "roleSources", "business",
    "segments", "secondarySegments", "aliases", "observation", "nvBasis",
    "robotStage", "robotRole", "robotOrder", "eyewearStage", "opticArea",
    "standalone", "sourceNotes", "flowLink", "priceURL", "pbrURL",
    "revenueSource", "highSource", "epsSource", "listedDate", "maNote",
    # 低頻基本面基準值（月營收/季報 EPS/PBR，若當日 API 暫缺時回退使用）
    "eps", "epsH1", "staticNew", "epsDirect", "monthlyEPS",
    "revenue", "revenueHigh", "revenueYearMonth", "revenueBasis", "revenueAnnounced", "mom", "yoy",
    "pbr", "pbrTime", "pbrBase", "lastTraded",
    "attention", "disposition", "dispositionStart", "dispositionEnd",
]


def load_market_js() -> Dict[str, Any]:
    txt = MARKET_JS_PATH.read_text(encoding="utf-8")
    m = re.match(r"^\s*window\.lab1210\s*=\s*", txt)
    if not m:
        raise ValueError("無法解析 site_assets/market1224.js 的 window.lab1210")
    payload = txt[m.end():].strip().rstrip(";")
    return json.loads(payload)


def load_group_radar_db() -> List[Dict[str, Any]]:
    if not GROUP_JS_PATH.exists():
        return []
    txt = GROUP_JS_PATH.read_text(encoding="utf-8")
    m = re.match(r"^\s*const\s+DB\s*=\s*", txt)
    if not m:
        return []
    payload = txt[m.end():].strip().rstrip(";")
    return json.loads(payload)


def find_section(archive: Dict[str, Any], sec_id: str) -> Dict[str, Any]:
    for s in archive.get("sections", []):
        if s.get("id") == sec_id:
            return s
    return {}


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    lab = load_market_js()
    group_db = load_group_radar_db()

    # 1. 拆出 304 檔靜態底稿
    stocks_master: List[Dict[str, Any]] = []
    for s in lab["stocks"]:
        rec = {k: s[k] for k in STATIC_STOCK_FIELDS if k in s}
        # 保留最後已知收盤與漲跌作為休市備援
        rec["baseline_close"] = s.get("close")
        rec["baseline_changePct"] = s.get("changePct")
        stocks_master.append(rec)

    # 2. 拆出 26 組美股題材底稿
    groups_master = [
        {
            "id": g["id"],
            "name": g["name"],
            "description": g.get("description", ""),
            "tickers": g.get("tickers", []),
            "benchmark": g.get("benchmark"),
            "segments": g.get("segments"),
        }
        for g in lab["groups"]
    ]

    # 3. 拆出 51 組台股集團成員與依據（並記錄額外成員歷史收盤供快取）
    taiwan_groups_51: List[Dict[str, Any]] = []
    extra_group_trends: Dict[str, List[float]] = {}
    research_codes = {s["code"] for s in lab["stocks"]}

    if group_db:
        for g in group_db:
            members = []
            for row in g.get("rows", []):
                code = str(row["code"]).strip()
                members.append({
                    "code": code,
                    "name": row.get("name", ""),
                    "market": row.get("market", "上市"),
                    "sector": row.get("sector", ""),
                    "rel": row.get("rel", ""),
                })
                # group_radar_data.js 的 prices 為最新在前（降冪），轉成由舊到新存進快取
                prices = row.get("prices")
                if code not in research_codes and isinstance(prices, list) and len(prices) >= 5:
                    valid_p = [float(x) for x in reversed(prices) if isinstance(x, (int, float))]
                    if valid_p:
                        extra_group_trends[code] = valid_p[-20:]
            taiwan_groups_51.append({
                "id": g.get("id"),
                "name": g["name"],
                "industry": g.get("industry", ""),
                "desc": g.get("desc", ""),
                "sources": [{"label": src[0], "href": src[1]} for src in g.get("src", []) if len(src) == 2],
                "members": members,
            })

    # 4. 拆出收盤八檔固定清單（美股代號 -> 顯示名稱與對應台股題材）
    eight_watchlist = [
        {"ticker": "NVDA", "name": "輝達", "theme_id": "nvidia", "theme_label": "輝達晶片"},
        {"ticker": "AVGO", "name": "博通", "theme_id": "asic", "theme_label": "ASIC 客製晶片"},
        {"ticker": "TSM", "name": "台積電 ADR", "theme_id": "foundry", "theme_label": "晶圓代工"},
        {"ticker": "MU", "name": "美光", "theme_id": "memory", "theme_label": "記憶體 DRAM"},
        {"ticker": "ANT", "name": "Anthropic", "theme_id": "cloud", "theme_label": "AI 雲端運算"},
        {"ticker": "SPCX", "name": "SpaceX", "theme_id": "leo", "theme_label": "低軌衛星"},
        {"ticker": "AMD", "name": "超微", "theme_id": "ai-server", "theme_label": "AI 伺服器"},
        {"ticker": "SNDK", "name": "SanDisk", "theme_id": "storage", "theme_label": "NAND／SSD"},
    ]

    # 5. 拆出中長線專題底稿（避免每日無新進展時浪費 Gemini 額度）
    sec_ant = find_section(archive, "ant")
    sec_sat = find_section(archive, "satellite")
    sec_huang = find_section(archive, "huang")
    sec_law = find_section(archive, "chip-law")
    sec_yearend = find_section(archive, "yearend")
    sec_themes27 = find_section(archive, "themes27")
    sec_odds = find_section(archive, "odds")
    sec_events = find_section(archive, "events")
    sec_policy = find_section(archive, "policy")
    sec_market = find_section(archive, "market")
    sec_world = find_section(archive, "world")

    evergreen_topics = {
        "ant": {
            "eyebrow": sec_ant.get("eyebrow", "ANTHROPIC"),
            "heading": sec_ant.get("heading", ""),
            "verbatim_lines": sec_ant.get("structured_content", {}).get("lines", []),
            "links": sec_ant.get("links", []),
        },
        "satellite": {
            "eyebrow": sec_sat.get("eyebrow", "SPACEX"),
            "heading": sec_sat.get("heading", ""),
            "verbatim_lines": sec_sat.get("structured_content", {}).get("lines", []),
            "links": [l for l in sec_sat.get("links", []) if l.get("is_external")],
        },
        "huang": {
            "supply_chain_rows": sec_huang.get("structured_content", {}).get("supply_chain_rows", []),
        },
        "chip_law": {
            "eyebrow": sec_law.get("eyebrow", "CHIP POLICY"),
            "heading": sec_law.get("heading", ""),
            "verbatim_lines": sec_law.get("structured_content", {}).get("lines", []),
            "links": [l for l in sec_law.get("links", []) if l.get("is_external")],
            "chip_policy": lab.get("chipPolicy", {}),
        },
        "yearend": {
            "eyebrow": sec_yearend.get("eyebrow", "2027 OUTLOOK"),
            "heading": sec_yearend.get("heading", ""),
            "institution_calls": sec_yearend.get("structured_content", {}).get("institution_calls", []),
        },
        "themes27": {
            "items": sec_themes27.get("structured_content", {}).get("themes_2027", []),
        },
        "odds_baseline": {
            "eyebrow": sec_odds.get("eyebrow", "PREDICTION MARKETS"),
            "heading": sec_odds.get("heading", ""),
            "contracts": sec_odds.get("structured_content", {}).get("prediction_contracts", []),
            "macro_cards": sec_odds.get("structured_content", {}).get("macro_extra_cards", []),
        },
        "events_baseline": {
            "eyebrow": sec_events.get("eyebrow", "TWSE"),
            "calendar_days": sec_events.get("structured_content", {}).get("calendar_days", []),
        },
        "policy_baseline": {
            "stories": sec_policy.get("structured_content", {}).get("stories", []),
        },
        "stories_baseline": lab.get("stories", []),
        "week_baseline": lab.get("week", {}),
        "scenario_baseline": sec_market.get("structured_content", {}).get("scenario_observations", []),
        "world_extra_baseline": sec_world.get("structured_content", {}).get("extra_oil_and_vix", []),
    }

    seed_master = {
        "schema_version": "1.0",
        "source_url": archive["metadata"]["target_url"],
        "baseline_trade_date": "2026-12-23",
        "baseline_report_date": "2026-12-24",
        "marketLinks": lab.get("marketLinks", {}),
        "method": lab.get("method", {}),
        "opticSectors": lab.get("opticSectors", []),
        "nvidiaSegments": lab.get("nvidiaSegments", []),
        "groups": groups_master,
        "stocks_master": stocks_master,
        "us_watchlist": {
            "tickers": sorted(lab.get("sessions", {}).keys()),
            "eight_showcase": eight_watchlist,
            "directPeers": lab.get("directPeers", {}),
            "groupPeers": lab.get("groupPeers", {}),
            "pairs": lab.get("pairs", []),
            "baseline_sessions": lab.get("sessions", {}),
            "baseline_usInfo": lab.get("usInfo", {}),
        },
        "taiwan_groups_51": taiwan_groups_51,
        "evergreen_topics": evergreen_topics,
    }

    # 6. 建立滾動歷史快取 data/history_cache.json
    stock_trends: Dict[str, List[float]] = {}
    insti_5d: Dict[str, Dict[str, Any]] = {}

    for s in lab["stocks"]:
        code = s["code"]
        trend = s.get("trend")
        if isinstance(trend, list) and trend:
            stock_trends[code] = [float(x) for x in trend if isinstance(x, (int, float))][-20:]
        elif isinstance(s.get("close"), (int, float)):
            stock_trends[code] = [float(s["close"])]

        # 保存既有單日與近五日法人基準；後續每日會以 daily_rows 累積至 5 筆並滾動
        has_lots = any(isinstance(s.get(k), (int, float)) for k in ("foreignLots", "trustLots", "dealerLots", "totalLots"))
        insti_5d[code] = {
            "daily_rows": (
                [{
                    "date": "2026-12-23",
                    "foreign": s.get("foreignLots", 0) or 0,
                    "trust": s.get("trustLots", 0) or 0,
                    "dealer": s.get("dealerLots", 0) or 0,
                    "total": s.get("totalLots", 0) or 0,
                }] if has_lots else []
            ),
            "baseline_five": {
                "foreign": s.get("foreignFive"),
                "trust": s.get("trustFive"),
                "dealer": s.get("dealerFive"),
                "total": s.get("totalFive"),
            },
        }

    # 加入 51 集團中不在 304 檔內的成員收盤歷史，讓每日可一次重算全部 51 集團
    for code, prices in extra_group_trends.items():
        if code not in stock_trends:
            stock_trends[code] = prices

    history_cache = {
        "schema_version": "1.0",
        "last_trade_date": "2026-12-23",
        "last_us_trade_date": "2026-12-23",
        "trade_dates_20d": INITIAL_20D_DATES,
        "taiex_20d": [float(x) for x in lab["taiex"]],
        "stock_trends": stock_trends,
        "insti_5d": insti_5d,
        "last_market_snapshot": {
            "taiex_close": 37271.13,
            "taiex_change": -1396.36,
            "taiex_change_pct": -3.61,
            "taiex_low": 37263.14,
            "tpex_close": 289.94,
            "tpex_change_pct": -4.63,
            "tsmc_close": 2065.0,
            "tsmc_change": -80.0,
            "tsmc_change_pct": -3.73,
            "tsmc_low": 2060.0,
            "usd_twd": 33.096,
            "usd_twd_note": "兌 1 美元升 2.4 分",
            "futures": {
                "contract": "1 月合約",
                "night_close": 38162,
                "night_change": 798,
                "night_change_pct": 2.14,
                "day_close": 37391,
                "day_settlement": 37364,
                "timestamp": "12/24 05:00",
            },
            "insti_totals_billion": {
                "total": -49.49,
                "foreign": 104.37,
                "trust": -95.12,
                "dealer": -58.75,
            },
            "margin": {
                "balance_billion": 4202.30,
                "prev_balance_billion": 4243.33,
                "change_billion": -41.03,
                "foreign_futures_net_oi": -98603,
                "foreign_futures_oi_change": 6563,
            },
            "us_indices": {
                "^SOX": {"name": "費城半導體", "close": 9831.27, "change": 168.63, "change_pct": 1.75},
                "^IXIC": {"name": "那斯達克", "close": 25028.96, "change": 282.98, "change_pct": 1.14},
                "^GSPC": {"name": "標普 500", "close": 7378.44, "change": 60.37, "change_pct": 0.82},
                "^DJI": {"name": "道瓊工業", "close": 50106.46, "change": 325.23, "change_pct": 0.65},
            },
            "cross_assets": {
                "CL=F": {"name": "西德州原油", "close": 81.29, "change_pct": -3.62},
                "BZ=F": {"name": "布蘭特期油", "close": 90.65, "change_pct": -3.46},
                "^VIX": {"name": "VIX 波動率", "close": None, "change_pct": -9.63},
            },
            "odds": evergreen_topics["odds_baseline"]["contracts"],
        },
    }

    SEED_PATH.write_text(json.dumps(seed_master, ensure_ascii=False, indent=2), encoding="utf-8")
    CACHE_PATH.write_text(json.dumps(history_cache, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Wrote {SEED_PATH} ({SEED_PATH.stat().st_size:,} bytes)")
    print(f"  - stocks_master: {len(stocks_master)}")
    print(f"  - groups: {len(groups_master)} (+ dynamic nvidia = 27)")
    print(f"  - us_watchlist tickers: {len(seed_master['us_watchlist']['tickers'])}")
    print(f"  - taiwan_groups_51: {len(taiwan_groups_51)}")
    print(f"Wrote {CACHE_PATH} ({CACHE_PATH.stat().st_size:,} bytes)")
    print(f"  - taiex_20d: {len(history_cache['taiex_20d'])}")
    print(f"  - stock_trends: {len(stock_trends)} (304 research + {len(extra_group_trends)} extra group members)")


if __name__ == "__main__":
    main()
