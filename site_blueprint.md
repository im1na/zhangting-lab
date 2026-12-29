# 漲婷寶寶 每日研究室（2026/12/24 盤前版）架構逆向與備份報告

> **目標網址**：`https://zhangting-cyber-research.hopefulcycle17.chatgpt.site/`  
> **報告版本**：12/24 週四盤前版（台灣時間 06:04 更新；美股 12/23 收盤、盤後至 05:56；台股與法人 12/23 收盤）  
> **備份與逆向產出檔案**：
> - `raw_source.html`（94,092 bytes）：`curl -L`（模擬標準桌面瀏覽器 User-Agent）下載之最原始 HTML。
> - `rendered_dom.html`（156,626 bytes）：無頭 Chrome 執行完整前端 JS 並展開個股詳情彈窗（`#stock-2330` 台積電）後的完整渲染 DOM（同步透過互動瀏覽器實測確認全部動態區塊與滑桿互動）。
> - `site_assets/`：全站 6 支外部 JS 腳本完整原檔（核心資料庫 `market1224.js` 616,667 bytes、選股引擎 `selector1224.js` 32,802 bytes、`daily1224.js` 9,185 bytes、`brand.js` 5,147 bytes、`alerts1217.js` 607 bytes、`topics1222.js` 354 bytes）。
> - `parse_archive.py`：純 Python 3 標準函式庫解析器，同時讀取 `raw_source.html`、`rendered_dom.html` 與 `site_assets/*.js`。
> - `full_archive.json`（約 3.28 MB）：包含 23 個目錄區塊完整逐字內容與結構化資料、2,692 筆（1,985 個不重複 URL、307 個網域）外部來源表、完整 `window.lab1210` 304 檔股池資料庫與所有互動運算邏輯原始碼。

---

## 一、全站技術架構總覽（Static HTML + Client-Side JSON Hydration）

本網站為**靜態單頁架構（無後端即時 API 呼叫）**，所有盤前快照資料已預先編譯進單一前端資料檔 `market1224.js`（掛載於全域物件 `window.lab1210`），載入流程如下：

1. **靜態 HTML 層（`raw_source.html`）**：直接內嵌無須動態篩選的編輯部內容（美股指數、台股盤前指數與 20 日走勢 SVG、台指期夜盤、台股行事曆、台灣政策與數據、Anthropic、SpaceX 與輝達六大供應鏈表、晶片管制主文、預測市場、2027 法人展望與 8 大題材、三大法人總額、融資/處置摘要、51 集團三種排行表、美股收盤八檔）。
   - `raw_source.html` 內唯一內嵌的 inline `<script>` 僅為 Cloudflare 監測腳本（`window.__CF$cv$params`），**不含業務資料**。
2. **資料與引擎層（6 支 `defer` JS）**：
   - `market1224.js?v=24.4`（616 KB）：儲存 `window.lab1210` 完整 JSON（304 檔台股、26 組美股題材、20 日加權收盤陣列 `taiex`、10 則個股新聞 `stories`、晶片管制 11 檔情境 `chipPolicy`、134 檔美股收盤與盤後快照 `sessions`、107 檔 `usInfo`、45 組直接對照 `directPeers`、20 組群組對照 `groupPeers`、61 組 `pairs`、20 個官方查詢連結 `marketLinks` 與方法論 `method`）。
   - `selector1224.js?v=24.4`（32.8 KB）：負責美股題材排行（`#rankRows`）、304 檔個股選股器（`#metrics`、`#focusTabs`、`#themeMenu`、`#stocklist`、`#methods`）、個股詳情彈窗（`<dialog id="detail">`）與 Hash 路由（含 `#leo`、`#cybersecurity`、`#stock-XXXX`）。
   - `daily1224.js?v=24.4`（9.2 KB）：負責個股新聞（`#stocknews`）、法人買賣超排行（`#buyers`）、大盤三線試算滑桿（`#simResponse`）、晶片管制個股卡片（`#lawCards`）與收盤八檔跳轉連動。
   - `topics1222.js?v=64c`（354 B）：負責台股 51 集團三榜切換（`#board-ma` / `#board-day` / `#board-five`）。
   - `brand.js`（5.1 KB）與 `alerts1217.js`（607 B）：導覽選單開合、Esc 關閉及相容篩選元件。

---

## 二、全站 23 個目錄模組的欄位結構

網站頂部目錄 `<div class="jumpgrid" id="jump">` 共定義 **23 個錨點模組**（其中 15 個為獨立 `<section>`、5 個為巢狀子區塊 `<div>`、1 個為 `<details>`、2 個為虛擬 Hash 路由 `#leo` / `#cybersecurity`）：

