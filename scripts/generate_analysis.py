#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 盤前研究分析腳本：
  - 使用新版 google-genai SDK（預設模型 gemini-2.5-flash）
  - 透過環境變數 GEMINI_API_KEY（本機自動載入 .env）呼叫 JSON Structured Output
  - 產出：盤前懸念主標／導語、開盤後看三件事、最多 10 則個股新聞卡片、台股行事曆與台灣政策摘要
  - 節省額度機制：中長線專題（Anthropic / SpaceX / 晶片管制 / 2027 展望）僅於當日有重大新進展時更新，否則沿用 seed_master.json
  - 合併純數據（data/raw_daily_snapshot.json）與 AI 分析，輸出 data/latest_report.json
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

try:
    from pydantic import BaseModel, Field
except ImportError:  # pragma: no cover
    BaseModel = None
    Field = None

try:
    from google import genai
    from google.genai import types
except ImportError:  # pragma: no cover
    genai = None
    types = None

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SEED_PATH = DATA_DIR / "seed_master.json"
SNAPSHOT_PATH = DATA_DIR / "raw_daily_snapshot.json"
REPORT_PATH = DATA_DIR / "latest_report.json"

DEFAULT_MODEL = "gemini-2.5-flash"
FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]

SYSTEM_INSTRUCTION = """你是「漲婷寶寶每日研究室」資深台股與美股盤前研究編輯。
請嚴格遵守以下研究紀律與寫作規範：
1. 全面使用繁體中文（台灣金融用語），語氣冷靜、客觀、克制，不喊盤、不做保證收益或買賣建議。
2. 嚴格防呆紀律：
   - 單月自結 EPS 或單月營收不可直接乘以 12 年化推估全年獲利。
   - 庫藏股公告必須提醒追蹤實際買回執行率與價格區間，不可直接視為利多保證。
   - 停牌、減資換股或興櫃缺連續 20 日收盤之個股不可判定站上三線。
   - 公司公告、媒體報導、券商預估與研究室觀察必須分開標示，不可混為一談。
3. 數據與連結零幻覺：
   - stories 中的 codes 只能填寫輸入「研究名單」內真實存在的 4 碼台股代號（可依產業鏈關聯配對，例如：輝達/AI伺服器→2317/2382/2376/6669、台積電/先進製程→2330/3711、記憶體→2408/2344/2337/8299、PCB/載板→3037/3189/8046/2368/2313/6274、散熱/電源→2308/2301/3017/3324、光通訊→3163/3363/4979、低軌衛星→3491/2313/6285 等）。
   - 新聞來源 url 必須嚴格取自輸入的 news_feed 實際網址，不可自行杜撰 URL。
   - stories 目標產出 6 至 10 則（不可過少），並盡量依新聞實情均衡區分「利多」、「利空」、「分歧」三種立場（例如：好消息但股價重挫或高基期、法說樂觀但法人賣超、漲價但成本承壓者，應標為「分歧」；獲利下修、出口限制、跌停或賣壓沉重者應標為「利空」）。
4. 額度節省原則：
   - 中長線專題（Anthropic、SpaceX、晶片出口管制、2027 法人展望）僅在今日 news_feed 明確出現重大新事件時才將 has_major_update 設為 true 並提供更新摘要；若無重大進展，設為 false 即可（系統會直接沿用既定底稿）。
"""


