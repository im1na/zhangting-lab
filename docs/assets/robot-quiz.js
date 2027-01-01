"use strict";
/*
 * 可隨時拆除之「機器人腦內抽考模組」（Part B）
 * 若未來已熟記 32 檔機器人供應鏈，只需刪除此檔案並移除 templates/base.html 中
 * <script defer src="assets/robot-quiz.js?v=..."></script> 即可 100% 乾淨移除，
 * 不會影響「機器人即時互動圖鑑（robot-atlas.js）」與其他網站功能。
 */
(() => {
  const STORAGE_KEY = "lab1na_robot_mastery_v1";

  function injectQuizStyles() {
    if (document.getElementById("robot-quiz-style")) return;
    const style = document.createElement("style");
    style.id = "robot-quiz-style";
    style.textContent = `
.rqModes{display:inline-flex;flex-wrap:wrap;gap:6px;align-items:center}
.rqBtn{font:inherit;font-size:.84rem;font-weight:700;padding:7px 12px;border-radius:999px;border:1px solid #3f628a;background:#11203f;color:#cfe7ff;cursor:pointer;transition:background .15s,border-color .15s,color .15s}
.rqBtn:hover,.rqBtn:focus-visible{border-color:#8df3ed;color:#fff}
.rqBtn[aria-pressed="true"]{background:#7df2ea;border-color:#7df2ea;color:#08162b}
.rqBtn.rqGhost{background:transparent;border-color:#3b5276;color:#b8cbe6;font-weight:600;padding:5px 10px;font-size:.8rem}
.rqBtn.rqGhost:hover{border-color:#8df3ed;color:#e8fbff}
.raQuizStage{margin:0 0 14px;padding:12px 14px;border-radius:14px;border:1px solid #3c6788;background:linear-gradient(115deg,#102546,#182047)}
.rqBar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 12px}
.rqMeta{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;color:#dbeaff;font-size:.9rem}
.rqMeta b{color:#7df2ea;font-variant-numeric:tabular-nums}
.rqProg{width:140px;height:7px;background:#273b61;border-radius:999px;overflow:hidden;display:inline-block;vertical-align:middle}
.rqProg i{display:block;height:100%;background:linear-gradient(90deg,#6ce8df,#ffd275);transition:width .25s ease}
.rqActions{display:flex;flex-wrap:wrap;gap:6px}
.rqTip{margin:8px 0 0;font-size:.85rem;color:#b8d0ee;line-height:1.55}
.rqPrompt{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 14px;margin-top:10px;padding-top:10px;border-top:1px solid rgba(125,242,234,.18)}
.rqQText{font-size:1.05rem;color:#f3f8ff;line-height:1.45}
.rqQText strong{color:#ffd87a;font-size:1.22rem;margin:0 .25em}
.rqFeedback{margin:8px 0 0;font-size:.9rem;font-weight:650;min-height:1.35em}
.rqFeedback.ok{color:#7ef5be}
.rqFeedback.bad{color:#ff9bb3}
.raWrap.rq-flash .raStock{position:relative;cursor:pointer}
.raWrap.rq-flash .raStock.isMasked{background:rgba(19,35,68,.92);border-color:#3a5680}
.raWrap.rq-flash .raStock.isMasked .raName,.raWrap.rq-flash .raStock.isMasked .raCode,.raWrap.rq-flash .raStock.isMasked .raPct,.raWrap.rq-flash .raStock.isMasked .raLim,.raWrap.rq-flash .raStock.isMasked .raRole{visibility:hidden}
.raWrap.rq-flash .raStock.isMasked::after{content:"？？？　點擊翻牌";position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#8be9f5;font-size:.84rem;font-weight:650;letter-spacing:.04em}
.raWrap.rq-flash .raStock.isMastered{border-color:rgba(126,245,190,.55);background:rgba(18,54,54,.45)}
.rqGrade{display:inline-flex;gap:4px;margin-left:auto;position:relative;z-index:2}
.rqGrade button{font:inherit;font-size:.75rem;font-weight:700;padding:3px 7px;border-radius:7px;border:1px solid #48698c;background:#132544;color:#d6e9ff;cursor:pointer}
.rqGrade button.rqYes{border-color:#4fb891;color:#8cf7c6}
.rqGrade button.rqYes.active{background:#34a87c;color:#061a14;border-color:#68e8b6}
.rqGrade button.rqNo{border-color:#8a556a;color:#ffadc2}
.raWrap.rq-locate .raList,.raWrap.rq-locate .raExtGrid{display:none}
.raWrap.rq-locate .raCard,.raWrap.rq-locate .raExt{cursor:pointer;transition:transform .12s,border-color .15s,background .15s}
.raWrap.rq-locate .raCard:hover,.raWrap.rq-locate .raExt:hover{border-color:#7df2ea;background:rgba(28,55,96,.85);transform:translateY(-1px)}
.raWrap.rq-locate .raCard.rqHitOk,.raWrap.rq-locate .raExt.rqHitOk{border-color:#6ef5b8!important;background:rgba(18,74,64,.82)!important}
.raWrap.rq-locate .raCard.rqHitBad,.raWrap.rq-locate .raExt.rqHitBad{border-color:#ff7e9d!important;background:rgba(82,24,44,.78)!important;animation:rqShake .28s ease}
@keyframes rqShake{0%,100%{transform:translateX(0)}25%{transform:translateX(-5px)}75%{transform:translateX(5px)}}
`;
    document.head.appendChild(style);
  }

  function loadMastery() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return new Set(Array.isArray(arr) ? arr : []);
    } catch {
      return new Set();
    }
  }

  function saveMastery(set) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify([...set])); } catch {}
  }

  function attachQuiz(api, mount, data) {
    injectQuizStyles();
    const wrap = mount.querySelector(".raWrap");
    const slot = mount.querySelector("#raToolsSlot");
    const stage = mount.querySelector("#raQuizStage");
    if (!wrap || !slot || !stage) return;

    const mastery = loadMastery();
    const revealed = new Set();
    let mode = "atlas"; // "atlas" | "flash" | "locate"
    let hideMasteredOnly = false;

    // Reverse quiz state
    let queue = [];
    let current = null;
    let streak = 0;
    let solvedInSession = 0;
    let hadWrongOnCurrent = false;
    let hintShown = false;
    let nextTimer = null;

    const partBySeg = new Map(api.getAllParts().map(p => [p.seg, p]));

    slot.innerHTML =
      `<div class="rqModes" role="group" aria-label="切換圖鑑與抽考模式">` +
        `<button type="button" class="rqBtn" data-rq-mode="atlas" aria-pressed="true">📊 即時圖鑑</button>` +
        `<button type="button" class="rqBtn" data-rq-mode="flash" aria-pressed="false">🧠 遮罩翻牌</button>` +
        `<button type="button" class="rqBtn" data-rq-mode="locate" aria-pressed="false">🎯 聽股點部位</button>` +
      `</div>`;

    function masteredCount() {
      return data.stocks.filter(s => mastery.has(s.code)).length;
    }

    function updateModeButtons() {
      mount.dataset.quizMode = mode;
      wrap.classList.toggle("rq-flash", mode === "flash");
      wrap.classList.toggle("rq-locate", mode === "locate");
      for (const b of slot.querySelectorAll("[data-rq-mode]")) {
        b.setAttribute("aria-pressed", String(b.dataset.rqMode === mode));
      }
    }

    function renderFlashCards() {
      for (const row of mount.querySelectorAll(".raStock[data-ra-code]")) {
        const code = row.dataset.raCode;
        const isMastered = mastery.has(code);
        const shouldShow = (hideMasteredOnly && isMastered) || revealed.has(code);
        row.classList.toggle("isMasked", mode === "flash" && !shouldShow);
        row.classList.toggle("isMastered", mode === "flash" && isMastered);

        let grade = row.querySelector(".rqGrade");
        if (mode === "flash" && shouldShow) {
          if (!grade) {
            grade = document.createElement("span");
            grade.className = "rqGrade";
            grade.innerHTML =
              `<button type="button" class="rqYes" data-rq-grade="yes" title="標記已記住">✓ 熟</button>` +
              `<button type="button" class="rqNo" data-rq-grade="no" title="蓋回去再考">↻ 蓋</button>`;
            row.appendChild(grade);
          }
          grade.querySelector(".rqYes")?.classList.toggle("active", isMastered);
        } else if (grade) {
          grade.remove();
        }
      }
    }

    function renderFlashStage() {
      const mc = masteredCount();
      const pct = Math.round((100 * mc) / Math.max(data.total, 1));
      stage.hidden = false;
      stage.innerHTML =
        `<div class="rqBar">` +
          `<div class="rqMeta">` +
            `<span>🧠 遮罩翻牌記憶</span>` +
            `<span>已記住 <b>${mc} / ${data.total}</b> 檔</span>` +
            `<span class="rqProg" aria-hidden="true"><i style="width:${pct}%"></i></span>` +
          `</div>` +
          `<div class="rqActions">` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="toggleKnown">${hideMasteredOnly ? "全部遮罩" : "只遮未熟股"}</button>` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="revealAll">全部翻開</button>` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="maskAll">重新蓋牌</button>` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="resetMastery">重置記憶</button>` +
          `</div>` +
        `</div>` +
        `<p class="rqTip">看著部位名稱先在腦中默唸股名，點擊卡片翻牌對答案，按「✓ 熟」就會記住你的進度（存在本機瀏覽器）。</p>`;
    }

    function buildQueue() {
      const unmastered = data.stocks.filter(s => !mastery.has(s.code));
      const pool = unmastered.length ? [...unmastered] : [...data.stocks];
      for (let i = pool.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [pool[i], pool[j]] = [pool[j], pool[i]];
      }
      queue = pool;
    }

    function pickNextQuestion() {
      if (nextTimer) { clearTimeout(nextTimer); nextTimer = null; }
      for (const el of mount.querySelectorAll(".rqHitOk, .rqHitBad")) {
        el.classList.remove("rqHitOk", "rqHitBad");
      }
      if (!queue.length) buildQueue();
      current = queue.shift();
      hadWrongOnCurrent = false;
      hintShown = false;
      renderLocateStage("");
    }

    function renderLocateStage(feedbackText, feedbackCls) {
      const mc = masteredCount();
      const pct = Math.round((100 * mc) / Math.max(data.total, 1));
      const q = current;
      stage.hidden = false;
      stage.innerHTML =
        `<div class="rqBar">` +
          `<div class="rqMeta">` +
            `<span>🎯 聽股點部位</span>` +
            `<span>已記住 <b>${mc} / ${data.total}</b> 檔</span>` +
            `<span class="rqProg" aria-hidden="true"><i style="width:${pct}%"></i></span>` +
            `<span>連對 <b>${streak}</b> 題</span>` +
          `</div>` +
          `<div class="rqActions">` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="showHint">💡 提示</button>` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="skipQ">跳過這題</button>` +
            `<button type="button" class="rqBtn rqGhost" data-rq-act="resetMastery">重置記憶</button>` +
          `</div>` +
        `</div>` +
        (q
          ? `<div class="rqPrompt">` +
              `<div class="rqQText">請問 <strong>${api.escHtml(q.name)} ${api.escHtml(q.code)}</strong> 屬於機器人哪個部位？` +
                (hintShown ? `<small style="display:block;color:#92e6f5;margin-top:4px">提示：業務角色「${api.escHtml(q.robotRole || "機器人供應鏈")}」・位置在「${api.escHtml(partBySeg.get(q.segments?.robot || "延伸題材")?.zone || "")}」</small>` : "") +
              `</div>` +
              `<small style="color:#b8d0ee">請直接點擊下方部位卡片或機器人身體編號</small>` +
            `</div>`
          : "") +
        `<div class="rqFeedback ${feedbackCls || ""}" aria-live="polite">${api.escHtml(feedbackText || "")}</div>`;
    }

    function setMode(nextMode) {
      if (nextTimer) { clearTimeout(nextTimer); nextTimer = null; }
      mode = nextMode;
      updateModeButtons();
      if (mode === "atlas") {
        stage.hidden = true;
        stage.innerHTML = "";
        revealed.clear();
        renderFlashCards();
      } else if (mode === "flash") {
        revealed.clear();
        renderFlashStage();
        renderFlashCards();
      } else if (mode === "locate") {
        revealed.clear();
        renderFlashCards();
        streak = 0;
        solvedInSession = 0;
        buildQueue();
        pickNextQuestion();
      }
    }

    function handleLocateGuess(seg, targetEl) {
      if (!current || nextTimer) return;
      const ansSeg = current.segments?.robot || "延伸題材";
      const part = partBySeg.get(ansSeg);
      if (seg === ansSeg) {
        targetEl?.classList.add("rqHitOk");
        streak += 1;
        solvedInSession += 1;
        if (!hadWrongOnCurrent) {
          mastery.add(current.code);
          saveMastery(mastery);
        }
        renderLocateStage(
          `✓ 正確！${current.name}（${current.code}）＝ ${part ? part.num + " " : ""}${ansSeg}${current.robotRole ? "・" + current.robotRole : ""}`,
          "ok"
        );
        nextTimer = setTimeout(pickNextQuestion, 1050);
      } else {
        hadWrongOnCurrent = true;
        streak = 0;
        targetEl?.classList.remove("rqHitBad");
        void targetEl?.offsetWidth;
        targetEl?.classList.add("rqHitBad");
        const zoneHint = part ? `提示：試試看「${part.zone}」附近` : "";
        renderLocateStage(`✕ 不是「${seg}」，再試一次！（${zoneHint}）`, "bad");
      }
    }

    // Event delegation on mount (cleanly scoped via one-time listener check)
    if (!mount.dataset.rqBound) {
      mount.dataset.rqBound = "1";
    }
    wrap.addEventListener("click", e => {
      const modeBtn = e.target.closest("[data-rq-mode]");
      if (modeBtn) {
        setMode(modeBtn.dataset.rqMode);
        return;
      }

      const actBtn = e.target.closest("[data-rq-act]");
      if (actBtn) {
        const act = actBtn.dataset.rqAct;
        if (act === "toggleKnown") {
          hideMasteredOnly = !hideMasteredOnly;
          renderFlashStage();
          renderFlashCards();
        } else if (act === "revealAll") {
          for (const s of data.stocks) revealed.add(s.code);
          renderFlashCards();
        } else if (act === "maskAll") {
          revealed.clear();
          renderFlashCards();
        } else if (act === "resetMastery") {
          mastery.clear();
          saveMastery(mastery);
          revealed.clear();
          if (mode === "flash") { renderFlashStage(); renderFlashCards(); }
          if (mode === "locate") { streak = 0; buildQueue(); pickNextQuestion(); }
        } else if (act === "showHint") {
          hintShown = true;
          renderLocateStage("");
        } else if (act === "skipQ") {
          streak = 0;
          pickNextQuestion();
        }
        return;
      }

      if (mode === "flash") {
        const gradeBtn = e.target.closest("[data-rq-grade]");
        if (gradeBtn) {
          e.preventDefault();
          e.stopPropagation();
          const row = gradeBtn.closest(".raStock[data-ra-code]");
          if (!row) return;
          const code = row.dataset.raCode;
          if (gradeBtn.dataset.rqGrade === "yes") {
            mastery.add(code);
            saveMastery(mastery);
          } else {
            mastery.delete(code);
            saveMastery(mastery);
            revealed.delete(code);
          }
          renderFlashStage();
          renderFlashCards();
          return;
        }
        const row = e.target.closest(".raStock[data-ra-code]");
        if (row) {
          const code = row.dataset.raCode;
          if (row.classList.contains("isMasked")) {
            e.preventDefault();
            e.stopPropagation();
            revealed.add(code);
            renderFlashCards();
          }
          return;
        }
        const head = e.target.closest(".raCardHead, .raExtHead");
        if (head) {
          e.preventDefault();
          e.stopPropagation();
          const box = head.closest(".raCard, .raExt");
          if (box) {
            const rows = [...box.querySelectorAll(".raStock[data-ra-code]")];
            const allOpen = rows.every(r => !r.classList.contains("isMasked"));
            for (const r of rows) {
              if (allOpen) revealed.delete(r.dataset.raCode);
              else revealed.add(r.dataset.raCode);
            }
            renderFlashCards();
          }
        }
        return;
      }

      if (mode === "locate") {
        const pin = e.target.closest(".raPin[data-ra-seg]");
        if (pin) {
          e.preventDefault();
          e.stopPropagation();
          const seg = pin.dataset.raSeg;
          const card = mount.querySelector(`.raCard[data-ra-seg="${seg}"]`);
          handleLocateGuess(seg, card);
          return;
        }
        const box = e.target.closest(".raCard[data-ra-seg], .raExt[data-ra-seg]");
        if (box) {
          e.preventDefault();
          e.stopPropagation();
          handleLocateGuess(box.dataset.raSeg, box);
        }
      }
    });

    updateModeButtons();
  }

  if (window.robotAtlas) {
    window.robotAtlas.registerPlugin(attachQuiz);
  }
})();