| # | Anchor ID | 目錄名稱 | 渲染方式 | 資料來源 / 關鍵 DOM | 核心欄位結構 |
|---:|---|---|---|---|---|
| 01 | `#world` | 美股收盤 | 靜態 HTML | `<section id="world">` | `eyebrow`、`h2`、導言、`catgrid`（費半/那指/標普/道瓊：指數、漲跌點、漲跌幅）、`mrSources`、折疊 `<details>` 原油（WTI/Brent）與 VIX 兩則新聞卡片 |
| 02 | `#market` | 台股盤前 | 靜態 + 巢狀互動 | `<section id="market">` | `catgrid`（加權指數、櫃買指數、台積電 2330、新台幣匯率）、20 日收盤 SVG 走勢圖（`polyline` + 區間高低 + 5/10/20 日均線）、研究室三情境觀察（低點／回穩／擴散） |
| 03 | `#settlement` | 台指期夜盤 | 靜態 HTML（`#market` 內） | `<div id="settlement">` | 合約期別（1 月合約 05:00）、夜盤收盤 38,162（+798 點 / +2.14%）、日盤收盤與結算價對照、現貨重回十日線門檻提示、3 筆官方/行情來源 |
| 04 | `#levels` | 大盤三線試算 | **JS 動態計算**（`#market` 內） | `<div id="levels">` + `#simRange` + `#simResponse` | 滑桿（35,000–41,000，step=1，預設 37,271）、5 顆預設門檻按鈕（`data-level`）、即時輸出 5/10/20 日線數值與距三線差距（讀取 `lab.taiex`） |
| 05 | `#events` | 台股行事曆 | 靜態 HTML | `<section id="events">`（`#agenda-1224` 至 `#agenda-0101`） | 分「本週／下週」共 6 個交易與休市日卡片（`datetime`、星期、開市/休市狀態、`holiday24` 樣式、事件標題、0056 換股/法說/除息/T+2 交割說明、`mrSources`） |
| 06 | `#companies` | 個股新聞 | **JS 動態渲染** | `<section id="companies">` + `#newsfilter` + `#stocknews` | 4 顆情緒篩選鈕（全部/利多/利空/分歧）、10 則 `lab.stories` 卡片（`key`、`sector`、`tone`、`title`、`body`、三面向 `up`利多/`dn`風險/`watch`追蹤、相關個股漲跌與法人買賣超小表、`mrSources`、折疊收盤報價來源、選股跳轉標籤） |
| 07 | `#policy` | 台灣政策與數據 | 靜態 HTML | `<section id="policy">` | 3 則政策／總經故事卡片（國安基金上限擬提高至 1 兆元、11 月工業與製造業生產創高、11 月外銷訂單年增 79.4% 與美銀下調載板預估），含 `stamp`、導言、`stocktags`、`mrSources` |
| 08 | `#ant` | Anthropic | 靜態 HTML | `<section id="ant">` | ANT 股價與市值摘要、傑富瑞目標價觀點、`mrNote`（Opus 5.6 單位算力成本試算分析）、`stocktags`（`#cloud`、`#ai-server`）、3 筆來源 |
| 09 | `#satellite` | SpaceX | 靜態 HTML | `<section id="satellite">` | SPCX 股價表現與傳聞 2,500 億美元輝達晶片採購摘要、內嵌 `#huang`、低軌衛星區分提示、`#leo` 跳轉、5 筆來源 |
| 10 | `#huang` | 輝達供應鏈 | 靜態 HTML（`#satellite` 內） | `<div id="huang">` | 6 大供應鏈環節列（晶片與封測、載板與板材、封裝設備、伺服器整合、電源與散熱、光通訊與互連），每列附台股 `#stock-XXXX` 彈窗連結，底部導向 `#nvidia`（42 檔）與 `nvidia-taiwan.html` |
| 11 | `#leo` | 低軌衛星 | **虛擬 Hash 路由** | `selector1224.js` `hashUpdate()` -> `#stocks` | 切換選股器至 `id="leo"`（43 檔台股），美股標竿僅採 `SPCX`（其餘 8 檔收折於 `otherLeo`），細分 8 環節：衛星 PCB、專用材料、射頻光學、地面設備、機構線束、半導體、電源、通訊服務 |
| 12 | `#chip-law` | 晶片管制 | 靜態 + 巢狀動態 | `<section id="chip-law">` | 《出口管制現代化法案》白宮 1/1 期限分析、`note24`（許可證、設備清單、中國稀土反制）、3 筆路透／經濟日報來源、跳轉 `#item-server24` 與 `#item-dram24` |
| 13 | `#chip-impact` | 晶片股情境 | **JS 動態渲染**（`#chip-law` 內） | `<div id="chip-impact">` + `#lawFilters` + `#lawCards` | 來源 `lab.chipPolicy`：共 11 檔（7 檔台股：2330/2317/2382/2449/3037/3189/3711；4 檔美股：NVDA/ASML/AMAT/LRCX），依供應鏈分類篩選（焦點/伺服器/封裝測試/ABF載板/設備商/全部），每張卡含 `view` 立場、`angle` 核心問題、`up` 利多、`dn` 利空、`watch` 追蹤與原始來源 |
| 14 | `#yearend` | 2027 法人展望 | 靜態 HTML | `<section id="yearend">` | 雙欄對比「美股（5 家：JPM、Jefferies、Goldman、MS、UBS）」與「台股（5 家：富邦、兆豐、摩根資產、大都會投信、MS GDP）」，前 2 家直顯、後 3 家折疊於 `<details class="extra27">`，每卡含機構/分析師、發布日連結、目標點位/獲利預估與摘要 |
| 15 | `#themes27` | 2027 題材 | 靜態 HTML（`#yearend` 內） | `<div id="themes27">` | 8 組折疊 `<details class="ideas27">`（客製晶片與先進封裝、電網/供電與散熱、高速光通訊與矽光子、記憶體供需分歧、載板/玻纖布與高階板材、低軌衛星、人形機器人、AI 代理與身分安全），各含機構/日期、理由、對應題材選股連結與研究來源 |
| 16 | `#odds` | 預測市場 | 靜態 HTML | `<section id="odds">` | 4 張押注進度條卡片（1/27 升息一碼 88%、2027 升息兩次 39%、美國連兩季衰退 29%、標普年底 7,800–7,999.99 11%），附 Kalshi / Polymarket 連結；下方折疊 `<details>` 顯示 11 月 PCE、核心 PCE、Q3 GDP 終值、10 年期美債殖利率 |
| 17 | `#flows` | 法人買賣超 | 靜態 + **JS 動態排行** | `<section id="flows">` + `#who` + `#period` + `#buyers` | 上半部 4 張上市全日金額 `catbox`（三大法人 −49.49 億、外資 +104.37 億、投信 −95.12 億、自營商 −58.75 億）；下半部由 `daily1224.js` 動態運算 4 類法人 × 2 區間（12/23 單日／近五日）之買超占比圓餅、買超卻收跌檔數、買超與賣超前五名 |
| 18 | `#fund` | 處置與融資 | 靜態 HTML | `<section id="fund">` | 4 張統計卡（上市融資餘額 4,202.30 億、外資台指期淨空 98,603 口、注意股 21 檔、處置股 6 檔）+ 6 檔處置股跳轉標籤（鑫創 3259、智通* 8932、其陽 3564、全景軟體 8272、普鴻 6590、萊德光電-KY 7717）與處置到期日說明 |
| 19 | `#groups22` | 台股集團 | 靜態 HTML + **JS 頁籤切換** | `<section id="groups22">` + `#board-ma` / `#board-day` / `#board-five` | 折疊區內含 51 集團之 3 種排行榜切換（`topics1222.js`）：三線達標家數（並列取至第 5 名共 12 集團）、單日等權均幅前 5 名、近五日等權均幅前 5 名；展開單一集團列示三線達標名單、全體成員漲跌幅與財報／官網持股依據 |
| 20 | `#eight` | 收盤八檔 | 靜態 HTML + JS 連動 | `<section id="eight">` | 8 檔焦點美股卡片（NVDA、AVGO、TSM、MU、ANT、SPCX、AMD、SNDK），各含收盤價、收盤漲跌幅、台北盤後漲跌幅與快照時間、Stock Analysis 連結，以及連動選股器的題材篩選鍵（`daily1224.js` 攔截點擊並切回正式收盤模式） |
| 21 | `#ranking` | 美股題材排行 | **JS 動態計算**（`#stocks` 內） | `<details id="ranking">` + `#rankRows` | 追蹤 26 組美股題材（25 組可排名，`wafer` 矽晶圓缺報價排除），支援「美股 12/23 收盤」與「12/24 盤後」雙時段切換（並同步鏡像至 `#inlineSessions`） |
| 22 | `#stocks` | 個股選股 | **JS 動態選股引擎** | `<section id="stocks">`（`#metrics`、`#focusTabs`、`#themeMenu`、`#subsectors`、`#stocklist`、`#pager`、`#methods`） | 304 檔台股研究池（27 組題材）、5 顆總覽指標卡、13 顆焦點題材鍵、產品細分篩選、搜尋框、5 種排序、7 種技術／警示標籤、3 項基本面勾選、分頁列表、方法論折疊區與點擊展開之 `<dialog id="detail">` |
| 23 | `#cybersecurity` | 一般資安選股 | **虛擬 Hash 路由** | `selector1224.js` `hashUpdate()` -> `#stocks` | 切換選股器至 `id="cybersecurity"`（28 檔台股，自動排除具 `pqc` 標籤之量子資安股），細分 4 環節：監控應變、網安設備、防護軟體、身分安全；美股對照 CRWD/PANW/FTNT/S/ZS/NET/OKTA |