def build_response_schema():
    """建立 google-genai Structured Output 專用的精簡 Pydantic Schema（避免巢狀 max_length 觸發狀態數上限）。"""
    if BaseModel is None:
        return None

    class ScenarioItem(BaseModel):
        kind: Literal["fall", "flat", "rise"]
        label: str
        text: str

    class StoryItem(BaseModel):
        key: str
        sector: str
        tone: Literal["利多", "利空", "分歧"]
        title: str
        body: str
        up: str
        dn: str
        watch: str
        codes: List[str]
        label: str
        url: str
        topic: str = ""
        also: str = ""

    class PolicyStory(BaseModel):
        caption: str
        stamp: str
        stamp_tone: Literal["利多", "利空", "分歧"]
        title: str
        body: str
        source_label: str
        source_url: str

    class CalendarDayUpdate(BaseModel):
        date: str
        weekday: str
        status: Literal["開市", "休市"]
        title: str
        description: str

    class EvergreenUpdate(BaseModel):
        has_major_update: bool
        heading: str = ""
        summary: str = ""
        note: str = ""
        source_label: str = ""
        source_url: str = ""

    class WeekendCard(BaseModel):
        caption: str
        tone: Literal["利多", "利空", "分歧"]
        title: str
        body: str
        read: str
        source_label: str = ""
        source_url: str = ""

    class AnalystView(BaseModel):
        stance: str
        institution: str
        summary: str
        source_label: str = ""
        source_url: str = ""

    class InternationalCard(BaseModel):
        id: str
        meta: str
        type_label: str
        title: str
        lead: str
        bull: str
        bear: str
        watch: str
        codes: List[str] = Field(default_factory=list)
        source_label: str = ""
        source_url: str = ""

    class DailyAnalysisOutput(BaseModel):
        hero_sub_headline: str
        hero_intro_1: str
        hero_intro_2: str
        world_headline: str
        world_intro: str
        market_headline: str
        market_intro: str
        scenarios: List[ScenarioItem]
        stories: List[StoryItem]
        policy_has_update: bool
        policy_stories: List[PolicyStory] = Field(default_factory=list)
        events_has_update: bool
        calendar_days: List[CalendarDayUpdate] = Field(default_factory=list)
        weekend_has_update: bool = False
        weekend_cards: List[WeekendCard] = Field(default_factory=list)
        analysts_has_update: bool = False
        analysts_cards: List[AnalystView] = Field(default_factory=list)
        international_has_update: bool = False
        international_cards: List[InternationalCard] = Field(default_factory=list)
        ant_update: EvergreenUpdate
        spacex_update: EvergreenUpdate
        chip_law_update: EvergreenUpdate
        yearend_update: EvergreenUpdate

    return DailyAnalysisOutput


def build_prompt_payload(seed: Dict[str, Any], snap: Dict[str, Any]) -> str:
    """精簡打包當日數據與新聞餵給 Gemini，避免塞入過大 JSON 浪費 token。"""
    ms = snap["market_summary"]
    stocks = snap["stocks"]
    # 整理研究名單對照表（僅代號、名稱、收盤、漲跌、三線、法人）供模型核對
    stock_index = [
        f"{s['code']} {s['name']}({s.get('close')}/{s.get('changePct')}%/三線:{s.get('above')}/法人:{s.get('totalLots')})"
        for s in stocks
    ]
    # 挑選當日異動較大個股（漲停、漲跌前 15、法人買賣超前 10）作為背景脈絡
    movers_up = sorted([s for s in stocks if isinstance(s.get("changePct"), (int, float))], key=lambda x: -x["changePct"])[:12]
    movers_dn = sorted([s for s in stocks if isinstance(s.get("changePct"), (int, float))], key=lambda x: x["changePct"])[:12]

    eight_quotes = {
        item["ticker"]: {
            "name": item["name"],
            "session": snap["sessions"].get(item["ticker"]),
        }
        for item in seed["us_watchlist"]["eight_showcase"]
    }

    theme_ids = [g["id"] for g in seed["groups"]] + ["nvidia"]

    compact = {
        "report_date": ms["report_date"],
        "tw_trade_date": ms["tw_trade_date"],
        "us_trade_date": ms["us_trade_date"],
        "us_indices": ms["us_indices"],
        "cross_assets": ms["cross_assets"],
        "eight_us_stocks": eight_quotes,
        "taiwan_market": {
            "taiex_close": ms["taiex_close"],
            "taiex_change": ms["taiex_change"],
            "taiex_change_pct": ms["taiex_change_pct"],
            "taiex_low": ms["taiex_low"],
            "taiex_ma_and_thresholds": ms["taiex_calc"],
            "tpex_close": ms["tpex_close"],
            "tpex_change_pct": ms["tpex_change_pct"],
            "tsmc_close": ms["tsmc_close"],
            "tsmc_change_pct": ms["tsmc_change_pct"],
            "usd_twd": ms["usd_twd"],
            "futures": ms["futures"],
            "insti_totals_billion": ms["insti_totals_billion"],
            "margin": ms["margin"],
        },
        "stats": snap["stats"],
        "top_gainers": [{"code": s["code"], "name": s["name"], "pct": s["changePct"], "lots": s.get("totalLots")} for s in movers_up],
        "top_losers": [{"code": s["code"], "name": s["name"], "pct": s["changePct"], "lots": s.get("totalLots")} for s in movers_dn],
        "valid_theme_ids": theme_ids,
        "research_stock_codes_directory": stock_index,
        "news_feed": snap.get("news_feed", [])[:45],
    }
    return (
        "請根據以下最新盤前數據與財經新聞，產出今日漲婷寶寶每日研究室的結構化盤前分析 JSON。\n"
        "請盡可能從 news_feed 挑選 6 至 10 則對台股研究名單有影響的新聞（可將重要產業或美股供應鏈新聞合理對應到研究名單內的 1～4 檔代表股號），並依實情妥善標記「利多」、「利空」或「分歧」，每則均須使用 news_feed 的真實網址、絕不杜撰連結。\n\n"
        + json.dumps(compact, ensure_ascii=False)
    )


