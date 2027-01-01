#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
靜態網站建置器：
  - 讀取 templates/base.html（原站骨架）、data/seed_master.json 與 data/latest_report.json
  - 重新產出 docs/assets/market-data.js（掛載 window.lab1210，100% 相容原站前端引擎）
  - 重新生成 docs/index.html 的所有靜態 HTML 模組（含 20 日大盤 SVG 折線、三線試算預設鈕、51 集團三榜、收盤八檔等）
  - 同步寫入歷史快照 docs/archive/YYYY-MM-DD.html（自動保留最新 30 份，並修正相對路徑與內嵌當日資料快照）
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT / "templates" / "base.html"
FALLBACK_RAW_PATH = ROOT / "raw_source.html"
SEED_PATH = ROOT / "data" / "seed_master.json"
REPORT_PATH = ROOT / "data" / "latest_report.json"

DOCS_DIR = ROOT / "docs"
ASSETS_DIR = DOCS_DIR / "assets"
ARCHIVE_DIR = DOCS_DIR / "archive"
MAX_ARCHIVES = 30

WEEKDAY_EN = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
WEEKDAY_ZH = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def fmt_num(val: Optional[float], decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"{val:,.{decimals}f}"


def fmt_signed(val: Optional[float], decimals: int = 2) -> str:
    if val is None:
        return "—"
    if val > 0:
        return f"+{val:,.{decimals}f}"
    if val < 0:
        return f"−{abs(val):,.{decimals}f}"
    return f"{0.0:.{decimals}f}"


def dir_class(val: Optional[float]) -> str:
    if val is None or val == 0:
        return ""
    return "up" if val > 0 else "down"


def sign_class(val: Optional[float]) -> str:
    if val is None or val == 0:
        return ""
    return "pos" if val > 0 else "neg"


def replace_tag_block(doc: str, start_pat: str, end_tag: str, replacement: str) -> str:
    """精準替換單一 HTML 區塊（以 start_pat 起始至對應的結束標籤）。"""
    m = re.search(start_pat, doc)
    if not m:
        return doc
    start_idx = m.start()
    tag_name = end_tag.strip("</>")
    open_re = re.compile(rf"<{tag_name}\b[^>]*>", re.I)
    close_re = re.compile(rf"</{tag_name}>", re.I)
    depth = 0
    pos = start_idx
    while pos < len(doc):
        mo = open_re.search(doc, pos)
        mc = close_re.search(doc, pos)
        if mc is None:
            break
        if mo is not None and mo.start() < mc.start():
            depth += 1
            pos = mo.end()
        else:
            depth -= 1
            pos = mc.end()
            if depth <= 0:
                return doc[:start_idx] + replacement + doc[pos:]
    return doc


def build_taiex_svg(taiex_20d: List[float], trend_range: str, cur_ma: Dict[str, Any]) -> str:
    """依最新 20 日加權指數數列即時生成 SVG 折線圖（與原站 viewBox 436x131 完全一致）。"""
    vals = taiex_20d[-20:]
    if not vals:
        return ""
    lo = min(vals)
    hi = max(vals)
    span = (hi - lo) or 1.0
    n = len(vals)
    pts = []
    for i, v in enumerate(vals):
        x = 5.0 + (422.0 * i / max(n - 1, 1))
        y = 12.0 + 100.0 * (hi - v) / span
        pts.append((x, y))
    poly_pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    area_pts = f"5,121 {poly_pts} {pts[-1][0]:.2f},121"
    last_y = pts[-1][1]
    ma5 = fmt_num(cur_ma.get("ma5"), 2)
    ma10 = fmt_num(cur_ma.get("ma10"), 2)
    ma20 = fmt_num(cur_ma.get("ma20"), 2)
    return (
        '<figure class="chartpanel">'
        f'<figcaption>加權指數近 {n} 日收盤<small>{esc(trend_range)}</small></figcaption>'
        f'<svg viewBox="0 0 436 131" role="img" aria-label="加權指數區間低點 {lo:,.2f}，最新 {vals[-1]:,.2f} 點">'
        '<defs><linearGradient id="sea" x2="0" y2="1">'
        '<stop stop-color="#62e9ed" stop-opacity=".32"></stop>'
        '<stop offset="1" stop-color="#51a2ff" stop-opacity="0"></stop>'
        "</linearGradient></defs>"
        '<path d="M5 12H428 M5 62H428 M5 112H428" stroke="#385474" stroke-dasharray="4 5"></path>'
        f'<polygon points="{area_pts}" fill="url(#sea)"></polygon>'
        f'<polyline points="{poly_pts}" fill="none" stroke="#7df6ed" stroke-width="2.7" stroke-linejoin="round"></polyline>'
        f'<circle cx="{pts[-1][0]:.2f}" cy="{last_y:.2f}" r="4.2" fill="#ff9ec8"></circle>'
        "</svg>"
        f'<div class="axis"><span>區間低 {lo:,.2f}</span><span>區間高 {hi:,.2f}</span></div>'
        f'<div class="ma">收盤均線　<span>5 日 {ma5}</span>　<span>10 日 {ma10}</span>　<span>20 日 {ma20}</span></div>'
        "</figure>"
    )


def build_weekend_section(ms: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    wk = analysis.get("weekend") or {}
    cards = wk.get("cards") or []
    if not cards:
        return '<section class="mrSection ed28" id="weekend" hidden></section>'
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    card_html = []
    for idx, c in enumerate(cards):
        tone = c.get("tone", "分歧")
        srcs = "".join(
            f'<a target="_blank" rel="noopener noreferrer" href="{esc(s["href"])}">{esc(s["label"])}</a>'
            for s in c.get("sources", []) if s.get("href")
        )
        aid = ' id="stabilization"' if idx == 0 else ""
        card_html.append(
            f"<article{aid}>"
            f'<div class="cap28"><span>{esc(c.get("caption", ""))}</span><b class="tone28 t{esc(tone)}">{esc(tone)}</b></div>'
            f'<h3>{esc(c.get("title", ""))}</h3>'
            f'<p>{esc(c.get("body", ""))}</p>'
            + (f'<p class="read28">{esc(c.get("read", ""))}</p>' if c.get("read") else "")
            + (f'<div class="mrSources">{srcs}</div>' if srcs else "")
            + "</article>"
        )
    return (
        '<section class="mrSection ed28" id="weekend">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(rep_md)} 盤前　｜　{esc(wk.get("eyebrow", "盤前政策與連假重點"))}</p>'
        f'<h2>{esc(wk.get("heading", "盤前政策與市場焦點"))}</h2>'
        f'<p>{esc(wk.get("intro", ""))}</p></div>'
        f'<div class="pair28">{"".join(card_html)}</div>'
        "</section>"
    )


def build_strength_section(ms: Dict[str, Any], strength: Dict[str, Any]) -> str:
    tw_md = ms["tw_trade_day_md"]
    f0 = strength.get("force_0") or []
    f1 = strength.get("force_1") or []
    f_just = strength.get("force_just") or []
    f2 = strength.get("force_2") or []
    crit = strength.get("criterion_note", "日漲幅跑贏大盤、成交 ≥ 3,000 張、站上三線且週漲為正")

    def render_rows(rows: List[Dict[str, Any]], limit: int = 10) -> str:
        if not rows:
            return '<tr><td colspan="8">本日無同時符合條件之研究名單個股。</td></tr>'
        out = []
        for idx, x in enumerate(rows):
            flags = []
            if x.get("limitUp"):
                flags.append("漲停")
            if x.get("justAbove"):
                flags.append("剛站上")
            if x.get("attention"):
                flags.append("注意")
            if x.get("disposition"):
                flags.append("處置")
            flag_html = f'<em>{"・".join(flags)}</em>' if flags else ""
            close_txt = f"{x['close']:,.2f}".rstrip("0").rstrip(".") + " 元" if isinstance(x.get("close"), (int, float)) else "—"
            lots = x.get("totalLots")
            lots_html = f'<b class="{sign_class(lots)}">{fmt_signed(lots, 0)}</b>' if isinstance(lots, (int, float)) else "—"
            tlots = x.get("trustLots")
            tlots_html = f'<b class="{sign_class(tlots)}">{fmt_signed(tlots, 0)}</b>' if isinstance(tlots, (int, float)) else "—"
            dt_r = x.get("daytrade_ratio")
            dt_html = (
                f'<a target="_blank" rel="noopener noreferrer" href="{esc(x["daytrade_source"])}">{dt_r:.2f}%</a>'
                if (dt_r is not None and x.get("daytrade_source"))
                else (f"{dt_r:.2f}%" if dt_r is not None else "—")
            )
            th = x.get("next_threshold")
            th_txt = f"{th:,.2f}".rstrip("0").rstrip(".") + " 元" if isinstance(th, (int, float)) else "—"
            tr_attr = ' class="extraRow28" hidden' if idx >= limit else ""
            out.append(
                f"<tr{tr_attr}>"
                f'<th scope="row"><a href="#stock-{esc(x["code"])}">{esc(x["name"])} <small>{esc(x["code"])}</small></a>{flag_html}</th>'
                f'<td data-col="收盤">{close_txt}</td>'
                f'<td data-col="日漲跌"><b class="{sign_class(x.get("changePct"))}">{fmt_signed(x.get("changePct"), 2)}%</b></td>'
                f'<td data-col="五日漲跌"><b class="{sign_class(x.get("weeklyPct"))}">{fmt_signed(x.get("weeklyPct"), 2)}%</b></td>'
                f'<td data-col="法人淨額（張）">{lots_html}</td>'
                f'<td data-col="投信（張）">{tlots_html}</td>'
                f'<td data-col="當沖比">{dt_html}</td>'
                f'<td data-col="次日三線門檻">{th_txt}</td>'
                "</tr>"
            )
        return "".join(out)

    def more_btn(rows: List[Dict[str, Any]], limit: int = 10) -> str:
        extra = len(rows) - limit
        if extra <= 0:
            return ""
        lbl = f"展開其餘 {extra} 檔（共 {len(rows)} 檔）"
        return f'<button type="button" class="moreRowsBtn" data-expanded="0" data-label-more="{esc(lbl)}">{esc(lbl)}</button>'

    thead = (
        '<thead><tr><th scope="col">股票</th><th scope="col">收盤</th><th scope="col">日漲跌</th>'
        '<th scope="col">五日漲跌</th><th scope="col">法人淨額（張）</th><th scope="col">投信（張）</th>'
        '<th scope="col">當沖比</th><th scope="col">次日三線門檻</th></tr></thead>'
    )
    buy_names = "、".join(x["name"] for x in f1[:5]) or "目前無交集"
    just_names = "、".join(x["name"] for x in f_just[:5]) or "目前無剛翻上三線個股"

    return (
        '<section class="mrSection ed28" id="strength">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(tw_md)} 收盤　｜　強勢股</p>'
        f'<h2>{len(f0)} 檔站上三線又跑贏大盤，{len(f1)} 檔法人買超、{len(f_just)} 檔剛站上</h2>'
        f'<p>從研究名單有完整 20 日均線個股篩選：{esc(crit)}。五日漲跌採近 5 個交易日未還原收盤。</p></div>'
        '<div class="pair28 reads28">'
        f'<article><b>強勢且有法人買盤</b><p>三大法人合計買超之強勢股（{len(f1)} 檔）：{esc(buy_names)}。對照投信張數與當沖比確認波段籌碼。</p><a href="#force-1">看法人買超 {len(f1)} 檔</a></article>'
        f'<article><b>今日剛翻上三線</b><p>昨日仍在三線下方、今日帶量站回三線者（{len(f_just)} 檔）：{esc(just_names)}。次日先觀察能否守住試算門檻。</p><a href="#force-2">看剛站上 {len(f_just)} 檔</a></article>'
        "</div>"
        '<div class="tabs28">'
        '<div class="btns28" role="group" aria-label="切換強勢股篩選">'
        f'<button type="button" data-show28="force-0" aria-controls="force-0" aria-pressed="true">強勢 {len(f0)} 檔</button>'
        f'<button type="button" data-show28="force-1" aria-controls="force-1" aria-pressed="false">法人買超 {len(f1)} 檔</button>'
        f'<button type="button" data-show28="force-2" aria-controls="force-2" aria-pressed="false">剛站上 {len(f_just)} 檔</button>'
        '<button type="button" data-show28="force-3" aria-controls="force-3" aria-pressed="false">五日漲幅前十</button>'
        "</div>"
        f'<div class="panel28" id="force-0" aria-label="量價強勢" role="region"><table class="tbl28 power28">{thead}<tbody>{render_rows(f0)}</tbody></table>{more_btn(f0)}</div>'
        f'<div class="panel28" id="force-1" aria-label="強勢股法人買超" role="region" hidden><table class="tbl28 power28">{thead}<tbody>{render_rows(f1)}</tbody></table>{more_btn(f1)}</div>'
        f'<div class="panel28" id="force-2" aria-label="剛站上三線強勢股" role="region" hidden><table class="tbl28 power28">{thead}<tbody>{render_rows(f_just)}</tbody></table>{more_btn(f_just)}</div>'
        f'<div class="panel28" id="force-3" aria-label="研究名單五日漲幅前十" role="region" hidden><table class="tbl28 power28">{thead}<tbody>{render_rows(f2)}</tbody></table>{more_btn(f2)}</div>'
        "</div></section>"
    )


def build_overnight_section(ms: Dict[str, Any], overnight: Dict[str, Any]) -> str:
    if not overnight or not overnight.get("brokers"):
        return '<section class="mrSection ed28" id="overnight" hidden></section>'
    as_of = overnight.get("as_of") or ms["tw_trade_day_md"]
    broker_cards = []
    for b in overnight.get("brokers", []):
        if isinstance(b.get("bar_pct"), (int, float)):
            w = min(100.0, max(0.0, float(b["bar_pct"])))
        else:
            m = re.search(r"(\d+(?:\.\d+)?)", str(b.get("sell_next_ratio", "0")))
            w = min(100.0, float(m.group(1))) if m else 75.0
        broker_cards.append(
            "<article>"
            f'<h3>{esc(b.get("name", ""))} <small>{esc(b.get("code", ""))}</small></h3>'
            f'<div class="bid28"><strong>{esc(b.get("sell_next_ratio", ""))}</strong><span>{esc(b.get("sample_text", ""))}</span></div>'
            f'<span aria-hidden="true" class="bar28 "><i style="width:{w:.0f}%"></i></span>'
            f'<p>{esc(b.get("top_stock_text", ""))}</p>'
            "</article>"
        )

    # 若為即時抓回結構化資料（live=True），動態渲染 #net-0 與 #net-1 表格；否則回退至 baseline HTML
    if overnight.get("live"):
        lbuys = overnight.get("limit_buys") or []
        if lbuys:
            rows0 = []
            for x in lbuys:
                amt = x["amount_ntd"]
                amt_str = f"{amt/1e8:.2f} 億" if amt >= 1e8 else f"{amt/1e4:,.0f} 萬"
                v_str = f"{x['vol_pct']:.1f}%" if x.get("vol_pct") is not None else "—"
                ab_note = "" if x.get("above") is True else "<em>未站上三線</em>"
                rows0.append(
                    "<tr>"
                    f'<th scope="row"><a href="#stock-{esc(x["code"])}">{esc(x["name"])} <small>{esc(x["code"])}</small></a>{ab_note}</th>'
                    f'<td data-col="分點">{esc(x["broker"])}</td>'
                    f'<td data-col="淨買張數"><a target="_blank" rel="noopener noreferrer" href="{esc(x["source"])}">+{x["net_lots"]:,} 張</a></td>'
                    f'<td data-col="淨買金額約"><b>{amt_str}</b></td>'
                    f'<td data-col="占成交額">{v_str}</td>'
                    f'<td data-col="日漲幅"><b class="{sign_class(x.get("changePct"))}">{fmt_signed(x.get("changePct"), 2)}%</b></td>'
                    "</tr>"
                )
            net0 = (
                '<table class="tbl28 night28">'
                '<thead><tr><th scope="col">股票</th><th scope="col">分點</th><th scope="col">淨買張數</th>'
                '<th scope="col">淨買金額約</th><th scope="col">占成交額</th><th scope="col">日漲幅</th></tr></thead>'
                f'<tbody>{"".join(rows0)}</tbody></table>'
            )
        else:
            net0 = f'<p class="ex28">{esc(as_of)} 研究名單漲停股未檢出高頻隔日沖分點單筆達標大額買超。</p>'

        btop5 = overnight.get("branch_top5") or []
        if btop5:
            b_articles = []
            for br in btop5:
                st_rows = []
                for it in br.get("items", []):
                    nm = (
                        f'<a href="#stock-{esc(it["code"])}">{esc(it["name"])} <small>{esc(it["code"])}</small></a>'
                        if it.get("in_pool")
                        else f'<span>{esc(it["name"])} <small>{esc(it["code"])}</small></span>'
                    )
                    st_rows.append(f'<div>{nm}<b>+{it["net_lots"]:,} 張</b></div>')
                b_articles.append(
                    "<article>"
                    f'<h3><a target="_blank" rel="noopener noreferrer" href="{esc(br["url"])}">{esc(br["name"])}</a></h3>'
                    f'{"".join(st_rows)}</article>'
                )
            net1 = (
                f'<p class="ex28">依 {esc(as_of)} BeRich 各分點淨買張數排序（涵蓋全市場個股，不一定達漲停門檻）。</p>'
                f'<div class="brokers28 top5s28">{"".join(b_articles)}</div>'
            )
        else:
            net1 = '<p class="ex28">暫無各分點買超前五名明細。</p>'
        eyebrow_lbl = f"{as_of} 即時分點　｜　隔日沖分點"
        # T+1 隔日轉賣實戰驗證表
        t1_rows = overnight.get("prev_sell_checks") or []
        prev_d = overnight.get("prev_sell_date") or "前日"
        if t1_rows:
            t1_tr = []
            for x in t1_rows:
                net_l = x["today_net_lots"]
                amt = x["today_amount_ntd"]
                amt_s = f"{amt/1e8:.2f} 億元" if amt >= 1e8 else f"{amt/1e4:,.0f} 萬元"
                act_lbl = f"賣超 {abs(net_l):,} 張（約 {amt_s}）" if net_l < 0 else (f"續買 +{net_l:,} 張（約 {amt_s}）" if net_l > 0 else "持平")
                act_cls = "neg" if net_l < 0 else ("pos" if net_l > 0 else "")
                t1_tr.append(
                    "<tr>"
                    f'<th scope="row"><a href="#stock-{esc(x["code"])}">{esc(x["name"])} <small>{esc(x["code"])}</small></a></th>'
                    f'<td data-col="分點">{esc(x["broker"])}</td>'
                    f'<td data-col="{esc(as_of)} 進出"><a target="_blank" rel="noopener noreferrer" href="{esc(x["source"])}"><b class="{act_cls}">{esc(act_lbl)}</b></a></td>'
                    f'<td data-col="當日漲跌"><b class="{sign_class(x.get("today_change_pct"))}">{fmt_signed(x.get("today_change_pct"), 2)}%</b></td>'
                    "</tr>"
                )
            t1_block = (
                f'<h3 class="subhead">{esc(prev_d)} 買超，{esc(as_of)} 有轉賣嗎？</h3>'
                '<p class="hint">自動核對前一交易日隔日沖大買分點於今日之實際進出與股價表現；分點賣超時須看其他買盤能否接手。</p>'
                f'<table class="tbl28 night28"><thead><tr><th scope="col">股票</th><th scope="col">分點</th><th scope="col">{esc(as_of)} 進出</th><th scope="col">當日漲跌</th></tr></thead>'
                f'<tbody>{"".join(t1_tr)}</tbody></table>'
            )
        else:
            t1_block = ""
    else:
        net0 = overnight.get("net0_inner_html") or "<p class='ex28'>暫無當日分點大額買超明細。</p>"
        net1 = overnight.get("net1_inner_html") or "<p class='ex28'>暫無各分點買超前五名明細。</p>"
        eyebrow_lbl = f"{as_of} 分點基準　｜　隔日沖分點"
        t1_block = ""

    return (
        '<section class="mrSection ed28" id="overnight">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(eyebrow_lbl)}</p>'
        f'<h2>{esc(overnight.get("heading", "哪幾個分點隔天常轉賣？"))}</h2>'
        f'<p>{esc(overnight.get("intro", ""))}</p></div>'
        f'<div class="brokers28">{"".join(broker_cards)}</div>'
        '<div class="tabs28">'
        '<div class="btns28" role="group" aria-label="切換隔日沖清單">'
        '<button type="button" data-show28="net-0" aria-controls="net-0" aria-pressed="true">漲停股大額買超</button>'
        '<button type="button" data-show28="net-1" aria-controls="net-1" aria-pressed="false">各分點買超前五名</button>'
        "</div>"
        f'<div class="panel28" id="net-0" aria-label="漲停股買超金額" role="region">{net0}</div>'
        f'<div class="panel28" id="net-1" aria-label="買超張數前五大" role="region" hidden>{net1}</div>'
        "</div>"
        f"{t1_block}"
        '<div class="mrSources">'
        '<a target="_blank" rel="noopener noreferrer" href="https://berich.cc/rankings/daytrade-broker-branches">BeRich｜隔日沖主力榜</a>'
        '<a target="_blank" rel="noopener noreferrer" href="https://toalpha.tw/market/daytrade">ToAlpha｜隔日沖統計</a>'
        '<a target="_blank" rel="noopener noreferrer" href="https://tw.stock.yahoo.com/">Yahoo 股市｜分點進出</a>'
        "</div></section>"
    )


def build_daytrade_section(ms: Dict[str, Any], daytrade: Dict[str, Any], stocks: List[Dict[str, Any]]) -> str:
    tw_md = ms["tw_trade_day_md"]
    top8 = daytrade.get("top8_all") or []
    top20 = daytrade.get("top20_twse") or []
    overlap = daytrade.get("strong_overlap") or []
    mstats = daytrade.get("market_stats") or {}
    in_pool = {s["code"] for s in stocks}

    def render_dt_rows(rows: List[Dict[str, Any]], is_overlap: bool = False, limit: int = 10) -> str:
        if not rows:
            return '<tr><td colspan="4">本日暫無符合條件之當沖資料。</td></tr>'
        out = []
        for idx, r in enumerate(rows):
            code = r["code"]
            name = r["name"]
            ratio = r["daytrade_ratio"] if is_overlap else r["ratio"]
            dt_lots = r["daytrade_lots"] if is_overlap else r["dt_lots"]
            vol_lots = r["volLots"] if is_overlap else r["vol_lots"]
            w = min(100.0, max(0.0, ratio or 0.0))
            name_cell = (
                f'<a href="#stock-{esc(code)}">{esc(name)} <small>{esc(code)}</small></a>'
                if code in in_pool
                else f'<span>{esc(name)} <small>{esc(code)}</small></span>'
            )
            tr_attr = ' class="extraRow28" hidden' if idx >= limit else ""
            out.append(
                f"<tr{tr_attr}>"
                f'<th scope="row">{name_cell}</th>'
                f'<td data-col="當沖比"><b>{ratio:.2f}%</b><span aria-hidden="true" class="bar28 "><i style="width:{w:.2f}%"></i></span></td>'
                f'<td data-col="當沖張數">{dt_lots:,} 張</td>'
                f'<td data-col="當日成交">{vol_lots:,} 張</td>'
                "</tr>"
            )
        return "".join(out)

    def dt_more_btn(rows: List[Dict[str, Any]], limit: int = 10) -> str:
        extra = len(rows) - limit
        if extra <= 0:
            return ""
        lbl = f"展開其餘 {extra} 檔（共 {len(rows)} 檔）"
        return f'<button type="button" class="moreRowsBtn" data-expanded="0" data-label-more="{esc(lbl)}">{esc(lbl)}</button>'

    lead_txt = (
        f'{top8[0]["name"]}（{top8[0]["ratio"]:.2f}%）、{top8[1]["name"]}（{top8[1]["ratio"]:.2f}%）居當沖比前二'
        if len(top8) >= 2
        else "上市櫃現股當沖占比排行"
    )
    mkt_note = []
    if mstats.get("twse_ratio") is not None:
        mkt_note.append(f'上市整體當沖股數占比 {mstats["twse_ratio"]:.2f}%')
    if mstats.get("tpex_ratio") is not None:
        mkt_note.append(f'上櫃整體 {mstats["tpex_ratio"]:.2f}%')
    mkt_note_str = ("（" + "、".join(mkt_note) + "）") if mkt_note else ""
    thead = '<thead><tr><th scope="col">股票</th><th scope="col">當沖比</th><th scope="col">當沖張數</th><th scope="col">當日成交</th></tr></thead>'

    return (
        '<section class="mrSection ed28" id="daytrade">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(tw_md)} 現股當沖　｜　上市與上櫃</p>'
        f"<h2>{esc(lead_txt)}</h2>"
        f"<p>當沖比為當日現股沖銷股數除以同日總成交股數{esc(mkt_note_str)}。衡量當日短線交易比重，無法辨認隔日賣壓來源。</p></div>"
        '<div class="tabs28">'
        '<div class="btns28" role="group" aria-label="切換當沖榜單">'
        '<button type="button" data-show28="turn-0" aria-controls="turn-0" aria-pressed="true">上市櫃前八名</button>'
        '<button type="button" data-show28="turn-1" aria-controls="turn-1" aria-pressed="false">上市前二十名</button>'
        f'<button type="button" data-show28="turn-2" aria-controls="turn-2" aria-pressed="false">強勢股交集 ({len(overlap)})</button>'
        "</div>"
        f'<div class="panel28" id="turn-0" aria-label="上市櫃普通股" role="region"><p class="ex28">上市櫃普通股（成交 ≥ 1,000 張），依證交所 TWTB4U 與櫃買中心官方當沖統計計算。</p><table class="tbl28 day28">{thead}<tbody>{render_dt_rows(top8)}</tbody></table></div>'
        f'<div class="panel28" id="turn-1" aria-label="上市前二十名" role="region" hidden><p class="ex28">上市普通股（成交 ≥ 1,000 張），按現股當沖比由高至低排序。</p><table class="tbl28 day28">{thead}<tbody>{render_dt_rows(top20)}</tbody></table>{dt_more_btn(top20)}</div>'
        f'<div class="panel28" id="turn-2" aria-label="強勢股當沖交集" role="region" hidden><p class="ex28">研究名單強勢股同步對應官方現股當沖比，區分波段法人買盤與短線沖銷股。</p><table class="tbl28 day28">{thead}<tbody>{render_dt_rows(overlap, is_overlap=True)}</tbody></table>{dt_more_btn(overlap)}</div>'
        "</div>"
        '<div class="mrSources">'
        '<a target="_blank" rel="noopener noreferrer" href="https://www.twse.com.tw/zh/trading/day-trading/twtb4u.html">證交所｜現股當沖 TWTB4U</a>'
        '<a target="_blank" rel="noopener noreferrer" href="https://www.tpex.org.tw/zh-tw/mainboard/trading/day-trading/statistics/day.html">櫃買中心｜上櫃現股當沖</a>'
        "</div></section>"
    )


def build_analysts_section(ms: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    an = analysis.get("analysts") or {}
    cards = an.get("cards") or []
    if not cards:
        return '<section class="mrSection ed28" id="analysts" hidden></section>'
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    items_html = []
    for c in cards[:6]:
        lnk = (
            f'<a target="_blank" rel="noopener noreferrer" href="{esc(c["source_url"])}">{esc(c.get("source_label") or "來源")}</a>'
            if c.get("source_url")
            else ""
        )
        items_html.append(
            "<article>"
            f'<div><b>{esc(c.get("stance", ""))}</b><h3>{esc(c.get("institution", ""))}</h3></div>'
            f'<p>{esc(c.get("summary", ""))}</p>{lnk}'
            "</article>"
        )
    return (
        '<section class="mrSection ed28" id="analysts">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(rep_md)}　｜　{esc(an.get("eyebrow", "本週盤勢觀點"))}</p>'
        f'<h2>{esc(an.get("heading", "本週機構與投顧盤勢觀點"))}</h2>'
        f'<p>{esc(an.get("intro", ""))}</p></div>'
        f'<details class="extra27 fold28"><summary>展開機構與投顧盤勢觀點（{len(items_html)} 則）</summary>'
        f'<div class="views28">{"".join(items_html)}</div>'
        "</details></section>"
    )


def build_international_section(ms: Dict[str, Any], analysis: Dict[str, Any], stocks: List[Dict[str, Any]]) -> str:
    intl = analysis.get("international") or {}
    cards = intl.get("cards") or []
    if not cards:
        return '<section class="mrSection ed28" id="international" hidden></section>'
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    name_by_code = {s["code"]: s["name"] for s in stocks}

    nav_links = "".join(f'<a href="#{esc(c["id"])}">{esc(c.get("meta", "").split()[-1] or c["title"][:6])}</a>' for c in cards)
    cards_html = []
    for c in cards:
        stock_links = "".join(
            f'<a href="#stock-{esc(code)}">{esc(name_by_code.get(code, code))} <small>{esc(code)}</small></a>'
            for code in c.get("codes", [])
            if code in name_by_code
        )
        theme_links = "".join(
            f'<a href="{esc(href)}">{esc(lbl)}</a>' for href, lbl in c.get("theme_links", [])
        )
        srcs = "".join(
            f'<a rel="noopener noreferrer" target="_blank" href="{esc(s["href"])}">{esc(s["label"])}</a>'
            for s in c.get("sources", []) if s.get("href")
        )
        cards_html.append(
            f'<article class="lens28" id="{esc(c["id"])}">'
            f'<div class="topline28"><span>{esc(c.get("meta", ""))}</span><b class="type28 {esc(c.get("type_cls", ""))}">{esc(c.get("type_label", ""))}</b></div>'
            f'<h3>{esc(c.get("title", ""))}</h3>'
            f'<p class="lead28">{esc(c.get("lead", ""))}</p>'
            '<div class="angles28">'
            f'<p class="bull28"><b>利多</b><span>{esc(c.get("bull", ""))}</span></p>'
            f'<p class="bear28"><b>利空</b><span>{esc(c.get("bear", ""))}</span></p>'
            f'<p class="test28"><b>追蹤</b><span>{esc(c.get("watch", ""))}</span></p>'
            "</div>"
            + (f'<div class="stocks28">{stock_links}{theme_links}</div>' if (stock_links or theme_links) else "")
            + (f'<details class="proof28"><summary>查核來源</summary><div class="mrSources">{srcs}</div></details>' if srcs else "")
            + "</article>"
        )

    return (
        '<section class="mrSection ed28" id="international">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(rep_md)}　｜　國際多空</p>'
        f'<h2>{esc(intl.get("heading", "國際科技與總經多空對照"))}</h2>'
        f'<p>{esc(intl.get("intro", ""))}</p></div>'
        f'<nav class="nav28" aria-label="依國際題材跳轉">{nav_links}</nav>'
        '<div class="btns28 mode28" role="group" aria-label="切換國際消息多空分析">'
        '<button type="button" data-lens="both" aria-pressed="true" aria-controls="intl-rows">多空對照</button>'
        '<button type="button" data-lens="plus" aria-pressed="false" aria-controls="intl-rows">只看利多</button>'
        '<button type="button" data-lens="minus" aria-pressed="false" aria-controls="intl-rows">只看利空</button>'
        "</div>"
        f'<div class="lenses28" id="intl-rows" data-mode="both">{"".join(cards_html)}</div>'
        "</section>"
    )


def build_ces_section(
    ms: Dict[str, Any],
    seed: Dict[str, Any],
    stocks: List[Dict[str, Any]],
    quote_only: List[Dict[str, Any]],
) -> str:
    ces_cfg = seed.get("ces_2027")
    if not ces_cfg:
        return ""
    tw_md = ms["tw_trade_day_md"]
    by_code = {s["code"]: s for s in [*stocks, *quote_only]}

    leads_html = "".join(
        f'<article><b>{esc(ld["title"])}</b><p>{esc(ld["body"])}</p></article>'
        for ld in ces_cfg.get("leads", [])
    )
    sched_html = "".join(
        f'<a href="{esc(sc["href"])}" rel="noopener noreferrer" target="_blank">'
        f'<time>{esc(sc["time"])}</time><b>{esc(sc["title"])}</b><span>{esc(sc["topic"])}</span></a>'
        for sc in ces_cfg.get("schedule", [])
    )
    cat_btns = "".join(
        f'<button type="button" aria-pressed="{"true" if i == 0 else "false"}">{esc(c)}</button>'
        for i, c in enumerate(ces_cfg.get("categories", []))
    )
    flt_btns = "".join(
        f'<button type="button" aria-pressed="{"true" if i == 0 else "false"}">{esc(f)}</button>'
        for i, f in enumerate(ces_cfg.get("filters", []))
    )

    rows_html = []
    for meta in ces_cfg.get("stocks_meta", []):
        code = meta["code"]
        s = by_code.get(code, {})
        c = meta["ces"]
        close = s.get("close")
        pct = s.get("changePct")
        above = s.get("above")
        above_flag = "1" if above is True else "0"
        tag_cls = "direct" if c.get("tag") == "展出" else "extend"
        tag_lbl = "預告展出" if c.get("tag") == "展出" else "延伸觀察"
        price_txt = f"{close:,.2f}".rstrip("0").rstrip(".") + " 元" if isinstance(close, (int, float)) else "未列示"
        pct_html = f'<b class="{sign_class(pct)}">{fmt_signed(pct, 2)}%</b>' if isinstance(pct, (int, float)) else ""

        if above is True:
            ma_head = '<strong class="pos">站上三線</strong>'
        elif isinstance(s.get("gap"), (int, float)):
            gap_s = f"{s['gap']:,.2f}".rstrip("0").rstrip(".")
            ma_head = f'<strong class="neg">差 {gap_s} 元</strong>'
        else:
            ma_head = "<strong>三線待確認</strong>"

        def fmt_ma(v: Any) -> str:
            if not isinstance(v, (int, float)):
                return "—"
            return f"{v:,.3f}".rstrip("0").rstrip(".")

        rows_html.append(
            f'<article class="cesRow" data-category="{esc(c["sector"])}" data-tag="{esc(c["tag"])}" data-above="{above_flag}">'
            '<div class="cesName">'
            f'<div><span class="tag26 {tag_cls}">{tag_lbl}</span><small>{esc(c["sector"])}</small></div>'
            f'<a href="#stock-{esc(code)}">{esc(meta["name"])} <small>{esc(code)}</small></a>'
            f'<span class="price26">{price_txt}　{pct_html}</span>'
            "</div>"
            '<div class="cesInfo">'
            f'<h4>{esc(c["product"])}</h4><p>{esc(c["why"])}</p>'
            f'<a href="{esc(c["source"])}" target="_blank" rel="noopener noreferrer">{esc(c["media"])}</a>'
            "</div>"
            f'<a href="#stock-{esc(code)}" class="cesLines">{ma_head}'
            f'<span>5 日 <b>{fmt_ma(s.get("ma5"))}</b>　10 日 <b>{fmt_ma(s.get("ma10"))}</b></span>'
            f'<span>20 日 <b>{fmt_ma(s.get("ma20"))}</b></span></a>'
            "</article>"
        )

    srcs_html = "".join(
        f'<a href="{esc(sr["href"])}" target="_blank" rel="noopener noreferrer">{esc(sr["label"])}</a>'
        for sr in ces_cfg.get("sources", [])
    )
    return (
        '<section class="mrSection " id="ces">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">{esc(ces_cfg["eyebrow"])}</p>'
        f'<h2>{esc(ces_cfg["heading"])}</h2>'
        f'<p>{esc(ces_cfg["intro"])}</p>'
        "</div>"
        '<details class="extra27 fold28"><summary>展開 CES 2027 發表時程與 19 檔台股追蹤</summary>'
        f'<div class="cesLead">{leads_html}</div>'
        '<h3 class="subhead">展前發表與重點座談 <small>台灣時間</small></h3>'
        f'<div class="cesSchedule">{sched_html}</div>'
        '<h3 class="subhead">台股受惠題材與三線</h3>'
        f'<div class="switcher cesCtrl" role="group" id="cesCat" aria-label="CES 題材">{cat_btns}</div>'
        f'<div class="switcher cesCtrl" role="group" id="cesFilters" aria-label="CES 篩選">{flt_btns}</div>'
        '<p class="hint" id="cesCount" aria-live="polite"></p>'
        f'<div class="cesTable">{"".join(rows_html)}</div>'
        f'<p class="hint">報價與均線單位為新台幣元，基準日為 {esc(tw_md)}。點股名查均線、營收與法人籌碼。智易、中磊為 CES 補充報價，未計入原 {len(stocks)} 檔選股統計。</p>'
        f'<div class="mrSources">{srcs_html}</div>'
        "</details></section>"
    )


def build_world_section(ms: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    world = analysis["world"]
    idx_order = ["^SOX", "^IXIC", "^GSPC", "^DJI"]
    boxes = []
    for sym in idx_order:
        d = ms["us_indices"].get(sym, {})
        chg = d.get("change")
        pct = d.get("change_pct")
        boxes.append(
            f'<div class="catbox {dir_class(pct)}">'
            f'<span>{esc(d.get("name", sym))}</span>'
            f'<strong>{fmt_num(d.get("close"), 2)}</strong>'
            f'<small>{fmt_signed(chg, 2)} 點　{fmt_signed(pct, 2)}%</small>'
            "</div>"
        )

    extra_articles = []
    for art in world.get("extra_oil_and_vix", []):
        ps = "".join(f"<p>{esc(p)}</p>" for p in art.get("paragraphs", []))
        srcs = "".join(
            f'<a href="{esc(l["href"])}" target="_blank" rel="noopener noreferrer">{esc(l["label"])}</a>'
            for l in art.get("links", [])
            if l.get("is_external")
        )
        tags = "".join(
            f'<a href="{esc(l["href"])}">{esc(l["label"])}</a>'
            for l in art.get("links", [])
            if not l.get("is_external")
        )
        stamp = art.get("stamp", "")
        extra_articles.append(
            '<article class="story" data-set="原油與波動">'
            f'<div class="storycap"><small>{esc(art.get("caption", "").replace(stamp, "").strip())}</small>'
            f'<b class="stamp s{esc(stamp)}">{esc(stamp)}</b></div>'
            f'<h3>{esc(art.get("title", ""))}</h3>{ps}'
            + (f'<div class="stocktags">{tags}</div>' if tags else "")
            + (f'<div class="mrSources">{srcs}</div>' if srcs else "")
            + "</article>"
        )

    return (
        '<section class="mrSection " id="world">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">WALL STREET　/　美東 {esc(ms["us_trade_day_md"].replace("/", "."))} 收盤</p>'
        f'<h2>{esc(world["headline"])}</h2>'
        f'<p>{esc(world["intro"])}</p>'
        "</div>"
        f'<div class="catgrid">{"".join(boxes)}</div>'
        '<div class="mrSources">'
        '<a href="https://finance.yahoo.com/quote/%5ESOX/history/" target="_blank" rel="noopener noreferrer">Nasdaq GIDS｜費半</a>'
        '<a href="https://www.marketwatch.com/investing/index/comp/download-data" target="_blank" rel="noopener noreferrer">那斯達克</a>'
        '<a href="https://www.marketwatch.com/investing/index/spx/download-data" target="_blank" rel="noopener noreferrer">標普 500</a>'
        '<a href="https://www.marketwatch.com/investing/index/djia/download-data" target="_blank" rel="noopener noreferrer">道瓊</a>'
        "</div>"
        '<details class="extra27"><summary>同步看原油與波動率</summary>'
        f'<div class="stories">{"".join(extra_articles)}</div>'
        "</details>"
        "</section>"
    )


def build_market_section(ms: Dict[str, Any], taiex_20d: List[float], analysis: Dict[str, Any]) -> str:
    mkt = analysis["market"]
    fut = ms["futures"]
    calc = ms["taiex_calc"]
    th = calc["thresholds"]
    tw_md = ms["tw_trade_day_md"]
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])

    close_int = round(ms["taiex_close"])
    ma10_min = th.get("ma10_min_close") or close_int
    ma5_min = th.get("ma5_min_close") or close_int
    all3_min = th.get("all_three_min_close") or max(ma10_min, ma5_min)
    s_min = max(10000, ((min(close_int, ma10_min, all3_min) - 2500) // 500) * 500)
    s_max = ((max(close_int, ma10_min, all3_min) + 2500) // 500) * 500
    mid_round = round(((close_int + all3_min) / 2.0) / 500.0) * 500

    presets = [
        (close_int, "昨收附近"),
        (ma10_min, "十日線門檻"),
        (mid_round, f"{mid_round:,}"),
        (ma5_min, "五日線門檻"),
        (all3_min, "三線門檻"),
    ]
    # 去除重複數值並依小到大排序
    seen_lv = set()
    preset_btns = []
    for lv, lbl in sorted(presets, key=lambda x: x[0]):
        if lv in seen_lv:
            continue
        seen_lv.add(lv)
        preset_btns.append(f'<button type="button" data-level="{lv}">{esc(lbl)}</button>')

    scen_html = "".join(
        f'<p><b class="{esc(s["kind"])}">{esc(s["label"])}</b><span>{esc(s["text"])}</span></p>'
        for s in mkt.get("scenarios", [])
    )

    fut_chg = fut.get("night_change", 0)
    fut_verb = "上漲" if fut_chg >= 0 else "下跌"
    fut_pct = fut.get("night_change_pct")
    fut_pct_str = f"{fut_verb} {abs(fut_pct):.2f}%" if fut_pct is not None else ""
    day_diff = (fut.get("night_close") or 0) - (fut.get("day_close") or 0)
    day_diff_txt = f"較日盤收盤{'高' if day_diff >= 0 else '低'} {abs(day_diff):,} 點"

    dropped_val = calc.get("dropped_ma20_value")
    dropped_str = f"{dropped_val:,.2f}" if dropped_val is not None else "—"

    return (
        '<section class="mrSection " id="market">'
        '<div class="mrHeading">'
        f'<p class="eyebrow">TAIWAN　/　{esc(tw_md.replace("/", "."))} 收盤 → {esc(rep_md.replace("/", "."))} 盤前</p>'
        f'<h2>{esc(mkt["headline"])}</h2>'
        f'<p>{esc(mkt["intro"])}</p>'
        "</div>"
        '<div class="catgrid">'
        f'<div class="catbox {dir_class(ms["taiex_change_pct"])}"><span>加權指數</span><strong>{fmt_num(ms["taiex_close"], 2)}</strong><small>{fmt_signed(ms["taiex_change"], 2)} 點　{fmt_signed(ms["taiex_change_pct"], 2)}%</small></div>'
        f'<div class="catbox {dir_class(ms["tpex_change_pct"])}"><span>櫃買指數</span><strong>{fmt_num(ms["tpex_close"], 2)}</strong><small>收{("漲" if (ms["tpex_change_pct"] or 0) >= 0 else "跌")} {abs(ms["tpex_change_pct"] or 0):.2f}%</small></div>'
        f'<div class="catbox {dir_class(ms["tsmc_change_pct"])}"><span>台積電 2330</span><strong>{fmt_num(ms["tsmc_close"], 0)} 元</strong><small>{("上漲" if (ms["tsmc_change"] or 0) >= 0 else "下跌")} {abs(ms["tsmc_change"] or 0):,.0f} 元　{fmt_signed(ms["tsmc_change_pct"], 2)}%</small></div>'
        f'<div class="catbox"><span>新台幣匯率</span><strong>{fmt_num(ms["usd_twd"], 3)}</strong><small>{esc(ms.get("usd_twd_note", ""))}</small></div>'
        "</div>"
        '<div id="settlement" class="close24"><div>'
        f'<p class="eyebrow">TAIEX FUTURES　/　{esc(fut.get("contract", "近月合約"))} · {esc(fut.get("timestamp", ""))}</p>'
        f'<h3>台指期夜盤收 {fut.get("night_close", 0):,} 點，{fut_verb} {abs(fut_chg):,} 點</h3>'
        f'<p>台指期 {esc(tw_md)} 日盤收 {fut.get("day_close", 0):,} 點，結算價為 {fut.get("day_settlement", 0):,} 點。夜盤收盤較結算價{fut_pct_str}，{day_diff_txt}。夜盤漲點不能直接加到加權指數上。今天現貨若收在 {ma10_min:,} 點以上，就能重回十日線。</p>'
        '</div><div class="mrSources">'
        '<a href="https://histock.tw/index-tw/FITXP" target="_blank" rel="noopener noreferrer">HiStock｜台指期夜盤收盤</a>'
        '<a href="https://www.taifex.com.tw/cht/3/futDailyMarketReport" target="_blank" rel="noopener noreferrer">期交所｜期貨每日交易行情</a>'
        '<a href="https://www.taifex.com.tw/cht/3/futDailyMarketExcel" target="_blank" rel="noopener noreferrer">期交所｜日盤結算</a>'
        "</div></div>"
        '<div class="splitboard">'
        + build_taiex_svg(taiex_20d, ms["trend_range_label"], calc["current_ma"])
        + f'<div class="scenario"><h3>研究室觀察｜開盤後看三件事</h3>{scen_html}</div>'
        "</div>"
        '<div id="levels" class="sim21"><div class="simIntro"><div>'
        "<h3>今天收多少，能站回三線？</h3>"
        f"<p>月線扣抵前 20 日首日 {dropped_str} 點。拖動滑桿，試算新收盤價與三條均線的距離。</p>"
        '</div><div class="simValue"><label for="simRange">假設今日收盤</label>'
        f'<output id="simClose" for="simRange">{close_int:,} 點</output></div></div>'
        f'<input type="range" id="simRange" min="{s_min}" max="{s_max}" step="1" value="{close_int}" aria-label="試算今日收盤價">'
        f'<div class="simPresets">{"".join(preset_btns)}</div>'
        '<div id="simResponse" aria-live="polite"></div>'
        f'<p class="hint">門檻取嚴格高於均線的最小整數點。以 {esc(rep_md)} 假設收盤計算，站回十日線要 {ma10_min:,} 點，站回五日線要 {ma5_min:,} 點，三線全過要 {all3_min:,} 點。</p>'
        "</div>"
        '<div class="mrSources">'
        '<a href="https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=html" target="_blank" rel="noopener noreferrer">證交所｜指數日線</a>'
        '<a href="https://www.twse.com.tw/en/exchangeReport/MI_INDEX?response=html&amp;type=ALLBUT0999" target="_blank" rel="noopener noreferrer">證交所｜上市收盤</a>'
        "</div></section>"
    )


def build_policy_section(ms: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    cards = []
    for st in analysis.get("policy", []):
        stamp = st.get("stamp", "")
        tone = st.get("stamp_tone") or ("利多" if "創高" in stamp or "初審" in stamp or "利多" in stamp else "分歧")
        cap = st.get("caption", "").replace(stamp, "").strip()
        ps = "".join(f"<p>{esc(p)}</p>" for p in st.get("paragraphs", []))
        tags = "".join(f'<a href="{esc(l["href"])}">{esc(l["label"])}</a>' for l in st.get("links", []) if not l.get("is_external"))
        srcs = "".join(f'<a href="{esc(l["href"])}" target="_blank" rel="noopener noreferrer">{esc(l["label"])}</a>' for l in st.get("links", []) if l.get("is_external"))
        cards.append(
            '<article class="story">'
            f'<div class="storycap"><small>{esc(cap)}</small><b class="stamp s{esc(tone)}">{esc(stamp)}</b></div>'
            f'<h3>{esc(st.get("title", ""))}</h3>{ps}'
            + (f'<div class="stocktags">{tags}</div>' if tags else "")
            + (f'<div class="mrSources">{srcs}</div>' if srcs else "")
            + "</article>"
        )
    return (
        '<section class="mrSection " id="policy">'
        f'<div class="mrHeading"><p class="eyebrow">TAIWAN　/　{esc(rep_md.replace("/", "."))} 盤前</p><h2>台灣政策與產業數據</h2></div>'
        f'<div class="stories">{"".join(cards)}</div>'
        "</section>"
    )


def build_events_section(ms: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    ev = analysis.get("events", {})
    today_iso = ms["report_date"]
    # 自動濾除早於報告日的過期日程，避免顯示過時行事曆
    days = [d for d in ev.get("calendar_days", []) if (d.get("datetime") or "") >= today_iso]
    rows = []
    for d in days:
        hol = " holiday24" if d.get("is_holiday") else ""
        srcs = "".join(
            f'<a href="{esc(l["href"])}" target="_blank" rel="noopener noreferrer">{esc(l["label"])}</a>'
            for l in d.get("links", [])
            if l.get("is_external")
        )
        rows.append(
            f'<article class="day24{hol}" id="{esc(d.get("id", ""))}">'
            f'<div><time datetime="{esc(d.get("datetime", ""))}">{esc(d.get("date_label", ""))}</time>'
            f'<small>{esc(d.get("weekday", ""))}</small><b>{esc(d.get("status", ""))}</b></div>'
            f'<div><h4>{esc(d.get("title", ""))}</h4><p>{esc(d.get("description", ""))}</p>'
            + (f'<div class="mrSources">{srcs}</div>' if srcs else "")
            + "</div></article>"
        )
    inner = "".join(rows) if rows else '<p class="hint">目前尚未公告新一期法說與休市行程，請參考證交所最新公告。</p>'
    return (
        '<section id="events" class="mrSection calendar24">'
        '<div class="mrHeading"><p class="eyebrow">TWSE　/　台股行事曆</p>'
        "<h2>台股行事曆</h2>"
        "<p>自動僅保留今日起之近期交易、休市、法說與除息重點（交割日依一般股票 T＋2 計算）。</p></div>"
        f'<details class="extra27 fold28"><summary>展開近期台股行事曆（{len(rows)} 筆）</summary>'
        + inner
        + '<p class="hint">法說與除息行程以公司最新公告為準。</p>'
        '<div class="mrSources"><a href="https://www.twse.com.tw/zh/products/system/trading.html?hl=zh-TW" target="_blank" rel="noopener noreferrer">證交所交易日</a><a href="https://report.sasugod.com/calendar" target="_blank" rel="noopener noreferrer">法說行程</a></div>'
        "</details></section>"
    )


def build_odds_section(ms: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    bets = []
    for c in ms.get("odds", []):
        prob = str(c.get("probability", "0%"))
        m = re.search(r"(\d+(?:\.\d+)?)", prob)
        width = min(100.0, max(0.0, float(m.group(1)))) if m else 0.0
        srcs = "".join(
            f'<a href="{esc(l["href"])}" target="_blank" rel="noopener noreferrer">{esc(l["label"])}</a>'
            for l in c.get("links", [])
            if l.get("is_external")
        )
        bets.append(
            "<article>"
            f'<h3>{esc(c.get("question", ""))}</h3>'
            f'<strong>{esc(prob)}</strong>'
            f'<div class="chance27" aria-hidden="true"><i style="width:{width:.0f}%"></i></div>'
            f'<p>{esc(c.get("explanation", ""))}</p>'
            f'<div class="mrSources">{srcs}</div>'
            "</article>"
        )
    macro_cards = "".join(
        f'<div class="catbox {esc(m.get("direction", "") if m.get("direction") != "neutral" else "")}">'
        f'<span>{esc(m.get("label", ""))}</span><strong>{esc(m.get("value", ""))}</strong><small>{esc(m.get("detail", ""))}</small></div>'
        for m in analysis.get("evergreen", {}).get("odds_macro_cards", [])
    )
    return (
        '<section id="odds" class="mrSection odds27">'
        f'<div class="mrHeading"><p class="eyebrow">PREDICTION MARKETS　/　台北 {esc(rep_md.replace("/", "."))} {esc(ms["report_updated_taipei"])} 查閱</p>'
        "<h2>預測市場怎麼押？</h2>"
        "<p>利率、經濟衰退與標普區間合約報價快照，點開查看各題機率與美國通膨／GDP。</p></div>"
        '<details class="extra27 fold28"><summary>展開預測市場押注與美國通膨／GDP</summary>'
        f'<div class="bets27">{"".join(bets)}</div>'
        '<p class="hint">合約的期間和結算條件各不相同，機率不可跨題相加。點平台名稱可查最新成交與規則。</p>'
        f'<div class="catgrid" style="margin-top:1rem">{macro_cards}</div>'
        '<div class="mrSources">'
        '<a href="https://www.bea.gov/index.php/news/2026/personal-income-and-outlays-november-2026" target="_blank" rel="noopener noreferrer">BEA｜物價與消費</a>'
        '<a href="https://www.bea.gov/index.php/news/2026/gdp-third-estimate-industries-corporate-profits-state-gdp-and-state-personal-income-3rd" target="_blank" rel="noopener noreferrer">BEA｜GDP</a>'
        "</div></details></section>"
    )


def build_flows_section(ms: Dict[str, Any]) -> str:
    tw_md = ms["tw_trade_day_md"]
    it = ms["insti_totals_billion"]
    return (
        '<section class="mrSection " id="flows">'
        f'<div class="mrHeading"><p class="eyebrow">INSTITUTIONS　/　{esc(tw_md.replace("/", "."))} 上市全日</p>'
        f'<h2>三大法人上市合計 {fmt_signed(it.get("total"), 2)} 億元</h2>'
        "<p>全日數字含鉅額交易。單日與近五日籌碼方向可能不同，可切換下方法人類別與統計區間比對研究名單個股動向。</p></div>"
        '<div class="catgrid">'
        f'<div class="catbox {dir_class(it.get("total"))}"><span>三大法人合計</span><strong>{fmt_signed(it.get("total"), 2)} 億</strong><small>上市全日</small></div>'
        f'<div class="catbox {dir_class(it.get("foreign"))}"><span>外資及陸資</span><strong>{fmt_signed(it.get("foreign"), 2)} 億</strong><small>不含外資自營商</small></div>'
        f'<div class="catbox {dir_class(it.get("trust"))}"><span>投信</span><strong>{fmt_signed(it.get("trust"), 2)} 億</strong><small>上市全日</small></div>'
        f'<div class="catbox {dir_class(it.get("dealer"))}"><span>自營商</span><strong>{fmt_signed(it.get("dealer"), 2)} 億</strong><small>自行買賣及避險</small></div>'
        "</div>"
        '<div class="mrSources">'
        '<a href="https://www.twse.com.tw/en/fund/BFI82U?response=html&amp;type=day" target="_blank" rel="noopener noreferrer">證交所｜全日金額</a>'
        "</div>"
        '<h3 class="subhead">個股買賣超排行</h3>'
        '<div class="flowbar"><div id="who" class="switcher" role="group" aria-label="法人類別"></div><div id="period" class="switcher" role="group" aria-label="統計區間"></div></div>'
        '<div id="buyers" aria-live="polite"></div>'
        f'<p class="hint">按研究名單淨張數排名。近五日為 {esc(ms["five_day_range_label"])}。資料未齊者不列入分母，各分項四捨五入可能有尾差。</p>'
        '<div class="mrSources">'
        '<a href="https://www.twse.com.tw/rwd/zh/fund/T86?response=html&amp;selectType=ALLBUT0999" target="_blank" rel="noopener noreferrer">證交所｜個股明細</a>'
        f'<a href="https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?date={esc(ms["tw_trade_date"].replace("-", "/"))}&amp;type=Daily&amp;sect=AL&amp;response=json" target="_blank" rel="noopener noreferrer">櫃買中心｜個股明細</a>'
        "</div></section>"
    )


def build_fund_section(ms: Dict[str, Any], stats: Dict[str, Any], stocks: List[Dict[str, Any]]) -> str:
    tw_md = ms["tw_trade_day_md"]
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    mg = ms["margin"]
    bal = mg.get("balance_billion")
    prev_bal = mg.get("prev_balance_billion")
    chg = mg.get("change_billion") or 0.0
    chg_txt = f"上市融資{'增加' if chg >= 0 else '減少'} {abs(chg):.2f} 億元。"
    oi = mg.get("foreign_futures_net_oi")
    oi_lbl = f"淨空 {abs(oi):,} 口" if (oi is not None and oi < 0) else (f"淨多 {oi:,} 口" if oi is not None else "—")

    disp_stocks = [s for s in stocks if s.get("disposition") is True]
    disp_tags = "".join(f'<a href="#stock-{esc(s["code"])}">{esc(s["name"])} {esc(s["code"])}</a>' for s in disp_stocks)
    disp_hint = "、".join(
        f'{s["name"]}（{s.get("dispositionStart") or ""} 至 {s.get("dispositionEnd") or ""}）'
        for s in disp_stocks
    ) or "目前研究名單無處置中個股。"

    return (
        '<section class="mrSection " id="fund">'
        f'<div class="mrHeading"><p class="eyebrow">MARGIN &amp; ALERTS　/　{esc(rep_md.replace("/", "."))} 盤前</p>'
        f"<h2>融資變化與交易限制</h2><p>{esc(chg_txt)}實際注意與處置期間以交易所最新公告為準。</p></div>"
        '<div class="catgrid">'
        f'<div class="catbox "><span>上市融資餘額</span><strong>{fmt_num(bal, 2)} 億</strong><small>前日 {fmt_num(prev_bal, 2)} 億</small></div>'
        f'<div class="catbox "><span>外資台指期</span><strong>{esc(oi_lbl)}</strong><small>{esc(tw_md)} 日盤</small></div>'
        f'<div class="catbox "><span>研究名單注意股</span><strong>{stats["attention"]} 檔</strong><small>{esc(tw_md)} 公告，含興櫃</small></div>'
        f'<div class="catbox "><span>研究名單處置股</span><strong>{stats["disposition"]} 檔</strong><small>{esc(rep_md)} 有效</small></div>'
        "</div>"
        + (f'<div class="stocktags">{disp_tags}</div>' if disp_tags else "")
        + f'<p class="hint">{esc(disp_hint)} 實際期間以交易所公告為準。</p>'
        '<div class="mrSources">'
        '<a href="https://www.twse.com.tw/exchangeReport/MI_MARGN?response=html&amp;selectType=MS" target="_blank" rel="noopener noreferrer">證交所｜融資融券</a>'
        '<a href="https://stockdispose.tw/announcements" target="_blank" rel="noopener noreferrer">注意與處置名單</a>'
        f'<a href="https://www.tpex.org.tw/www/zh-tw/bulletin/disposal?startDate=2026/10/01&amp;endDate={esc(ms["tw_trade_date"].replace("-", "/"))}&amp;response=json" target="_blank" rel="noopener noreferrer">櫃買中心｜處置</a>'
        "</div></section>"
    )


def render_group_card(item: Dict[str, Any], mode: str, max_val: float, is_first: bool) -> str:
    if mode == "ma":
        col3 = f'{item["above_count"]} / {item["sample_count"]}'
        col4_txt = f'{item["above_ratio"]:.1f}%'
        bar_w = min(100.0, max(0.0, item["above_ratio"]))
        members_line = "單日漲跌依序為" + "、".join(
            f'{m["name"]} {fmt_signed(m["day_pct"], 2)}%' for m in item["members_by_day"] if m["day_pct"] is not None
        ) + "。"
    elif mode == "day":
        col3 = f'{item["sample_count"]} 檔'
        col4_txt = f'{fmt_signed(item["day_avg"], 2)}%'
        bar_w = min(100.0, max(0.0, (abs(item["day_avg"]) / (max_val or 1.0)) * 100.0))
        members_line = "單日漲跌依序為" + "、".join(
            f'{m["name"]} {fmt_signed(m["day_pct"], 2)}%' for m in item["members_by_day"] if m["day_pct"] is not None
        ) + "。"
    else:
        col3 = f'{item["sample_count"]} 檔'
        col4_txt = f'{fmt_signed(item["five_avg"], 2)}%'
        bar_w = min(100.0, max(0.0, (abs(item["five_avg"]) / (max_val or 1.0)) * 100.0))
        members_line = "近五日漲跌依序為" + "、".join(
            f'{m["name"]} {fmt_signed(m["five_pct"], 2)}%' for m in item["members_by_five"] if m["five_pct"] is not None
        ) + "。"

    above_txt = ("站上三線的成員有" + "、".join(item["above_names"]) + "。") if item["above_names"] else "目前尚無成員站上三線。"
    srcs = "".join(
        f'<a href="{esc(s["href"])}" target="_blank" rel="noopener noreferrer">{esc(s["label"])}</a>'
        for s in item.get("sources", [])
    )
    open_attr = " open" if is_first else ""
    return (
        f'<details class="rgroup22"{open_attr}>'
        f'<summary class="rg22"><b class="rank22">{item["rank"]}</b><b>{esc(item["name"])}</b>'
        f'<span>{esc(col3)}</span>'
        f'<span class="ratio22">{esc(col4_txt)}<i class="rail22" aria-hidden="true"><i style="width:{bar_w:.2f}%"></i></i></span></summary>'
        '<div class="opinion22">'
        f'<b>單日 {fmt_signed(item["day_avg"], 2)}%　五日 {fmt_signed(item["five_avg"], 2)}%　站上三線 {item["above_count"]}／{item["sample_count"]} 檔</b>'
        f"<p>{esc(above_txt)}</p><p>{esc(members_line)}</p>"
        + (f'<div class="mrSources">{srcs}</div>' if srcs else "")
        + "</div></details>"
    )


def build_groups22_section(ms: Dict[str, Any], g51: Dict[str, Any]) -> str:
    tw_md = ms["tw_trade_day_md"]
    b_ma = g51.get("board_ma", [])
    b_day = g51.get("board_day", [])
    b_five = g51.get("board_five", [])
    max_day = max((abs(x["day_avg"]) for x in b_day), default=1.0)
    max_five = max((abs(x["five_avg"]) for x in b_five), default=1.0)

    lead_ma = b_ma[0]["name"] if b_ma else "各集團"
    lead_day = b_day[0]["name"] if b_day else "各集團"
    lead_five = b_five[0]["name"] if b_five else "各集團"

    ma_cards = "".join(render_group_card(x, "ma", 100.0, i == 0) for i, x in enumerate(b_ma))
    day_cards = "".join(render_group_card(x, "day", max_day, i == 0) for i, x in enumerate(b_day))
    five_cards = "".join(render_group_card(x, "five", max_five, i == 0) for i, x in enumerate(b_five))

    return (
        '<section class="mrSection match22" id="groups22">'
        f'<div class="mrHeading"><p class="eyebrow">TAIWAN GROUPS　/　{esc(tw_md.replace("/", "."))} 收盤</p>'
        f'<h2>{g51.get("total_groups", 51)} 個集團，哪一組最強勢？</h2>'
        f'<p>三線達標家數由{esc(lead_ma)}領先；單日平均漲幅以{esc(lead_day)}居前；近五日均幅由{esc(lead_five)}領跑。展開集團可比對每檔成員。</p></div>'
        '<details class="extra27 groupOpt"><summary>展開集團成員和台股表現</summary>'
        '<div class="switcher rankbar22" role="group" aria-label="選擇集團排名方式">'
        '<button type="button" data-board22="ma" aria-controls="board-ma" aria-pressed="true">三線達標家數</button>'
        '<button type="button" data-board22="day" aria-controls="board-day" aria-pressed="false">單日漲跌</button>'
        '<button type="button" data-board22="five" aria-controls="board-five" aria-pressed="false">近五日漲跌</button>'
        "</div>"
        '<div class="board22" id="board-ma"><p class="hint">家數相同並列，組內再按達標比例排序，顯示至第五名。</p>'
        '<div class="rg22 rhead22"><span>名次</span><span>集團</span><span>站上／樣本</span><span>占比</span></div>'
        f"{ma_cards}</div>"
        f'<div class="board22" id="board-day" hidden><p class="hint">{esc(tw_md)} 收盤相對前收的漲跌幅，成員等權平均。</p>'
        '<div class="rg22 rhead22"><span>名次</span><span>集團</span><span>組內家數</span><span>單日均幅</span></div>'
        f"{day_cards}</div>"
        f'<div class="board22" id="board-five" hidden><p class="hint">{esc(tw_md)} 收盤相對五個交易日前的漲跌幅，成員等權平均。</p>'
        '<div class="rg22 rhead22"><span>名次</span><span>集團</span><span>組內家數</span><span>五日均幅</span></div>'
        f"{five_cards}</div>"
        f'<p class="hint">依集團圖鑑的持股和控制關係整理，股價重算至 {esc(tw_md)}。5、10、20 日線均採未還原收盤。同一家公司可屬於多個集團，樣本小時單檔波動影響較大。</p>'
        '<div class="mrSources">'
        '<a href="https://zhangting-group-radar.hopefulcycle17.chatgpt.site" target="_blank" rel="noopener noreferrer">集團關係圖鑑</a>'
        '<a href="https://www.twse.com.tw/en/exchangeReport/MI_INDEX?response=html&amp;type=ALLBUT0999" target="_blank" rel="noopener noreferrer">上市收盤</a>'
        f'<a href="https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={esc(ms["tw_trade_date"].replace("-", "/"))}&amp;response=json" target="_blank" rel="noopener noreferrer">上櫃收盤</a>'
        "</div></details></section>"
    )


def build_eight_section(ms: Dict[str, Any], seed: Dict[str, Any], sessions: Dict[str, Any]) -> str:
    rep_md = "/".join(str(int(x)) for x in ms["report_date"].split("-")[1:])
    cards = []
    svg_funnel = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18l-7 8v5l-4 2v-7Z"/></svg>'
    for item in seed["us_watchlist"]["eight_showcase"]:
        tk = item["ticker"]
        s = sessions.get(tk, {})
        c = s.get("c")
        pct = s.get("pct")
        ah = s.get("ah") or [c, 0.0, "收盤"]
        url = s.get("ahurl") or s.get("url") or f"https://stockanalysis.com/stocks/{tk.lower()}/"
        cards.append(
            "<article>"
            f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer" class="price24" aria-label="{esc(tk)} 收盤報價，另開視窗">'
            f'<span>{esc(item["name"])} <small>{esc(tk)}</small></span>'
            f'<b class="{sign_class(pct)}">{fmt_signed(pct, 2)}%</b>'
            f'<small>{fmt_num(c, 2)} 美元</small>'
            f'<small>盤後 {fmt_signed(ah[1], 2)}% · {esc(ah[2])}</small>'
            "</a>"
            f'<a class="themeLink24" href="#{esc(item["theme_id"])}" aria-label="{esc(tk)} 對應台股，{esc(item["theme_label"])}">'
            f'<span>{esc(item["theme_label"])}</span>{svg_funnel}</a>'
            "</article>"
        )
    return (
        '<section id="eight" class="mrSection preselect24">'
        f'<div class="mrHeading"><p class="eyebrow">US CLOSE　/　美東 {esc(ms["us_trade_day_md"].replace("/", "."))}</p>'
        "<h2>收盤先看這八檔</h2>"
        f'<p>收盤價以美元計，漲跌幅相對前收。下方盤後漲跌以當日收盤為基準，時間為台灣 {esc(rep_md)}。點公司查報價，點題材看台股。</p></div>'
        f'<div class="tape24">{"".join(cards)}</div>'
        "</section>"
    )


def compute_top3_us_hint(groups: List[Dict[str, Any]]) -> str:
    ranked = []
    for g in groups:
        qs = g.get("quotes") or []
        if g.get("benchmark"):
            qs = [q for q in qs if q[0] == g["benchmark"]]
        if not qs:
            continue
        avg = sum(q[1] for q in qs) / len(qs)
        ranked.append((avg, g["name"], g.get("benchmark")))
    ranked.sort(key=lambda x: -x[0])
    if len(ranked) >= 3:
        def fmt_item(t):
            extra = f"（SpaceX {fmt_signed(t[0], 2)}%）" if t[2] == "SPCX" else f"（{fmt_signed(t[0], 2)}%）"
            return f"{t[1]}{extra}"
        return f"收盤前三名為{fmt_item(ranked[0])}、{fmt_item(ranked[1])}和{fmt_item(ranked[2])}。ABF 採五家晶片商作為需求指標，台灣載板廠的實際股價另計。"
    return "點題材看台股對應清單與美股即時對照。"


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    ms = report["market_summary"]
    stats = report["stats"]
    analysis = report["analysis"]

    rep_date = ms["report_date"]  # YYYY-MM-DD
    rep_dt = datetime.strptime(rep_date, "%Y-%m-%d")
    rep_md = f"{rep_dt.month}/{rep_dt.day}"
    rep_wd_en = WEEKDAY_EN[rep_dt.weekday()]
    rep_wd_zh = WEEKDAY_ZH[rep_dt.weekday()]
    tw_md = ms["tw_trade_day_md"]
    us_md = ms["us_trade_day_md"]

    # 1. 組裝並輸出 docs/assets/market-data.js（100% 相容 window.lab1210）
    lab_payload = {
        "meta": {
            "reportDate": rep_date,
            "reportDay": rep_md,
            "usCloseDay": us_md,
            "usCloseLabel": f"美東 {us_md} 正式收盤",
            "usAfterLabel": f"美股盤後 · 台北 {rep_md}",
            "trendRange": ms["trend_range_label"],
            "fiveDayRange": ms["five_day_range_label"],
            "afterWindowLabel": f"盤後相對正式收盤，台北 {rep_md} 各股成交快照。分數表示有報價檔數／追蹤檔數。",
        },
        "stocks": report["stocks"],
        "groups": report["groups"],
        "tradeDay": tw_md,
        "marketLinks": seed["marketLinks"],
        "method": seed["method"],
        "taiex": report["taiex_20d"],
        "stories": analysis["stories"],
        "week": analysis["week"],
        "pairs": seed["us_watchlist"]["pairs"],
        "usInfo": seed["us_watchlist"]["baseline_usInfo"],
        "stats": stats,
        "sessions": report["sessions"],
        "opticSectors": seed["opticSectors"],
        "quoteOnly": report.get("quote_only", []),
        "directPeers": seed["us_watchlist"]["directPeers"],
        "groupPeers": seed["us_watchlist"]["groupPeers"],
        "intraday": {},
        "chipPolicy": analysis["evergreen"]["chip_law"]["chip_policy"],
        "nvidiaSegments": seed["nvidiaSegments"],
        "activity28": report.get("activity28", {}),
        "intl28": analysis.get("international", {}).get("intl28", []),
    }
    market_js_str = "window.lab1210=" + json.dumps(lab_payload, ensure_ascii=False, separators=(",", ":")) + ";"
    (ASSETS_DIR / "market-data.js").write_text(market_js_str, encoding="utf-8")

    # 2. 載入模板骨架（優先 templates/base.html，次選 raw_source.html）
    tpl_path = TEMPLATE_PATH if TEMPLATE_PATH.exists() else FALLBACK_RAW_PATH
    doc = tpl_path.read_text(encoding="utf-8")
    asset_ver = rep_date.replace("-", "")
    doc = doc.replace("{{ASSET_VER}}", asset_ver)

    # 更新 <title> 與 <meta name="description">
    hero = analysis["hero"]
    doc = re.sub(
        r"<title>.*?</title>",
        f"<title>{esc(rep_md)} 每日研究室｜{esc(hero['sub_headline'])}｜漲婷寶寶</title>",
        doc,
        count=1,
        flags=re.S,
    )
    doc = re.sub(
        r'<meta name="description" content="[^"]*">',
        f'<meta name="description" content="漲婷寶寶每日研究室｜{esc(rep_md)} 盤前。{esc(hero["intro_1"])} {esc(hero["intro_2"])}">',
        doc,
        count=1,
    )

    # 更新 Hero 區塊
    hero_html = (
        '<section class="hero mondayHero" aria-labelledby="lab-title">'
        '<div class="heroArt" aria-hidden="true"></div>'
        '<div class="wrap heroIn"><div class="heroText">'
        f'<p class="kicker"><i></i><time datetime="{esc(rep_date)}">{rep_dt.strftime("%Y.%m.%d")}　{rep_wd_en}　台股盤前</time></p>'
        f'<h1 id="lab-title">漲婷寶寶 每日研究室<span>{esc(hero["sub_headline"])}</span></h1>'
        f'<p class="intro"><span>{esc(hero["intro_1"])}</span><span>{esc(hero["intro_2"])}</span></p>'
        '<div class="heroActions">'
        '<a href="#strength" class="pillhero">強勢股</a>'
        '<a href="#overnight" class="secondaryHero">隔日沖分點</a>'
        '<a href="#daytrade" class="secondaryHero">高當沖率</a>'
        '<a href="#world" class="secondaryHero">美股收盤</a>'
        '<a href="#market" class="secondaryHero">台股盤前</a>'
        '<a href="#companies" class="secondaryHero">個股新聞</a>'
        '<a href="#international" class="secondaryHero">國際多空</a>'
        '<a href="#flows" class="secondaryHero">法人買賣超</a>'
        '<a href="#stocks" class="secondaryHero">個股選股</a>'
        "</div></div></div></section>"
    )
    doc = replace_tag_block(doc, r'<section class="hero mondayHero"[^>]*>', "</section>", hero_html)

    # 更新 .reportMeta
    meta_html = (
        '<div class="reportMeta">'
        f'<span>{esc(rep_md)} {rep_wd_zh}盤前版 · 台灣 {esc(ms["report_updated_taipei"])} 更新'
        f'<small><span>美股 {esc(us_md)} 收盤</span>　<span>美股盤後快照 {esc(rep_md)}</span>　<span>台股與法人 {esc(tw_md)} 收盤</span></small></span>'
        '<button type="button" id="print-report">列印報告</button></div>'
    )
    doc = replace_tag_block(doc, r'<div class="reportMeta">', "</div>", meta_html)

    # 更新各主要靜態區塊（已移除過時/重複之 #policy/#ant/#satellite/#chip-law/#yearend）
    doc = replace_tag_block(doc, r'<section class="mrSection "\s+id="world">', "</section>", build_world_section(ms, analysis))
    doc = replace_tag_block(doc, r'<section id="eight"[^>]*>', "</section>", build_eight_section(ms, seed, report["sessions"]))
    doc = replace_tag_block(doc, r'<section class="mrSection "\s+id="market">', "</section>", build_market_section(ms, report["taiex_20d"], analysis))
    doc = replace_tag_block(doc, r'<section class="mrSection ed28"\s+id="weekend">', "</section>", build_weekend_section(ms, analysis))
    doc = replace_tag_block(doc, r'<section class="mrSection ed28"\s+id="strength">', "</section>", build_strength_section(ms, report.get("strength", {})))
    doc = replace_tag_block(doc, r'<section class="mrSection ed28"\s+id="overnight">', "</section>", build_overnight_section(ms, report.get("overnight", {})))
    doc = replace_tag_block(doc, r'<section class="mrSection ed28"\s+id="daytrade">', "</section>", build_daytrade_section(ms, report.get("daytrade", {}), report["stocks"]))
    doc = replace_tag_block(doc, r'<section class="mrSection ed28"\s+id="international">', "</section>", build_international_section(ms, analysis, report["stocks"]))
    doc = replace_tag_block(doc, r'<section class="mrSection "\s+id="flows">', "</section>", build_flows_section(ms))
    doc = replace_tag_block(doc, r'<section class="mrSection "\s+id="fund">', "</section>", build_fund_section(ms, stats, report["stocks"]))
    doc = replace_tag_block(doc, r'<section class="mrSection match22"\s+id="groups22">', "</section>", build_groups22_section(ms, report["taiwan_groups_51_ranked"]))
    doc = replace_tag_block(doc, r'<section class="mrSection "\s+id="ces">', "</section>", build_ces_section(ms, seed, report["stocks"], report.get("quote_only", [])))
    doc = replace_tag_block(doc, r'<section class="mrSection ed28"\s+id="analysts">', "</section>", build_analysts_section(ms, analysis))
    doc = replace_tag_block(doc, r'<section id="odds"[^>]*>', "</section>", build_odds_section(ms, analysis))
    doc = replace_tag_block(doc, r'<section id="events"[^>]*>', "</section>", build_events_section(ms, analysis))

    # 更新 #companies 日期與則數文字
    story_cnt = len(analysis["stories"])
    doc = re.sub(
        r'(<section class="mrSection " id="companies">.*?<p class="eyebrow">).*?(</p>.*?<p>)共 \d+ 則(.*?</p>)',
        rf'\g<1>STOCK NEWS　/　{esc(tw_md.replace("/", "."))} 盤後至 {esc(rep_md.replace("/", "."))} 盤前\g<2>共 {story_cnt} 則\g<3>',
        doc,
        count=1,
        flags=re.S,
    )
    doc = re.sub(
        r'<p class="tl-news-note">.*?</p>',
        f'<p class="tl-news-note">股價與法人買賣超為 {esc(tw_md)} 收盤資料，時間早於盤後公告。</p>',
        doc,
        count=1,
    )

    # 更新 #stocks 內日期、排行前三名提示與覆蓋說明
    doc = re.sub(r'<span class="asof">台股 [^<]+</span>', f'<span class="asof">台股 {esc(tw_md)} 收盤</span>', doc, count=1)
    doc = re.sub(
        r'(<details class="methods ranks" id="ranking"><summary>美股題材排行 · 26 組追蹤</summary><p class="hint">).*?(</p>)',
        rf"\g<1>{esc(compute_top3_us_hint(report['groups']))}\g<2>",
        doc,
        count=1,
        flags=re.S,
    )
    doc = re.sub(
        r'<button data-us-mode="current"[^>]*>.*?</button><button data-us-mode="after"[^>]*>.*?</button>',
        f'<button data-us-mode="current" aria-pressed="true">美股 {esc(us_md)} 收盤</button><button data-us-mode="after" aria-pressed="false">{esc(rep_md)} 盤後</button>',
        doc,
        count=1,
    )
    doc = re.sub(
        r'<p class="dtmuted coverage">.*?</p>',
        (
            f'<p class="dtmuted coverage">共 {stats["n"]} 檔，{esc(tw_md)} 有 {stats["prices"]} 檔有效成交／收盤。'
            f'{stats["ma"]} 檔可判定三線，{stats["buy"]} 檔有法人資料。注意股採 {esc(tw_md)} 公告，處置以 {esc(rep_md)} 有效期間為準。</p>'
        ),
        doc,
        count=1,
    )

    # 更新 legal 聲明與 footer（連結至前期歷史快照）
    existing_archives = sorted(p.name for p in ARCHIVE_DIR.glob("*.html") if p.name != f"{rep_date}.html")
    prev_link = (
        f'<a href="archive/{esc(existing_archives[-1])}">前期報告（{esc(existing_archives[-1].replace(".html", ""))}）</a>'
        if existing_archives
        else f'<a href="archive/{esc(rep_date)}.html">當日封存版</a>'
    )
    doc = re.sub(
        r'<p class="hint legal">.*?</p>',
        f'<p class="hint legal">本頁於 {rep_dt.strftime("%Y/%m/%d")} 台灣時間 {esc(ms["report_updated_taipei"])} 更新，時間均依各欄標示。報價不會自動更新。情境分析供研究參考，成交與公告以交易所及公司資料為準。</p>',
        doc,
        count=1,
    )
    doc = re.sub(
        r"<footer>.*?</footer>",
        f'<footer><span><b>漲婷寶寶研究室</b>　{rep_dt.strftime("%Y.%m.%d")}</span>{prev_link}<a href="#market">重讀盤勢</a><a href="#top">回到頁首</a></footer>',
        doc,
        count=1,
        flags=re.S,
    )

    # 3. 寫出 docs/index.html
    index_path = DOCS_DIR / "index.html"
    index_path.write_text(doc, encoding="utf-8")

    # 4. 寫出獨立可瀏覽之歷史快照 docs/archive/YYYY-MM-DD.html（內嵌當日 window.lab1210 資料並調整相對路徑）
    archive_doc = doc
    archive_doc = archive_doc.replace('href="assets/', 'href="../assets/')
    archive_doc = archive_doc.replace('src="assets/', 'src="../assets/')
    archive_doc = archive_doc.replace('href="nvidia-taiwan.html"', 'href="../nvidia-taiwan.html"')
    archive_doc = archive_doc.replace('href="archive/', 'href="./')
    # 將外部 market-data.js 替換為當日內嵌快照，確保歷史頁不會被未來每日更新覆蓋
    archive_doc = re.sub(
        r'<script defer src="\.\./assets/market-data\.js(?:\?[^"]*)?"></script>',
        f"<script>{market_js_str}</script>",
        archive_doc,
        count=1,
    )
    archive_file = ARCHIVE_DIR / f"{rep_date}.html"
    archive_file.write_text(archive_doc, encoding="utf-8")

    # 5. 限制 docs/archive/ 最多保留最近 30 份快照
    all_archives = sorted(ARCHIVE_DIR.glob("*.html"))
    pruned = 0
    if len(all_archives) > MAX_ARCHIVES:
        for old_p in all_archives[:-MAX_ARCHIVES]:
            old_p.unlink(missing_ok=True)
            pruned += 1

    print(f"Built {index_path} ({index_path.stat().st_size:,} bytes)")
    print(f"Built {ASSETS_DIR / 'market-data.js'} ({(ASSETS_DIR / 'market-data.js').stat().st_size:,} bytes)")
    print(f"Saved archive {archive_file} ({archive_file.stat().st_size:,} bytes) | total archives={min(len(all_archives), MAX_ARCHIVES)}, pruned={pruned}")


if __name__ == "__main__":
    main()