### 附：`window.lab1210.stocks[]` 單檔個股 JSON Schema 與 `<dialog id="detail">` 彈窗結構

- **個股資料庫核心欄位（304 檔，上市 183 / 上櫃 109 / 興櫃 12）**：
  - 識別與分類：`code`、`name`、`market`、`groups[]`、`segments{}`、`secondarySegments{}`、`aliases[]`、`observation[]`、`nvBasis`、`robotStage`、`robotRole`、`robotOrder`、`eyewearStage`、`opticArea`、`roles{}`、`roleSources{}`、`sourceNotes[]`
  - 行情與均線：`close`、`open`、`high`、`low`、`volLots`、`changePct`、`nextLimit`、`limitUp`、`ma5`、`ma10`、`ma20`、`trend[20]`（11/26–12/23）、`above`、`staticTarget`、`gap`、`gapPct`、`near5`、`near10`、`justAbove`、`lastTraded`、`maNote`
  - 基本面與估值：`revenue`、`revenueYearMonth`（`2026-11`）、`mom`、`yoy`、`revenueHigh`、`revenueBasis`、`revenueAnnounced`、`revenueSource`、`highSource`、`eps`、`epsH1`、`monthlyEPS`、`epsSource`、`pbr`、`pbrBase`、`pbrTime`、`pbrURL`
  - 籌碼與交易警示：`foreignLots`、`trustLots`、`dealerLots`、`totalLots`、`foreignFive`、`trustFive`、`dealerFive`、`totalFive`、`flowLink`、`priceURL`、`attention`、`disposition`、`dispositionStart`、`dispositionEnd`
