"use strict";
(() => {
  const PARTS = [
    { num: "01", seg: "邊緣運算", side: "left",  zone: "大腦",       pin: [45, 11], mnemonic: "研凌雙腦" },
    { num: "02", seg: "視覺感知", side: "right", zone: "眼睛感測",   pin: [55, 15], mnemonic: "所亞看世界" },
    { num: "03", seg: "運動控制", side: "left",  zone: "胸口核心",   pin: [47, 29], mnemonic: "核心控動作" },
    { num: "04", seg: "線束連接", side: "right", zone: "肩部神經線", pin: [66, 26], mnemonic: "神經傳輸線" },
    { num: "05", seg: "關節模組", side: "left",  zone: "左臂關節",   pin: [30, 38], mnemonic: "大廠組關節" },
    { num: "06", seg: "關節減速機", side: "right", zone: "右臂減速機", pin: [70, 38], mnemonic: "減速機四雄" },
    { num: "07", seg: "靈巧手",   side: "left",  zone: "左手掌",     pin: [27, 53], mnemonic: "氣動手指" },
    { num: "08", seg: "齒輪複材", side: "right", zone: "髖部齒輪",   pin: [59, 49], mnemonic: "塑膠齒輪材" },
    { num: "09", seg: "驅動馬達", side: "left",  zone: "大腿馬達",   pin: [40, 66], mnemonic: "大腿馬達" },
    { num: "10", seg: "整機開發", side: "right", zone: "整機架構",   pin: [60, 62], mnemonic: "整機四強" },
    { num: "11", seg: "線性傳動", side: "left",  zone: "小腿螺桿",   pin: [40, 79], mnemonic: "小腿螺桿" },
    { num: "12", seg: "訓練整合", side: "right", zone: "足部整合",   pin: [61, 89], mnemonic: "系統教練" }
  ];
  const EXT_PART = { num: "EXT", seg: "延伸題材", side: "bottom", zone: "延伸應用", mnemonic: "人形洽談與工業手臂" };

  const plugins = [];
  let activeSeg = "全部";
  let lastTheme = "";

  function getRobotStocks() {
    const lab = window.lab1210;
    if (!lab || !Array.isArray(lab.stocks)) return [];
    return lab.stocks
      .filter(s => Array.isArray(s.groups) && s.groups.includes("robot"))
      .sort((a, b) => (a.robotOrder ?? 999) - (b.robotOrder ?? 999));
  }

  function escHtml(v) {
    return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function fmtPct(v) {
    if (v == null || !Number.isFinite(v)) return "";
    return (v > 0 ? "+" : "") + v.toFixed(2) + "%";
  }

  function pctCls(v) {
    if (v == null || !Number.isFinite(v) || v === 0) return "";
    return v > 0 ? "pos" : "neg";
  }

  function buildData() {
    const stocks = getRobotStocks();
    const bySeg = new Map();
    for (const s of stocks) {
      const seg = s.segments?.robot || "延伸題材";
      if (!bySeg.has(seg)) bySeg.set(seg, []);
      bySeg.get(seg).push(s);
    }
    const core = stocks.filter(s => s.segments?.robot !== "延伸題材");
    const ext = bySeg.get("延伸題材") || [];
    const aboveTotal = stocks.filter(s => s.above === true).length;
    return {
      stocks,
      bySeg,
      coreCount: core.length,
      extCount: ext.length,
      aboveTotal,
      total: stocks.length,
      tradeDay: window.lab1210?.tradeDay || ""
    };
  }

  function stockRowHtml(s, part, isExt) {
    const above = s.above === true;
    const icon = above
      ? '<span class="raDot on" title="站上 5、10、20 日三線" aria-label="站上三線">↗</span>'
      : '<span class="raDot off" title="尚未站上三線" aria-label="未站上三線">•</span>';
    const limitBadge = s.limitUp ? '<em class="raLim">漲停</em>' : "";
    const pct = fmtPct(s.changePct);
    const roleTag = isExt && s.robotRole ? `<span class="raRole">${escHtml(s.robotRole)}</span>` : "";
    return (
      `<a href="#stock-${escHtml(s.code)}" class="raStock${above ? " isAbove" : ""}${s.limitUp ? " isLimit" : ""}" ` +
      `data-ra-code="${escHtml(s.code)}" data-ra-part="${escHtml(part.num)}" data-ra-seg="${escHtml(part.seg)}">` +
      `<span class="raLeft">${icon}<b class="raName">${escHtml(s.name)}</b><small class="raCode">${escHtml(s.code)}</small>${limitBadge}${roleTag}</span>` +
      (pct ? `<span class="raPct ${pctCls(s.changePct)}">${pct}</span>` : "") +
      `</a>`
    );
  }

  function partCardHtml(part, list) {
    const aboveCnt = list.filter(s => s.above === true).length;
    const isActive = activeSeg === part.seg;
    return (
      `<article class="raCard${isActive ? " isSelected" : ""}" data-ra-part="${escHtml(part.num)}" data-ra-seg="${escHtml(part.seg)}">` +
      `<button type="button" class="raCardHead" data-ra-filter="${escHtml(part.seg)}" title="篩選「${escHtml(part.seg)}」族群">` +
      `<span class="raNum">${escHtml(part.num)}</span>` +
      `<strong class="raTitle">${escHtml(part.seg)}</strong>` +
      `<span class="raZone">${escHtml(part.zone)}</span>` +
      `<span class="raRatio">${aboveCnt}/${list.length}</span>` +
      `</button>` +
      `<div class="raList">${list.map(s => stockRowHtml(s, part, false)).join("")}</div>` +
      `</article>`
    );
  }

  function renderAtlas(mount) {
    const data = buildData();
    if (!data.total) {
      mount.hidden = true;
      return;
    }

    const leftParts = PARTS.filter(p => p.side === "left");
    const rightParts = PARTS.filter(p => p.side === "right");
    const extStocks = data.bySeg.get("延伸題材") || [];

    const pinsHtml = PARTS.map(p => {
      const list = data.bySeg.get(p.seg) || [];
      const allOn = list.length > 0 && list.every(s => s.above === true);
      const anyOn = list.some(s => s.above === true);
      const cls = allOn ? "allOn" : anyOn ? "someOn" : "noneOn";
      return (
        `<button type="button" class="raPin ${cls}${activeSeg === p.seg ? " isSelected" : ""}" ` +
        `style="left:${p.pin[0]}%;top:${p.pin[1]}%" ` +
        `data-ra-pin="${escHtml(p.num)}" data-ra-seg="${escHtml(p.seg)}" ` +
        `title="${escHtml(p.num + " " + p.seg + "（" + p.zone + "）")}" aria-label="${escHtml(p.num + " " + p.seg)}">` +
        `${escHtml(p.num)}</button>`
      );
    }).join("");

    const imgSrc = location.pathname.includes("/archive/") ? "../assets/robot-body.jpg" : "assets/robot-body.jpg";
    mount.innerHTML =
      `<section class="raWrap" aria-label="1na研究室 機器人台股解剖圖鑑">` +
      `<header class="raTop">` +
        `<div class="raBrand">` +
          `<span class="raTag">1na研究室　/　互動解剖圖鑑</span>` +
          `<small class="raDate">${escHtml(data.tradeDay)} 收盤即時同步</small>` +
        `</div>` +
        `<div class="raStatRow">` +
          `<div class="raBadgeOn"><span class="raDot on" aria-hidden="true">↗</span><b>${data.aboveTotal} / ${data.total} 檔站上三線</b><small>收盤高於 5、10、20 日均線</small></div>` +
          `<div class="raTools" id="raToolsSlot"></div>` +
        `</div>` +
      `</header>` +
      `<div id="raQuizStage" class="raQuizStage" hidden></div>` +
      `<div class="raGrid">` +
        `<div class="raCol raLeftCol">${leftParts.map(p => partCardHtml(p, data.bySeg.get(p.seg) || [])).join("")}</div>` +
        `<figure class="raCenter">` +
          `<div class="raFigureBox">` +
            `<img src="${imgSrc}" alt="人形機器人供應鏈解剖圖" class="raRobotImg" loading="eager" decoding="async">` +
            `<div class="raPins" aria-label="機器人身體部位定位點">${pinsHtml}</div>` +
          `</div>` +
          `<figcaption class="raFigCap">點部位號碼篩選族群・點股名查均線與籌碼</figcaption>` +
        `</figure>` +
        `<div class="raCol raRightCol">${rightParts.map(p => partCardHtml(p, data.bySeg.get(p.seg) || [])).join("")}</div>` +
      `</div>` +
      `<div class="raExt" data-ra-part="EXT" data-ra-seg="延伸題材">` +
        `<button type="button" class="raExtHead" data-ra-filter="延伸題材">` +
          `<b>延伸題材</b><span>人形合作洽談與其他機器人應用（${extStocks.length} 檔）</span>` +
        `</button>` +
        `<div class="raExtGrid">${extStocks.map(s => stockRowHtml(s, EXT_PART, true)).join("")}</div>` +
      `</div>` +
      `<footer class="raFoot">` +
        `<details class="raMnemonic"><summary>💡 15 秒從頭到腳口訣記憶法</summary>` +
          `<p><b>頭眼</b>：大腦研凌（研華、凌華）→ 眼睛所亞（所羅門、亞光）</p>` +
          `<p><b>心神</b>：胸口控動作（新漢、新代）→ 肩部神經線（信邦、貿聯-KY）</p>` +
          `<p><b>雙臂</b>：左臂關節大廠（台達電、東元、直得、羅昇、鴻準）＋ 右臂減速機四雄（和大、宇隆、鈞興-KY、盟立）＋ 塑膠齒輪（邦泰）＋ 靈巧手（氣立）</p>` +
          `<p><b>雙腿與整機</b>：大腿馬達（大銀微系統、富田-創）→ 小腿螺桿（上銀、全球傳動）→ 整機四強（鴻海、華碩、達明、凱鈺）＋ 系統教練（和椿）</p>` +
        `</details>` +
        `<p class="raFootNote">人形應用與開發 ${data.coreCount} 檔，延伸題材 ${data.extCount} 檔。入列不代表已量產；點擊任一檔可查 20 日走勢、均線門檻與法人籌碼。</p>` +
      `</footer>` +
      `</section>`;

    bindInteractions(mount);
    for (const fn of plugins) {
      try { fn(api, mount, data); } catch (e) { console.error("robotAtlas plugin error:", e); }
    }
  }

  function highlightPart(mount, partNum, on) {
    const card = mount.querySelector(`.raCard[data-ra-part="${partNum}"]`);
    const pin = mount.querySelector(`.raPin[data-ra-pin="${partNum}"]`);
    if (card) card.classList.toggle("isHover", on);
    if (pin) pin.classList.toggle("isHover", on);
  }

  function triggerSegmentFilter(seg) {
    const sub = document.getElementById("subsectors");
    if (!sub) return;
    const target = activeSeg === seg ? "全部" : seg;
    const btn = [...sub.querySelectorAll("button[data-scope]")].find(b => b.dataset.scope === target);
    if (btn) btn.click();
  }

  function bindInteractions(mount) {
    if (mount.dataset.raBound) return;
    mount.dataset.raBound = "1";

    mount.addEventListener("mouseover", e => {
      const card = e.target.closest(".raCard[data-ra-part]");
      if (card) highlightPart(mount, card.dataset.raPart, true);
      const pin = e.target.closest(".raPin[data-ra-pin]");
      if (pin) highlightPart(mount, pin.dataset.raPin, true);
    });
    mount.addEventListener("mouseout", e => {
      const card = e.target.closest(".raCard[data-ra-part]");
      if (card && !card.contains(e.relatedTarget)) highlightPart(mount, card.dataset.raPart, false);
      const pin = e.target.closest(".raPin[data-ra-pin]");
      if (pin && !pin.contains(e.relatedTarget)) highlightPart(mount, pin.dataset.raPin, false);
    });

    mount.addEventListener("click", e => {
      if (mount.dataset.quizMode && mount.dataset.quizMode !== "atlas") return;
      const filterBtn = e.target.closest("[data-ra-filter]");
      if (filterBtn) {
        triggerSegmentFilter(filterBtn.dataset.raFilter);
        return;
      }
      const pinBtn = e.target.closest(".raPin[data-ra-seg]");
      if (pinBtn) {
        triggerSegmentFilter(pinBtn.dataset.raSeg);
      }
    });
  }

  function sync(theme, segment) {
    const mount = document.getElementById("robotAtlasMount");
    if (!mount) return;
    const show = theme === "robot";
    activeSeg = segment || "全部";
    mount.hidden = !show;
    if (!show) {
      lastTheme = theme;
      return;
    }
    if (lastTheme !== "robot" || !mount.firstElementChild) {
      renderAtlas(mount);
    } else {
      for (const el of mount.querySelectorAll(".raCard, .raPin")) {
        el.classList.toggle("isSelected", el.dataset.raSeg === activeSeg);
      }
    }
    lastTheme = theme;
  }

  const api = {
    PARTS,
    EXT_PART,
    getAllParts: () => [...PARTS, EXT_PART],
    getData: buildData,
    escHtml,
    registerPlugin(fn) {
      plugins.push(fn);
      const mount = document.getElementById("robotAtlasMount");
      if (mount && !mount.hidden && mount.firstElementChild) {
        try { fn(api, mount, buildData()); } catch (e) { console.error("robotAtlas plugin error:", e); }
      }
    }
  };
  window.robotAtlas = api;

  document.addEventListener("lab:render", ev => {
    sync(ev.detail?.theme || "all", ev.detail?.segment || "全部");
  });

  // Initial check if already on #robot when loaded
  const initTheme = location.hash === "#robot" ? "robot" : (document.getElementById("themePick")?.value || "all");
  if (initTheme === "robot") sync("robot", "全部");
})();