def sanitize_ai_stories(
    ai_stories: List[Dict[str, Any]],
    valid_codes: set[str],
    valid_themes: set[str],
    fallback_stories: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """過濾掉不在 304 檔名單的股號與無效網址，確保前端 daily.js 渲染絕不拋錯。"""
    cleaned = []
    seen_keys = set()
    for i, st in enumerate(ai_stories[:10]):
        codes = [c for c in st.get("codes", []) if c in valid_codes]
        if not codes:
            continue
        url = (st.get("url") or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        key = (st.get("key") or f"news{i+1}").strip()
        if key in seen_keys:
            key = f"{key}_{i+1}"
        seen_keys.add(key)
        topic = st.get("topic", "") if st.get("topic") in valid_themes else ""
        also = st.get("also", "") if st.get("also") in valid_themes else ""
        cleaned.append({
            "key": key,
            "sector": st.get("sector", ""),
            "tone": st.get("tone", "分歧"),
            "title": st.get("title", ""),
            "body": st.get("body", ""),
            "up": st.get("up", ""),
            "dn": st.get("dn", ""),
            "watch": st.get("watch", ""),
            "codes": codes,
            "label": st.get("label", "新聞來源"),
            "url": url,
            "topic": topic,
            "also": also,
            "moreLinks": [],
        })
    return cleaned if cleaned else fallback_stories


def build_fallback_analysis(seed: Dict[str, Any], snap: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """當無 API 金鑰、離線測試或呼叫失敗時，以真實最新數據 + 靜態底稿組裝安全輸出。"""
    ms = snap["market_summary"]
    eg = seed["evergreen_topics"]
    nvda = snap["sessions"].get("NVDA", {})
    tsm = snap["sessions"].get("TSM", {})
    fut = ms["futures"]
    th = ms["taiex_calc"]["thresholds"]
    ma10_min = th.get("ma10_min_close") or 0

    nv_pct = nvda.get("pct", 0)
    tsm_pct = tsm.get("pct", 0)
    fut_chg = fut.get("night_change", 0)
    fut_dir = "漲" if fut_chg >= 0 else "跌"

    return {
        "ai_generated": False,
        "ai_model": None,
        "ai_status": reason,
        "hero": {
            "sub_headline": "輝達反彈，載板跟得上嗎？" if ms["report_date"] == seed["baseline_report_date"] else f"{ms['tw_trade_day_md']} 盤後追蹤：現貨能站回十日線嗎？",
            "intro_1": f"輝達 {nv_pct:+.2f}%，台積電 ADR {tsm_pct:+.2f}%。",
            "intro_2": f"台指期夜盤{fut_dir} {abs(fut_chg)} 點，現貨站回十日線門檻為 {ma10_min:,} 點。",
        },
        "world": {
            "headline": f"費半 {ms['us_indices']['^SOX']['change_pct']:+.2f}%，那斯達克 {ms['us_indices']['^IXIC']['change_pct']:+.2f}%",
            "intro": (
                f"美東 {ms['us_trade_day_md']} 收盤，費城半導體收 {ms['us_indices']['^SOX']['close']:,.2f} 點、"
                f"標普 500 收 {ms['us_indices']['^GSPC']['close']:,.2f} 點。觀察台股權值與供應鏈族群能否同步跟上。"
            ),
            "extra_oil_and_vix": eg["world_extra_baseline"],
        },
        "market": {
            "headline": f"加權指數收 {ms['taiex_close']:,.2f} 點（{ms['taiex_change_pct']:+.2f}%）",
            "intro": (
                f"{snap['stats']['ma']} 檔可計算均線，其中 {snap['stats']['above']} 檔站上 5、10、20 日線。"
                f"尚未站上者中，{snap['stats']['near5']} 檔距三線在 5% 內，放寬到 10% 內共 {snap['stats']['near10']} 檔。"
            ),
            "scenarios": [
                {"kind": "fall", "label": "低點", "text": f"先看加權 {ms['taiex_low']:,.2f} 點與台積電 {ms['tsmc_low']:,.0f} 元。若兩者跌破前日低點，代表賣壓仍在。"},
                {"kind": "flat", "label": "回穩", "text": f"盤中先看十日線門檻 {ma10_min:,} 點能否守住，觀察權值與高檔族群能否翻紅。"},
                {"kind": "rise", "label": "擴散", "text": "若 AI 伺服器、電源、載板與光通訊同步轉強，且上漲家數增加，反彈範圍才算擴大。"},
            ],
        },
        "stories": eg["stories_baseline"],
        "policy": eg["policy_baseline"]["stories"],
        "events": eg["events_baseline"],
        "weekend": eg.get("weekend_baseline", {}),
        "analysts": eg.get("analysts_baseline", {}),
        "international": eg.get("international_baseline", {}),
        "evergreen": {
            "ant": eg["ant"],
            "satellite": eg["satellite"],
            "huang": eg["huang"],
            "chip_law": eg["chip_law"],
            "yearend": eg["yearend"],
            "themes27": eg["themes27"],
            "odds_macro_cards": eg["odds_baseline"]["macro_cards"],
        },
        "week": eg["week_baseline"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="透過 Gemini Structured Output 產出盤前研究分析")
    parser.add_argument("--model", default=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL))
    parser.add_argument("--fallback-only", action="store_true", help="不呼叫 Gemini API，直接使用數據與底稿合成 latest_report.json")
    args = parser.parse_args()

    if load_dotenv is not None:
        load_dotenv(ROOT / ".env")

    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    snap = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    analysis: Dict[str, Any]
    if args.fallback_only or not api_key or genai is None or BaseModel is None:
        reason = (
            "fallback-only flag enabled" if args.fallback_only
            else "GEMINI_API_KEY missing" if not api_key
            else "google-genai or pydantic not installed"
        )
        print(f"[generate_analysis] Using fallback baseline ({reason})")
        analysis = build_fallback_analysis(seed, snap, reason)
    else:
        try:
            client = genai.Client(api_key=api_key)
            schema_cls = build_response_schema()
            prompt_text = build_prompt_payload(seed, snap)

            # 依序嘗試指定模型與備援模型（因應 Google AI Studio 新舊金鑰可用模型差異）
            candidate_models = list(dict.fromkeys([args.model, *FALLBACK_MODELS]))
            resp = None
            used_model = args.model
            last_err = None
            for cand in candidate_models:
                try:
                    resp = client.models.generate_content(
                        model=cand,
                        contents=prompt_text,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_INSTRUCTION,
                            response_mime_type="application/json",
                            response_schema=schema_cls,
                            temperature=0.25,
                        ),
                    )
                    used_model = cand
                    break
                except Exception as m_exc:
                    last_err = m_exc
                    if "404" in str(m_exc) or "NOT_FOUND" in str(m_exc):
                        print(f"[generate_analysis] Model {cand} unavailable (404), trying next fallback...")
                        continue
                    raise
            if resp is None:
                raise RuntimeError(f"All candidate Gemini models failed: {last_err}")
            parsed = json.loads(resp.text)
            eg = copy.deepcopy(seed["evergreen_topics"])
            valid_codes = {s["code"] for s in snap["stocks"]}
            valid_themes = {g["id"] for g in seed["groups"]} | {"nvidia"}

            # 中長線專題：僅在模型判定有重大新進展時才覆寫，節省額度並保持品質穩定
            if parsed.get("ant_update", {}).get("has_major_update"):
                u = parsed["ant_update"]
                eg["ant"]["heading"] = u.get("heading") or eg["ant"]["heading"]
                eg["ant"]["verbatim_lines"] = [u.get("summary", ""), u.get("note", "")]
                if u.get("source_url"):
                    eg["ant"]["links"].insert(0, {"label": u.get("source_label") or "最新報導", "href": u["source_url"], "is_external": True})
            if parsed.get("spacex_update", {}).get("has_major_update"):
                u = parsed["spacex_update"]
                eg["satellite"]["heading"] = u.get("heading") or eg["satellite"]["heading"]
                eg["satellite"]["verbatim_lines"] = [u.get("summary", ""), u.get("note", "")]
                if u.get("source_url"):
                    eg["satellite"]["links"].insert(0, {"label": u.get("source_label") or "最新報導", "href": u["source_url"], "is_external": True})
            if parsed.get("chip_law_update", {}).get("has_major_update"):
                u = parsed["chip_law_update"]
                eg["chip_law"]["heading"] = u.get("heading") or eg["chip_law"]["heading"]
                eg["chip_law"]["verbatim_lines"] = [u.get("summary", ""), u.get("note", "")]
                if u.get("source_url"):
                    eg["chip_law"]["links"].insert(0, {"label": u.get("source_label") or "最新報導", "href": u["source_url"], "is_external": True})

            policy_out = eg["policy_baseline"]["stories"]
            if parsed.get("policy_has_update") and parsed.get("policy_stories"):
                policy_out = [
                    {
                        "caption": p["caption"],
                        "stamp": p["stamp"],
                        "stamp_tone": p["stamp_tone"],
                        "title": p["title"],
                        "paragraphs": [p["body"]],
                        "links": [{"label": p["source_label"], "href": p["source_url"], "is_external": True}] if p.get("source_url") else [],
                    }
                    for p in parsed["policy_stories"]
                ]

            events_out = copy.deepcopy(eg["events_baseline"])
            if parsed.get("events_has_update") and parsed.get("calendar_days"):
                events_out["calendar_days"] = [
                    {
                        "id": f"agenda-{d['date'].replace('-', '')[-4:]}",
                        "datetime": d["date"],
                        "date_label": "/".join(str(int(x)) for x in d["date"].split("-")[1:]),
                        "weekday": d["weekday"],
                        "status": d["status"],
                        "is_holiday": d["status"] == "休市",
                        "title": d["title"],
                        "description": d["description"],
                        "links": [],
                    }
                    for d in parsed["calendar_days"]
                ]

            stories_clean = sanitize_ai_stories(
                parsed.get("stories", []),
                valid_codes,
                valid_themes,
                eg["stories_baseline"],
            )

            weekend_out = copy.deepcopy(eg.get("weekend_baseline", {}))
            if parsed.get("weekend_has_update") and parsed.get("weekend_cards"):
                weekend_out["cards"] = [
                    {
                        "caption": c["caption"],
                        "tone": c["tone"],
                        "title": c["title"],
                        "body": c["body"],
                        "read": c["read"],
                        "sources": [{"label": c["source_label"] or "新聞來源", "href": c["source_url"]}] if (c.get("source_url") or "").startswith("http") else [],
                    }
                    for c in parsed["weekend_cards"]
                ]

            analysts_out = copy.deepcopy(eg.get("analysts_baseline", {}))
            if parsed.get("analysts_has_update") and parsed.get("analysts_cards"):
                analysts_out["cards"] = [
                    {
                        "stance": c["stance"],
                        "institution": c["institution"],
                        "summary": c["summary"],
                        "source_label": c.get("source_label") or "新聞來源",
                        "source_url": c.get("source_url", "") if (c.get("source_url") or "").startswith("http") else "",
                    }
                    for c in parsed["analysts_cards"]
                ]

            intl_out = copy.deepcopy(eg.get("international_baseline", {}))
            if parsed.get("international_has_update") and parsed.get("international_cards"):
                cleaned_intl = []
                for idx_i, c in enumerate(parsed["international_cards"]):
                    cid = re.sub(r"[^a-zA-Z0-9_-]", "", c.get("id") or f"global-ai-{idx_i+1}") or f"global-ai-{idx_i+1}"
                    vcodes = [x for x in c.get("codes", []) if x in valid_codes]
                    cleaned_intl.append({
                        "id": cid,
                        "meta": c["meta"],
                        "type_cls": "pending28",
                        "type_label": c["type_label"],
                        "title": c["title"],
                        "lead": c["lead"],
                        "bull": c["bull"],
                        "bear": c["bear"],
                        "watch": c["watch"],
                        "codes": vcodes,
                        "theme_links": [],
                        "sources": [{"label": c["source_label"] or "新聞來源", "href": c["source_url"]}] if (c.get("source_url") or "").startswith("http") else [],
                    })
                if cleaned_intl:
                    intl_out["cards"] = cleaned_intl
                    intl_out["intl28"] = [{"id": x["id"], "title": x["title"], "codes": x["codes"]} for x in cleaned_intl]

            analysis = {
                "ai_generated": True,
                "ai_model": used_model,
                "ai_status": "ok",
                "hero": {
                    "sub_headline": parsed["hero_sub_headline"],
                    "intro_1": parsed["hero_intro_1"],
                    "intro_2": parsed["hero_intro_2"],
                },
                "world": {
                    "headline": parsed["world_headline"],
                    "intro": parsed["world_intro"],
                    "extra_oil_and_vix": eg["world_extra_baseline"],
                },
                "market": {
                    "headline": parsed["market_headline"],
                    "intro": parsed["market_intro"],
                    "scenarios": parsed["scenarios"],
                },
                "stories": stories_clean,
                "policy": policy_out,
                "events": events_out,
                "weekend": weekend_out,
                "analysts": analysts_out,
                "international": intl_out,
                "evergreen": {
                    "ant": eg["ant"],
                    "satellite": eg["satellite"],
                    "huang": eg["huang"],
                    "chip_law": eg["chip_law"],
                    "yearend": eg["yearend"],
                    "themes27": eg["themes27"],
                    "odds_macro_cards": eg["odds_baseline"]["macro_cards"],
                },
                "week": eg["week_baseline"],
            }
            print(f"[generate_analysis] Gemini ({used_model}) succeeded: {len(stories_clean)} stories")
        except Exception as exc:
            print(f"[generate_analysis] Gemini API error, falling back safely: {exc}")
            analysis = build_fallback_analysis(seed, snap, f"api_error: {exc}")

    # 合併純數據與 AI 分析輸出 data/latest_report.json
    latest_report = {
        "schema_version": "1.0",
        "fetch_status": snap["fetch_status"],
        "market_summary": snap["market_summary"],
        "taiex_20d": snap["taiex_20d"],
        "trade_dates_20d": snap["trade_dates_20d"],
        "stats": snap["stats"],
        "stocks": snap["stocks"],
        "quote_only": snap.get("quote_only", []),
        "groups": snap["groups"],
        "sessions": snap["sessions"],
        "taiwan_groups_51_ranked": snap["taiwan_groups_51_ranked"],
        "strength": snap.get("strength", {}),
        "daytrade": snap.get("daytrade", {}),
        "overnight": snap.get("overnight", {}),
        "activity28": snap.get("activity28", {}),
        "analysis": analysis,
    }
    REPORT_PATH.write_text(json.dumps(latest_report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {REPORT_PATH} ({REPORT_PATH.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