- **點擊股名展開之 `<dialog id="detail">`（`#detailbody`）7 大區段**：
  1. 標頭與股價狀態（代號、市場別、收盤價、漲跌幅、三線達標/差距徽章、漲停/注意/處置徽章）
  2. 晶片管制案情境卡（若屬 `lab.chipPolicy.impact` 內之 7 檔台股則顯示）
  3. 台股業務與題材查核卡（`verified21`，逐題材附原始查核來源連結）
  4. 20 日收盤走勢 SVG 折線圖 + 5/10/20 日均線數值與突破目標價差提示
  5. 美股直接對照（讀取 `lab.directPeers[code]`）+ 本期相關新聞連結 + 近期媒體報導折疊
  6. 營收與估值（11 月營收、MoM、YoY、是否創高、2026 前三季/半年報 EPS、自結月 EPS、12/23 PBR）
  7. 籌碼與公告（12/23 單日與近五日三大法人買賣超張數；注意股與處置起迄狀態；底部 8–10 個原始查核連結）

---

## 三、所有真實資料來源網址總表

經由 `parse_archive.py` 同時解析 `raw_source.html`、`rendered_dom.html` 與 `market1224.js`，全站共萃取 **2,692 筆外部連結出現紀錄**，去重後計 **1,985 個不重複外部 URL**，涵蓋 **307 個網域**（其中包含數百筆個股官網年報／法說簡報與新聞查核 URL，完整 1,985 筆明細皆收錄於 `full_archive.json` 的 `external_links.sources_by_domain`）。以下為按類別整理之核心真實資料來源總表：

### 1. 官方交易所、政府與法規 OpenAPI / 公告端點

| 用途 | 單位 | 真實資料來源網址 |
|---|---|---|
| 加權指數 5 分鐘 / 日線歷史 | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=html` |
| 上市每日收盤行情（不含權證） | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/en/exchangeReport/MI_INDEX?response=html&type=ALLBUT0999` |
| 上市三大法人個股買賣超明細 (T86) | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/rwd/zh/fund/T86?response=html&selectType=ALLBUT0999` |
| 上市三大法人全日買賣金額 (BFI82U) | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/en/fund/BFI82U?response=html&type=day` |
| 上市融資融券餘額彙總 (MI_MARGN) | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/exchangeReport/MI_MARGN?response=html&selectType=MS` |
| 上市每日注意股 JSON | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/rwd/zh/announcement/notice?startDate=20261223&endDate=20261223&response=json` |
| 上市處置股公告 JSON | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/rwd/zh/announcement/punish?startDate=20261001&endDate=20261223&response=json` |
| 上市個股本益比／殖利率／PBR JSON | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date=20261223&selectType=ALL&response=json` |
| 上市公司月營收 OpenAPI | 台灣證券交易所 OpenAPI | `https://openapi.twse.com.tw/v1/opendata/t187ap05_L` |
| 證交所交易時間／交割制度／休市公告 | 台灣證券交易所 (TWSE) | `https://www.twse.com.tw/zh/products/system/trading.html?hl=zh-TW`<br>`https://wwwc.twse.com.tw/zh/clearing/clearing/features.html`<br>`https://www.twse.com.tw/zh/announcement/announcement/detail.html?1406F680F50611F19A80005056BE3760=`<br>`https://www.twse.com.tw/zh/announcement/announcement/detail.html?9FCECE8DFAC711F19A80005056BE3760=` |
| 上櫃每日收盤行情 JSON | 證券櫃檯買賣中心 (TPEx) | `https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date=2026/12/23&response=json` |
| 上櫃三大法人個股買賣超 JSON | 證券櫃檯買賣中心 (TPEx) | `https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?date=2026/12/23&type=Daily&sect=AL&response=json` |
| 上櫃每日注意股 JSON | 證券櫃檯買賣中心 (TPEx) | `https://www.tpex.org.tw/www/zh-tw/bulletin/attention?startDate=2026/12/23&endDate=2026/12/23&response=json` |
| 上櫃處置股公告 JSON | 證券櫃檯買賣中心 (TPEx) | `https://www.tpex.org.tw/www/zh-tw/bulletin/disposal?startDate=2026/10/01&endDate=2026/12/23&response=json` |
| 上櫃個股本益比／PBR JSON | 證券櫃檯買賣中心 (TPEx) | `https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate?date=2026/12/23&response=json` |
| 上櫃公司月營收 OpenAPI | 櫃買中心 OpenAPI | `https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O` |
| 資通訊安全產業鏈名單 | 櫃買中心產業價值鏈資訊平台 | `https://ic.tpex.org.tw/introduce.php?ic=5500` |
| 公開資訊觀測站（月營收查詢） | MOPS | `https://mops.twse.com.tw/mops/#/web/t05st10` |
| 台指期每日行情／日盤結算／週選 | 台灣期貨交易所 (TAIFEX) | `https://www.taifex.com.tw/cht/3/futDailyMarketReport`<br>`https://www.taifex.com.tw/cht/3/futDailyMarketExcel`<br>`https://www.taifex.com.tw/cht/2/tXO` |
| 國安基金修法初審會議資料 | 立法院議事暨公報資訊網 | `https://ppg.ly.gov.tw/ppg/sittings/2026121897/details?meetingDate=115%2F12%2F23` |
| 11 月工業生產與外銷訂單統計 | 經濟部 (MOEA) | `https://www.moea.gov.tw/Mns/populace/news/News.aspx?kind=1&menu_id=40&news_id=124932`<br>`https://www.moea.gov.tw/Mns/populace/news/wHandNews_File.ashx?file_id=129566` |
| 景氣燈號發布 | 國發會 (NDC) | `https://www.ndc.gov.tw/` |
| 美國 PCE 物價與第三季 GDP 終值 | 美國經濟分析局 (BEA) | `https://www.bea.gov/index.php/news/2026/personal-income-and-outlays-november-2026`<br>`https://www.bea.gov/index.php/news/2026/gdp-third-estimate-industries-corporate-profits-state-gdp-and-state-personal-income-3rd` |
| 輝達 Q3 FY27 CFO 財測檔案 | 美國 SEC EDGAR | `https://www.sec.gov/Archives/edgar/data/1045810/000104581026000088/q3fy27cfocommentary.htm` |
| 《出口管制現代化法案》第 3 條原文 | 美國 GovInfo (S.6088) | `https://www.govinfo.gov/content/pkg/BILLS-119s6088es/xhtml/BILLS-119s6088es.html` |
| 美股休市與提早收盤行事曆 | 紐約證券交易所 (NYSE) | `https://www.nyse.com/trade/hours-calendars` |
| VIX 波動率指數 | Cboe | `https://www.cboe.com/tradable-products/vix/` |

### 2. 行情、籌碼、估值、法說與預測市場平台（高頻結構化資料源）

| 網域 | 收錄 URL 數 | 實際用途與代表性端點 |
|---|---:|---|
| `stockanalysis.com` | 838 | 美股 134 檔收盤／盤後報價（`/stocks/{ticker}/`、`/history/`）及台股 287 檔歷史日線與 284 檔 PBR 估值（`/quote/{tpe\|tpex}/{code}/history/`、`/statistics/`） |
| `histock.tw` | 310 | 台指期夜盤收盤（`https://histock.tw/index-tw/FITXP`）、277 檔個股三大法人籌碼（`https://histock.tw/stock/chips.aspx?no={code}`）及部分營收／EPS 查核 |
| `www.wantgoo.com` | 100 | 部分個股營收／基本面／產業查核來源 |
| `www.moneydj.com` + `m.moneydj.com` | 92 | 台股公司業務 Wiki、除息公告（如環球晶）、貝萊德 2027 展望等產業新聞 |
| `goodinfo.tw` | 40 | 個股 K 線、營收創高歷史圖（`ShowSaleMonChart.asp`）、營收與 EPS 明細（`StockDetail.asp`）、部分籌碼對照 |
| `tw.stock.yahoo.com` + `tw.finance.yahoo.com` | 40 | 個股除息行事曆（如新普 `6121.TW/calendar`）、董事會公告（光寶科 `2301/announcement`）、興櫃／上櫃報價與營收 |
| `finance.yahoo.com` | 1 | 費城半導體指數歷史報價（`https://finance.yahoo.com/quote/%5ESOX/history/`） |
| `www.marketwatch.com` | 5 | 那斯達克 / 標普 500 / 道瓊指數資料下載頁（`/investing/index/{comp\|spx\|djia}/download-data`）及 SpaceX 採購輝達晶片報導 |
| `www.tenmz.com` | 24 | 重大訊息公告、自結單月比較與部分財報查核（如智通* 8932） |
| `stockdispose.tw` / `guliu.tw` / `www.emega.com.tw` / `www.ibfs.com.tw` | 4 | 注意股與處置股彙整查詢（`https://stockdispose.tw/announcements`、`https://guliu.tw/events/disposal`、`https://www.emega.com.tw/calendarStockList.do`、`https://www.ibfs.com.tw/stock3/measuringstock.aspx?xt=1&xy=10`） |
| `toalpha.tw` | 1 | 月營收歷史新高標記交叉對照（`https://toalpha.tw/revenue`） |
| `report.sasugod.com` / `buytwstock.com` / `www.skis.com.tw` | 3 | 法說會與除息行事曆（`https://report.sasugod.com/calendar`、`https://buytwstock.com/rank/irconf`）、交割日教學（`https://www.skis.com.tw/skis/Report/education/KNW20261221-5.html`） |
| `kalshi.com` | 3 | 預測市場利率／衰退／標普年底區間合約（`fed-rate-odds`、`recession-odds`、`kxinxy-27dec31h1600`） |
| `polymarket.com` | 2 | 預測市場 1/27 升息一碼與 2027 全年升息次數合約 |
| `www.spf.com.tw` | 1 | 永豐期貨法人部位研究報告 PDF（外資台指期淨空單 98,603 口來源） |
| `financialfilings.com` | 9 | 上市櫃季報原文（佳世達、仲琦、友達、和碩、景碩、威剛、達明、廣達等集團持股依據） |
| `statementdog.com` | 8 | 財報狗法說會逐字與摘要（如全新 2455、生達 1720 等） |
| `zhangting-group-radar.hopefulcycle17.chatgpt.site` | 1 | 漲婷寶寶姊妹站「台股 51 集團關係圖鑑」 |

### 3. 國際與台灣財經媒體、企業官方新聞室與券商研究來源

- **國際媒體**：Reuters（`www.reuters.com`，7 篇：美股收盤、原油結算、AI 晶片出口法案、中國稀土反制、ASML 警告、全球債市、Jefferies 下調 2027 目標）、AP News（`apnews.com`）、Investor's Business Daily（`www.investors.com`）
- **台灣財經媒體**：經濟日報（`money.udn.com`，39 篇）、中央社（`www.cna.com.tw`，20 篇）、鉅亨網（`news.cnyes.com` + `www.cnyes.com`，32 篇）、富聯網（`ww2.money-link.com.tw` + `moneylink.com.tw`，19 篇）、自由財經（`ec.ltn.com.tw`，11 篇）、台視財經（`www.ttv.com.tw`，6 篇）、聯合報（`udn.com`，4 篇）、第一銀行理財網（`wealth.firstbank.com.tw`，5 篇）
- **企業官方與研究機構**：Anthropic（`www.anthropic.com/claude-opus-5-6-and-sonnet-5-6`）、NVIDIA Newsroom（`nvidianews.nvidia.com`，晶片與封裝承諾 + Vera Rubin 系統夥伴）、Goldman Sachs（`www.goldmansachs.com`、`am.gs.com`）、Morgan Stanley（`www.morganstanley.com`）、UBS（`www.ubs.com`）、J.P. Morgan Asset Management（`am.jpmorgan.com`）、資策會 MIC（`mic.iii.org.tw/news.aspx?List=1&id=778`），以及約 250+ 家台灣上市櫃公司官網／IR 財報頁面（詳見 `full_archive.json`）。

---

## 四、互動試算與選股邏輯說明

### 1. 大盤三線試算滑桿（`#levels`，來源：`site_assets/daily1224.js`）

- **輸入陣列**：`window.lab1210.taiex`（11/26 至 12/23 共 20 個交易日加權指數未還原收盤價，首日 11/26 為 `39,151.81`，最新 12/23 為 `37,271.13`）。
- **滑桿假設值**：$v \in [35000, 41000]$（整數步進 1，預設 `37271`）。
- **核心計算公式**（為避免 JS 浮點誤差，程式碼先將每日收盤乘以 100 取整為「分」再平均）：
  $$\text{MA}_n(v) = \frac{\left(\sum_{i=20-(n-1)}^{19} \operatorname{round}(\text{taiex}[i] \times 100)\right) + 100v}{100n}, \quad n \in \{5, 10, 20\}$$
  - 扣抵機制：`vals.slice(1 - n)` 自動捨棄最舊的一日（5 日線扣 `12/17 38,267.23`、10 日線扣 `12/10 38,880.12`、20 日線扣 `11/26 39,151.81`），補入假設收盤價 $v$。
  - 站上三線判定：$\text{gap} = v - \max(\text{MA}_5(v), \text{MA}_{10}(v), \text{MA}_{20}(v))$
    - $\text{gap} > 0$：「高出 X 點，站上三線」（嚴格大於）
    - $\text{gap} = 0$：「剛好碰線，尚未站上」
    - $\text{gap} < 0$：「還差 X 點，未過三線」
- **數學反推與預設按鈕驗證（100% 吻合網頁標示）**：
  - 站回 10 日線最小整數點：**37,664 點**（此時 10MA = `37,663.91`；5MA = `38,312.14`；20MA = `38,912.09`）
  - 站回 5 日線最小整數點：**38,475 點**（此時 5MA = `38,474.34`；10MA = `37,745.01`；20MA = `38,952.64`）
  - 三線全站回最小整數點：**38,978 點**（此時 20MA = `38,977.79`，`gap = +0.21` 點，正式站上三線）

### 2. 個股三線判定與母體覆蓋邏輯（來源：`market1224.js` + `selector1224.js`）

- **母體構成（共 304 檔）**：上市 183 檔 + 上櫃 109 檔 + 興櫃 12 檔。
  - 有有效成交／收盤價：**302 檔**（290 檔上市櫃收盤 + 12 檔興櫃成交；中湛 6236、昶瑞機電 7642 缺一般交易有效收盤）。
  - 可判定三線：**285 檔**（須具備 11/26–12/23 完整 20 個交易日未還原收盤，興櫃與資料不連續者排除）。
  - 12/23 收盤統計：**站上三線 66 檔**、**尚未站上且距三線 5% 內 87 檔**、**10% 內 141 檔**（5% 內計入 10% 內）、**收盤漲停 8 檔**、**注意股 21 檔**、**12/24 有效處置股 6 檔**。
- **個股距三線算法**：與大盤動態試算不同，個股採 **12/23 靜態均線**（`ma5`、`ma10`、`ma20`），收盤價嚴格高於三線為 `above = true`；未站上者計算大於 $\max(\text{ma5}, \text{ma10}, \text{ma20})$ 的台股最低有效升降單位價格 `staticTarget`，並以 $\text{gap} = \text{staticTarget} - \text{close}$、$\text{gapPct} = \frac{\text{gap}}{\text{close}} \times 100\%$ 判定是否符合 `near5`（≤ 5%）或 `near10`（≤ 10%）。

### 3. 27 組題材選股、互斥規則與多維篩選引擎（來源：`site_assets/selector1224.js`）

1. **題材架構（27 組）**：
   - 26 組來自 `lab.groups`（含美股對照清單），外加前端動態組裝第 27 組 `nvidia`（輝達概念股 42 檔，美股對照僅擷取 `NVDA`）。
   - **量子資安 vs 一般資安互斥防重**：載入時自動執行 `if (groups.includes("pqc") && groups.includes("cybersecurity"))` 剔除 `cybersecurity`，確保同股不同時列入兩個資安分類。
   - 記憶體三類（`memory` DRAM、`storage` NAND/SSD、`storage-systems` 儲存系統）依主產品與營收結構擇一分類；其他題材允許跨組，但總股池計算不重複計數。
2. **專屬次層篩選器（`segmentOrder` / `opticFilters` / `eyewearStages`）**：
   - **光通訊（`optics`）**：全部 / 核心 / 延伸觀察 / 4 大產品環節（`lab.opticSectors`）/ 興櫃。
   - **機器人（`robot`）**：兩層結構（追蹤範圍：`全部 / 人形應用 / 延伸題材` + 人形機器人細分角色），另於表頭自動渲染「站上三線比例與尚未站上名單」摘要（`robotSummary()`）。
   - **AI 眼鏡（`ai-glasses`）**：兩層結構（進度階段：`全部 / 有出貨紀錄 / 自有品牌 / 方案與合作` + 5 大零組件環節）。
   - **輝達 / DRAM / NAND / 無人機 / 低軌衛星 / 量子資安 / 一般資安**：皆依 `segmentOrder` 提供產品細分按鈕。
3. **搜尋別名與自然語言正規化（`sectorQueries`）**：
   - 輸入框做 NFKC 正規化並去除空白，將「`ai眼鏡`、`智慧眼鏡`、`dram`、`spacex`、`輝達受惠股`、`人形機器人`、`資安股`」等關鍵字直接對應到題材或核心條件；否則進行股名、代號、別名、產品角色與細分欄位之全文模糊比對。
4. **條件交集篩選與排序分頁**：
   - 所有篩選條件（題材 × 次層環節 × 7 種技術／警示 Chip × 3 項基本面 Checkbox：`eps > 0`、`revenueHigh === true`、`totalLots > 0` × 搜尋字）採 **AND 交集**。
   - **排序模式**：`default`（機器人依 `robotOrder`；有次層定義題材依 `segmentOrder` + 代號，AI 眼鏡延伸觀察加權 +10 置後；其餘依漲停優先 → 題材順位 → 代號）、`return`（`changePct` 降冪）、`gap`（`gapPct` 升冪）、`flows`（`totalLots` 降冪）、`five`（`totalFive` 降冪）；缺值一律排末。
   - **分頁規則**：機器人視圖與輝達概念股一次全顯，其餘視圖每頁 15 檔。

### 4. 美股題材排行與法人買賣超排行邏輯

- **美股題材排行（`renderRank()`）**：
  - 雙時段切換：`usMode = "current"`（美東 12/23 16:00 收盤 `quotes`）vs `"after"`（台北 12/24 05:00–05:56 盤後 `afterQuotes`）。
  - **特殊規則**：`leo`（低軌衛星）設有 `benchmark = "SPCX"`，僅取 SpaceX 單檔漲跌幅（12/23 收盤 `+3.03%` 居冠），其餘 8 檔衛星美股不計入排行；`wafer`（矽晶圓）無已核實美股報價不排名；其餘 24 組採有報價成分股**等權平均**由高到低排序。
- **法人買賣超排行（`daily1224.js` `update()`）**：
  - 動態組合欄位鍵 `['total','foreign','trust','dealer'][who] + (five ? 'Five' : 'Lots')`，過濾有數值之研究名單個股（292 檔），降冪排序後切出買超（`> 0`）與賣超（`< 0` 反轉）各前 5 名，並即時統計買超占比與「獲買超卻收跌」家數。
- **Hash 路由與舊書籤相容（`hashUpdate()`）**：
  - 支援 `#stock-XXXX` 直接開啟個股詳情彈窗、`#<themeId>` 切換至指定題材（如 `#leo`、`#cybersecurity`、`#nvidia`）、`#ranking` 與 `#rank-after` 展開美股排行，並內建 11 組舊版錨點重定向對照表（如 `#afterhours -> #rank-after`、`#globalflow -> #world`、`#viewslist -> #yearend`）。
