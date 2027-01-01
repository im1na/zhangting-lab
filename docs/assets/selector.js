"use strict";
const lab=window.lab1210;
// Keep the two security screens exclusive if a subsequent feed tags a stock with both.
for(const stock of lab.stocks){
 if(stock.groups.includes("pqc")&&stock.groups.includes("cybersecurity")){
  stock.groups=stock.groups.filter(id=>id!=="cybersecurity");
 }
}
const labMeta=lab.meta||{};const sessionDay=lab.tradeDay||"12/23";const reportDay=labMeta.reportDay||sessionDay;const usCloseDay=labMeta.usCloseDay||sessionDay;
const hasDatedQuotes=Boolean(lab.tradeDay);
const choose=(id)=>document.getElementById(id);
const esc=(v)=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num=(n,max=2)=>n==null?"未列示":Number(n).toLocaleString("zh-TW",{maximumFractionDigits:max});
const signed=n=>n==null?"未列示":(n>0?"+":"")+num(n);
const signClass=n=>n>0?"pos":n<0?"neg":"";
const link=(url,label)=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(label)+'</a>';
const badge=(text,cls="")=>'<span class="badge '+cls+'">'+esc(text)+'</span>';
const funds=n=>n==null?"未列示":(n>0?"買超 ":n<0?"賣超 ":"")+num(Math.abs(n),3)+" 張";
let usMode="current";
const sessionQuotes=g=>usMode==="after"?g.afterQuotes:g.quotes;
const quoteTime=()=>usMode==="after"?(labMeta.usAfterLabel||("美股盤後 · 台北 "+reportDay)):hasDatedQuotes?(labMeta.usCloseLabel||("美東 "+usCloseDay+" 正式收盤")):"";
// Keep the Taiwan-only selection separate from the US baskets.
const nvGroup={id:"nvidia",name:"輝達概念股",description:"點下方分工看台股，再點股名看產品、合作依據與行情。"};
for(const field of ["quotes","closingQuotes","afterQuotes"]){
 const source=lab.groups.find(g=>g[field]?.some(q=>q[0]==="NVDA"));
 nvGroup[field]=source?.[field].filter(q=>q[0]==="NVDA")||[];
}
const groups=[...lab.groups,nvGroup], byCode=new Map([...lab.stocks,...lab.quoteOnly].map(s=>[s.code,s]));
const themeName=id=>groups.find(g=>g.id===id)?.name??"全部題材";
const tests={all:()=>true,limit:s=>s.limitUp===true,on:s=>s.above===true,near5:s=>s.near5===true,near:s=>s.near10===true,off:s=>s.above===false,notice:s=>s.attention===true,disposition:s=>s.disposition===true};
const filterLabels={all:"全部",limit:"收盤漲停",on:"站上三線",near5:"即將站上三線 5% 內",near:"即將站上三線 10% 內",notice:"注意股",disposition:"處置股"};
const state={stage:"全部",segment:"全部",optic:"全部",theme:"all",filter:"all",sort:"default",q:"",page:0};
const robotStocks=lab.stocks.filter(s=>s.groups.includes("robot")).sort((a,b)=>a.robotOrder-b.robotOrder);
const robotCore=s=>s.groups.includes("robot")&&s.segments?.robot!=="延伸題材";
const robotSummary=()=>{
 const above=robotStocks.filter(tests.on).length, below=robotStocks.filter(tests.off);
 const names=below.map(s=>'<a href="#stock-'+s.code+'">'+esc(s.name)+'</a>').join("、");
 return '<div class="robotSummary"><div><span>'+sessionDay+' 收盤站上三線</span><b>'+above+' / '+robotStocks.length+' 檔</b></div>'+
  (names?'<p>尚未站上　'+names+'</p>':'')+'</div>';
};
const priorClose=s=>s.close==null&&s.lastTraded;
function displayPrice(s){
 if(priorClose(s))return s.lastTraded.close.toFixed(2);
 return s.close==null?'未列示':num(s.close);
}
function segmentLabel(s,g){
 if(g?.id==="nvidia")return '<small class="seg">'+esc(s.segments.nvidia)+' · '+esc(s.nvBasis)+'</small>';
 if(g?.id==="robot"){
  const seg=s.segments.robot;
  const hint=seg==="延伸題材"?seg+"・"+s.robotRole:seg;
  return '<small class="seg robotSeg">'+esc(hint)+'</small>';
 }
 const label=g?[s.segments?.[g.id],...(s.secondarySegments?.[g.id]||[])].filter(Boolean).join("・")
  :s.groups.filter(id=>["memory","storage","storage-systems","cybersecurity","pqc"].includes(id)).map(themeName).join("・");
 return label?'<small class="seg">'+esc(label)+'</small>':"";
}
function maLabel(s){
 if(s.code==="2314")return badge("12/21 終止上市","warn");if(s.market==="興櫃"&&s.above==null)return badge("興櫃觀察");
 if(s.lastTraded&&s.close==null)return badge("最後交易","warn");
 if(s.close==null)return badge("未列收盤");if(tests.on(s))return badge(filterLabels.on,"on");
 if(s.gapPct==null)return badge("三線待確認");
 return badge("差 "+num(s.gap,2)+" 元（"+num(s.gapPct,2)+"%）",s.near10?"near":"");
}
function status(s){return (s.limitUp?badge("漲停","limit"):"")+(s.attention?badge("注意","warn"):"")+(s.disposition?badge("處置","disp"):"")}
const labels=[{id:"all",name:"全部題材"},...groups];
function foldTools(){
 choose("ranking").open=false;
}
function selectTheme(id,filter="all"){foldTools();state.theme=id;state.stage="全部";state.segment="全部";state.optic="全部";state.filter=filter;state.q="";state.page=0;choose("positive").checked=false;choose("record").checked=false;choose("buyOnly").checked=false;choose("q").value="";render()}
function metrics(){
 choose("metrics").innerHTML=[["all","研究個股",lab.stocks.length],["limit","收盤漲停",lab.stocks.filter(tests.limit).length],["on","站上三線",lab.stocks.filter(tests.on).length],["near5","尚差 5% 內",lab.stocks.filter(tests.near5).length],["near","尚差 10% 內",lab.stocks.filter(tests.near).length]].map(([key,name,value])=>'<button class="metric" data-metric="'+key+'"><strong>'+value+'</strong><span>'+name+'</span></button>').join("");
}
function coreQuotes21(g){
 const all=sessionQuotes(g);
 if(!g.benchmark)return all;
 return all.filter(q=>q[0]===g.benchmark);
}
function quoteGroup(g){
 const one=coreQuotes21(g).map(quote).join("")||(g.benchmark?"SpaceX 此時段無報價，暫不排名。":"本時段未列直接對照，請參考下方台股。");
 const other=g.benchmark?sessionQuotes(g).filter(q=>q[0]!==g.benchmark):[];
 return '<div class="quotes">'+one+'</div>'+(other.length?'<details class="otherLeo"><summary>其他美股對照 · '+other.length+' 檔（不計入排行）</summary><div class="quotes">'+other.map(quote).join("")+'</div></details>':'');
}
function linkedUS(s){
 const keep=lab.directPeers[s.code]||[];
 if(!s.groups.length||!keep.length)return "";
 const seen=new Set(),cells=[];
 for(const g of groups)for(const q of sessionQuotes(g)){
  if(!keep.includes(q[0])||seen.has(q[0]))continue;
  seen.add(q[0]);cells.push(quote(q));
 }
 if(!cells.length)return "";
 return '<h3 class="dtsection">美股對照 · '+quoteTime()+'</h3><div class="quotes">'+cells.join('')+'</div><p class="dtmuted">只列同業、存託憑證或具名合作公司。股價表現與個別供貨金額無法直接換算。</p>';
}
function afterQuote(k){const a=lab.sessions[k].ah;return [k,a[1],a[0],a[2]]}
function quote(q){
 const r=lab.sessions[q[0]];return '<a class="quote" target="_blank" rel="noopener noreferrer" href="'+esc(q[3]?r.ahurl:r.url)+'">'+esc(q[0])+(q[0]==='SPCX'?' SpaceX':q[0]==='MMM'?' 3M':'')+' $'+esc(q[2])+' <b class="'+signClass(q[1])+'">'+signed(q[1])+'%</b>'+(q[3]?' <small>'+esc(q[3])+'</small>':'')+'</a>'}
const focusNames={"ai-glasses":"AI 眼鏡",memory:"記憶體 DRAM",storage:"NAND／SSD","storage-systems":"儲存系統",optics:"光通訊",nvidia:"輝達概念股",drone:"無人機",leo:"低軌衛星",robot:"機器人",pqc:"量子資安",cybersecurity:"一般資安",passive:"被動元件",wafer:"矽晶圓"};
const weekly=[...new Map(Object.values(lab.week).flat().map(j=>[j.url,j])).values()];
const newsByCode=new Map(lab.stocks.map(s=>[s.code,weekly.filter(j=>j.codes.includes(s.code))]));
function coverage(chosen){
 const id=chosen?.id||"all", articles=lab.week[id]||(chosen?[]:weekly);

 choose("droneNotice").hidden=id!=="all"&&id!=="drone";
 choose("nvIntro").hidden=id!=="nvidia";
 choose("focusTabs").innerHTML=Object.entries(focusNames).map(([k,name])=>{
  const count=lab.stocks.filter(s=>s.groups.includes(k)).length;
  return '<button type="button" data-hot="'+k+'" aria-pressed="'+(id===k)+'"><b>'+name+'</b><span>'+count+' 檔</span></button>';
 }).join("");
 choose("weekSources").innerHTML=chosen&&articles.length?'<details><summary>相關報導 · '+articles.length+' 則</summary>'+articles.map(j=>link(j.url,j.date+" "+j.media+" ｜ "+j.title)).join("")+"</details>":"";
}
choose("focusTabs").addEventListener("click",e=>{
 const k=e.target.closest("[data-hot]")?.dataset.hot;if(!k)return;
 const target=state.theme===k?"all":k;
 history.replaceState(null,"",target==="all"?"#stocks":"#"+target);
 selectTheme(target);
 if(["ai-glasses","pqc","cybersecurity","robot","nvidia","leo"].includes(target))choose("marketStart").scrollIntoView({block:"start"});
});
choose("jumpToOptics").addEventListener("click",e=>{e.preventDefault();choose("opticalResults").scrollIntoView({block:"start"});});
const opticalMembers=lab.stocks.filter(s=>s.groups.includes("optics"));
const opticsList=["全部","核心","延伸觀察",...lab.opticSectors,"興櫃"];
const inSector=(s,area)=>area==="全部"||(area==="核心"?!s.observation?.includes("optics"):area==="興櫃"?s.market==="興櫃":s.opticArea===area);
choose("opticFilters").addEventListener("click",e=>{
 const b=e.target.closest("[data-optic]");
 if(!b)return;
 state.optic=b.dataset.optic;state.page=0;
 render();
 choose("opticFilters").querySelector('[aria-pressed=true]').focus({preventScroll:true});
});
const segmentOrder={
 nvidia:lab.nvidiaSegments,
 robot:groups.find(g=>g.id==="robot").segments,
 memory:["DRAM 原廠","晶片設計","晶圓代工","記憶體模組"],
 storage:["NAND 原廠","控制晶片","快閃儲存"],
 drone:["整機交付","整機接單","飛控通訊","光學影像","動力電池","反制設備"],
 leo:["衛星 PCB","專用材料","射頻光學","地面設備","機構線束","半導體","電源","通訊服務"],
 "ai-glasses":["眼鏡品牌","電路板與材料","整機與模組","鏡頭與顯示","晶片與磊晶"],
 pqc:["IC 設計五檔","QKD 衛星通訊","企業導入","安全 IP","安全晶片","網安設備"],
 cybersecurity:["監控應變","網安設備","防護軟體","身分安全"]
};
const eyewearGroup=s=>s.eyewearStage==="自有品牌"?"自有品牌":s.observation?.includes("ai-glasses")?"方案與合作":"有出貨紀錄";
const stageMatch=s=>state.theme!=="ai-glasses"||state.stage==="全部"||eyewearGroup(s)===state.stage;
function segmentMatch(s,k,filter){
 if(k==="robot"&&filter==="人形應用")return robotCore(s);
 return filter==="全部"||s.segments?.[k]===filter||s.secondarySegments?.[k]?.includes(filter);
}
function renderSectors(k){
 const el=choose("subsectors"),list=segmentOrder[k];
 choose("eyewearStages").hidden=k!=="ai-glasses";
 el.hidden=!list;
 el.classList.toggle('robotSegments',k==="robot");
 if(!list){el.innerHTML="";return}
 const total=lab.stocks.filter(s=>s.groups.includes(k)),members=total.filter(stageMatch);
 if(k==="robot"){
  const button=key=>'<button type="button" data-scope="'+esc(key)+'" aria-pressed="'+(state.segment===key)+'">'+esc(key)+'<span>'+members.filter(s=>segmentMatch(s,k,key)).length+'</span></button>';
  el.innerHTML='<div class="robotScope" role="group" aria-label="機器人追蹤範圍">'+["全部","人形應用","延伸題材"].map(button).join("")+'</div>'+
   '<div class="robotRoles" role="group" aria-label="依人形機器人分工篩選">'+list.map(button).join("")+'</div>';
  return;
 }
 const stages=choose("eyewearStages");
 if(k==="ai-glasses"){
  const options=["全部","有出貨紀錄","自有品牌","方案與合作"];
  stages.innerHTML=options.map(key=>'<button type="button" data-stage="'+key+'" aria-pressed="'+(state.stage===key)+'">'+key+' <span>'+total.filter(s=>key==="全部"||eyewearGroup(s)===key).length+'</span></button>').join("");
 }
 el.innerHTML=["全部",...list.filter(v=>members.some(s=>segmentMatch(s,k,v)))].map(v=>'<button type="button" data-scope="'+esc(v)+'" aria-pressed="'+(v===state.segment)+'">'+esc(v)+' <span>'+members.filter(s=>segmentMatch(s,k,v)).length+'</span></button>').join("")+
 (k==="drone"?"<small>漢翔同時參與整機交付與反制系統，總數只計一次。</small>":"");
}
choose("eyewearStages").addEventListener("click",e=>{
 const key=e.target.closest("[data-stage]")?.dataset.stage;if(!key)return;
 state.stage=key;state.segment="全部";state.page=0;render();
 choose("eyewearStages").querySelector('[aria-pressed=true]').focus({preventScroll:true});
});
choose("subsectors").addEventListener("click",e=>{
 const b=e.target.closest("[data-scope]");
 if(!b)return;
 state.segment=b.dataset.scope;state.page=0;render();
 choose("subsectors").querySelector('[aria-pressed=true]').focus({preventScroll:true});
});
const sectorQueries=new Map([
 ["pqc","pqc"],["後量子密碼","pqc"],["後量子資安","pqc"],
 ...["機器人","機器人股","機器人概念股","機器人台股","robot","robots"].map(q=>[q,"robot"]),
 ["ai眼鏡","ai-glasses"],["智慧眼鏡","ai-glasses"],["ai智慧眼鏡","ai-glasses"],["aiglasses","ai-glasses"],["smartglasses","ai-glasses"],
 ...["資安","一般資安","量子資安"].flatMap(term=>["","股","概念股"].map(suffix=>[term+suffix,term==="量子資安"?"pqc":"cybersecurity"])),
 ["記憶體","memory"],["dram","memory"],["記憶體dram","memory"],["dram記憶體","memory"],["記憶體(dram)","memory"],
 ["nand","storage"],["nand/ssd","storage"],["nandflash","storage"],["nand快閃記憶體","storage"],
 ["儲存系統","storage-systems"],["低軌","leo"],["低軌衛星","leo"],["leo","leo"],["spacex","leo"],["spcx","leo"],...["輝達","輝達概念股","輝達晶片","輝達晶片受惠股","輝達受惠股","nvda","nvidia"].map(t=>[t,"nvidia"])
]);
function twThemeBreadth(chosen){
 if(!chosen)return "";
 const rows=lab.stocks.filter(s=>s.groups.includes(chosen.id)&&Number.isFinite(s.changePct));
 if(!rows.length)return "";
 const avg=rows.reduce((sum,s)=>sum+s.changePct,0)/rows.length;
 const up=rows.filter(s=>s.changePct>0).length,flat=rows.filter(s=>s.changePct===0).length,dn=rows.filter(s=>s.changePct<0).length;
 return '<p class="twbreadth31">台股 '+esc(sessionDay)+' 平均 <b class="'+signClass(avg)+'">'+signed(Number(avg.toFixed(2)))+'%</b>　漲／平／跌　'+up+'／'+flat+'／'+dn+'</p>';
}
function render(){
 const chosen=groups.find(g=>g.id===state.theme);
 const showOptics=chosen?.id==="optics";
 choose("opticTools").hidden=!showOptics;
 if(showOptics)choose("opticFilters").innerHTML=opticsList.map(label=>'<button type="button" data-optic="'+esc(label)+'" aria-pressed="'+(state.optic===label)+'">'+esc(label)+' <span>'+opticalMembers.filter(s=>inSector(s,label)).length+'</span></button>').join("");
 choose("themeMenu").innerHTML=labels.map((g,i)=>'<button class="themeBtn '+(g.id===state.theme?'active':'')+'" aria-pressed="'+(g.id===state.theme)+'" data-theme="'+g.id+'"><span>'+(!i?'ALL':String(i).padStart(2,'0'))+'</span><b>'+esc(g.name)+'</b><em>'+lab.stocks.filter(s=>!i||s.groups.includes(g.id)).length+'</em></button>').join("");
 choose("themePick").value=state.theme;
 choose("q").placeholder=showOptics?"股名、代號或產品，如 FAU":"搜尋股名、代號或主要產品";
 choose("q").setAttribute("aria-label",choose("q").placeholder);
 choose("themeHead").innerHTML=chosen?'<h3>'+esc(chosen.id==="robot"?"機器人台股圖鑑":chosen.name)+'</h3>'+(chosen.id==="robot"?robotSummary():"")+'<p>'+esc(chosen.description)+'</p>'+twThemeBreadth(chosen)+(hasDatedQuotes?'<p class="currentFeed">'+quoteTime()+'</p>':'')+quoteGroup(chosen):'<h3>全部研究個股</h3><p>依 '+groups.length+' 組題材編排，各組按主要產品與具體分工收錄。選取題材可查看美股'+(hasDatedQuotes?'報價（'+quoteTime()+'）':'盤中')+'對照。</p>';
 const chipLabels=Object.entries(filterLabels);
 if(chosen?.id==="robot")chipLabels.splice(3,0,["off","尚未站上"]);
 choose("chips").innerHTML=chipLabels.map(([k,v])=>'<button data-filter="'+k+'" aria-pressed="'+(state.filter===k)+'" class="'+(state.filter===k?'active':'')+'">'+v+'</button>').join("");
 if(chosen?.id==="silicon-photonics")choose("themeHead").insertAdjacentHTML("beforeend",'<a class="opBack" href="#optics">查看光通訊追蹤</a>');
 coverage(chosen);
 renderSectors(state.theme);
 const buying=choose("buyOnly").checked;
 
 const q=state.q.trim().toLowerCase();
 const sectorQuery=sectorQueries.get(q.normalize("NFKC").replace(/\s+/g,""));
 const humanQuery=/^人形機器人(?:股|概念股)?$/.test(q.replace(/\s+/g,""));
 const inRobotView=chosen?.id==="robot"||(!chosen&&(sectorQuery==="robot"||humanQuery));
 const perPage=inRobotView?Math.max(robotStocks.length,1):state.theme==="nvidia"?lab.stocks.length:15;
 const pool=(!chosen&&q)?Array.from(byCode.values()):lab.stocks;
 const matches=pool.filter(s=>(!chosen||s.groups.includes(chosen.id))&&(!showOptics||inSector(s,state.optic))&&stageMatch(s)&&segmentMatch(s,state.theme,state.segment)&&tests[state.filter](s)&&(!choose("positive").checked||s.eps>0)&&(!choose("record").checked||s.revenueHigh===true)&&(!buying||s.totalLots>0)&&(!q||(humanQuery?robotCore(s):sectorQuery?s.groups.includes(sectorQuery):[s.name,s.code,s.robotRole,s.robotStage,s.standalone?.role,s.eyewearStage||"",...(s.aliases||[]),s.opticArea?'光通訊':'',s.groups.includes('silicon-photonics')?'矽光子':'',s.opticArea,...s.groups.map(themeName),...s.groups.map(id=>s.roles[id]),...s.groups.map(id=>s.segments?.[id]),...Object.values(s.secondarySegments||{})].join(' ').toLowerCase().includes(q)||(s.name+s.code).toLowerCase().includes(q))));
 choose("opResult").textContent=state.optic+" · 符合 "+matches.length+" 檔";
 const ord=s=>s.groups.length?Math.min(...s.groups.map(id=>groups.findIndex(g=>g.id===id))):groups.length;
 matches.sort((a,b)=>{
  const sort=state.sort;
  if(sort==="default"&&inRobotView)return a.robotOrder-b.robotOrder;
  if(sort==="default"&&segmentOrder[state.theme]){
   const pos=s=>segmentOrder[state.theme].indexOf(s.segments[state.theme])+(state.theme==="ai-glasses"&&s.observation?.includes(state.theme)?10:0);
   return pos(a)-pos(b)||a.code.localeCompare(b.code);
  }
  if(sort==="default")return (a.limitUp===true?-1:0)-(b.limitUp===true?-1:0)||((!chosen&&ord(a)-ord(b))||0)||a.code.localeCompare(b.code);
  const f=sort==="gap"?"gapPct":sort==="return"?"changePct":sort==="five"?"totalFive":"totalLots";
  if(a[f]==null||b[f]==null)return Number(a[f]==null)-Number(b[f]==null)||a.code.localeCompare(b.code);
  return (sort==="gap"?1:-1)*(a[f]-b[f])||a.code.localeCompare(b.code);
 });
 const pages=Math.ceil(matches.length/perPage);
 state.page=Math.max(0,Math.min(state.page,pages-1));const from=state.page*perPage;
 choose("count").textContent=matches.length?'共 '+matches.length+' 檔 ｜ 顯示 '+(from+1)+'–'+Math.min(from+perPage,matches.length)+' 檔':'共 0 檔';
 choose("stocklist").innerHTML=matches.length?matches.slice(from,from+perPage).map(s=>'<button class="stock" data-stock="'+s.code+'" aria-label="查看 '+esc(s.code+' '+s.name)+'"><span><b>'+esc(s.name)+'</b><small>'+s.code+' · '+esc(s.market)+(s.extra?' · 補充股':'')+(s.market==='興櫃'?' · '+(s.code==='4980'?'11:35':s.code==='7415'?'14:00':'成交'):'')+(chosen?.id==="ai-glasses"?" · "+esc(s.eyewearStage):chosen&&chosen.id!=='nvidia'&&s.observation?.includes(chosen.id)?' · 延伸觀察':'')+'</small>'+segmentLabel(s,inRobotView?{id:"robot"}:chosen)+'</span><span class="price">'+displayPrice(s)+'<small class="'+(priorClose(s)?'priorClose':signClass(s.changePct))+'">'+(priorClose(s)?esc(s.lastTraded.label)+' 收盤':s.changePct==null?'未列示':signed(s.changePct)+'%')+'</small></span><span>'+status(s)+maLabel(s)+'</span><span class="more" aria-hidden="true">›</span></button>').join(""):'<p class="empty">這組條件沒有相符的個股。可切換題材或篩選條件。</p>';
 choose("pager").innerHTML=pages>1?'<button class="pageBtn" data-page="-1" '+(state.page===0?'disabled':'')+'>上一頁</button><span>'+(state.page+1)+' / '+pages+'</span><button class="pageBtn" data-page="1" '+(state.page===pages-1?'disabled':'')+'>下一頁</button>':'';
}
const field=(label,val)=>'<div class="field"><small>'+esc(label)+'</small><b>'+esc(val)+'</b></div>';
function spark(s){
 if(!s.trend||s.trend.length!==20||!s.trend.every(Number.isFinite))return "";
 const lo=Math.min(...s.trend),hi=Math.max(...s.trend);
 const pts=s.trend.map((v,i)=>[5+420*i/19,7+72*(hi-v)/(hi-lo||1)]);
 const line=pts.map(([x,y])=>x.toFixed(2)+","+y.toFixed(2)).join(" ");
 return '<div class="microchart"><div>20 日收盤走勢 <small>'+esc(labMeta.trendRange||"近 20 日")+'</small></div><svg aria-hidden="true" viewBox="0 0 430 88"><path d="M5 8H425 M5 44H425 M5 79H425" stroke="#47577b" stroke-dasharray="4 5"/><polyline points="'+line+'" fill="none" stroke="#8debe4" stroke-width="2.6" stroke-linejoin="round"/><circle cx="425" cy="'+pts.at(-1)[1]+'" r="4" fill="#ffb3db"/></svg><div class="axis"><span>區間低 '+num(lo)+'</span><span>區間高 '+num(hi)+'</span></div></div>';
}
function mentions(s){
 const shown=new Set(lab.stories.filter(j=>j.codes.includes(s.code)).map(j=>j.url));
 const items=new Map((newsByCode.get(s.code)||[]).filter(j=>!shown.has(j.url)).map(j=>[j.url,j]));
 if(!items.size)return "";
 return '<div class="reports"><h3 class="dtsection">相關報導與日期</h3>'+Array.from(items.values()).map(r=>link(r.url,r.date+" "+r.media+" ｜ "+r.title)).join("")+"</div>";
}
function analysisLines21(j){
 if(!j.up)return "";
 return '<div class="angles21">'+[['利多',j.up,'bull'],['風險',j.dn,'bear'],['追蹤',j.watch,'watch']].map(([label,copy,cls])=>'<p class="'+cls+'"><b>'+label+'</b>'+esc(copy)+'</p>').join("")+'</div>';
}
function analysisLinks21(j){
 return link(j.url,j.label)+(j.moreLinks||[]).map(([label,url])=>
   url.startsWith("#")?'<a href="'+esc(url)+'">'+esc(label)+'</a>':link(url,label)
 ).join("");
}
function impactLines(item){
 return '<div class="impactLines">'+[['利多',item.up],['利空',item.dn],['追蹤',item.watch]].map(([label,value])=>
   '<p><b>'+label+'</b><span>'+esc(value)+'</span></p>'
 ).join("")+'</div>';
}
function stockImpact(s){
 const issue=lab.chipPolicy?.impact?.[s.code]?lab.chipPolicy:null;
 if(!issue)return "";
 const item=issue.impact[s.code];
 return '<aside class="lawDetail"><h3>晶片管制案 · '+esc(item.view)+'</h3>'+
   '<strong>'+esc(item.angle)+'</strong>'+impactLines(item)+'<div class="lawRefs">'+
   link(issue.url,"路透｜法案進度")+link(item.source[1],item.source[0])+'</div></aside>';
}
function related(s){
 const links=lab.stories.filter(j=>j.codes.includes(s.code)).map(j=>["item-"+j.key,j.title]);
 for(const item of (lab.intl28||[]))if((item.codes||[]).includes(s.code))links.push([item.id,item.title]);
 return links.length?'<h3 class="dtsection">本期相關新聞</h3><div class="linkNews24">'+links.map(([id,title])=>'<a href="#'+esc(id)+'">'+esc(title)+'</a>').join("")+'</div>':"";
}
function profile28(s){
 const x=(lab.activity28||{})[s.code];
 if(!x)return "";
 const lines=[];
 if(x.weekly!=null)lines.push('<a href="#strength">強勢股 · 週漲 '+signed(x.weekly)+'%</a>');
 if(x.r!=null)lines.push(x.source?link(x.source,'現股當沖 '+num(x.r,2)+'%'):'<a href="#daytrade">現股當沖 '+num(x.r,2)+'%</a>');
 if(x.desk)lines.push(x.desk.source?link(x.desk.source,x.desk.name+' 買超約 '+num(x.desk.net,0)+' 張'):'<a href="#overnight">'+esc(x.desk.name)+' 買超約 '+num(x.desk.net,0)+' 張</a>');
 return lines.length?'<div class="stocktags" style="margin:.6rem 0">'+lines.join('')+'</div>':'';
}
function cesDetail(s){
 const d=s.ces;
 return d?'<aside class="lawDetail"><h3>CES 2027 · '+esc(d.sector)+' · '+(d.tag==='展出'?'預告展出':'延伸觀察')+'</h3><strong>'+esc(d.product)+'</strong><p>'+esc(d.why)+'</p><div class="lawRefs">'+link(d.source,d.media)+'<a href="#ces">回到 CES 專區</a></div></aside>':'';
}
function details(s){
 if(s.extra){
  choose("detailbody").innerHTML='<div class="dtlead"><div><small class="dtmuted">'+s.code+' · '+esc(s.market)+'</small><h2 id="detailname">'+esc(s.name)+'</h2></div><div class="dtprice"><b>'+(s.close==null?'無有效收盤':num(s.close)+' 元')+'</b><small class="'+signClass(s.changePct)+'">'+(s.changePct==null?'':signed(s.changePct)+'%')+'</small></div></div><p class="dtmuted">'+esc(sessionDay)+' 收盤 · CES 補充報價，不計入 '+lab.stocks.length+' 檔選股統計。</p><div>'+maLabel(s)+'</div>'+cesDetail(s)+spark(s)+'<div class="dtfields">'+[5,10,20].map(n=>field(n+' 日均線',s['ma'+n]==null?'資料不足':num(s['ma'+n],4)+' 元')).join('')+'</div>'+(!s.above&&s.gapPct!=null?'<p class="dtmuted">相對 '+esc(sessionDay)+' 均線，股價需達 '+num(s.staticTarget)+' 元，尚差 '+num(s.gap)+' 元（'+num(s.gapPct)+'%）。</p>':'')+'<div class="dtsources">'+link(s.priceURL||"https://stockanalysis.com/quote/"+(s.market==="上市"?"tpe":"tpex")+"/"+s.code+"/history/","個股日線")+'</div>';
  const dlg=choose("detail");if(!dlg.open)dlg.showModal();dlg.scrollTop=0;choose("close").focus({preventScroll:true});return;
 }
 const alt=s.market==="興櫃";
 const roleOrder=s.groups.includes(state.theme)?[state.theme,...s.groups.filter(g=>g!==state.theme)]:s.groups;
 const roleHTML=roleOrder.length?roleOrder.map(g=>'<div class="verified21"><div><b>'+esc(themeName(g))+(g==="nvidia"?" · "+esc(s.segments.nvidia)+" · "+esc(s.nvBasis):"")+(["memory","storage","leo","packtest","pqc","cybersecurity","ai-glasses","robot"].includes(g)&&s.segments?.[g]?' · '+esc(s.segments[g]):'')+(g==="robot"?" · "+esc(s.robotStage):g==="ai-glasses"?" · "+esc(s.eyewearStage):s.observation?.includes(g)?" · 延伸觀察":"")+'</b>'+link(s.roleSources[g],"查核來源")+'</div><span>'+esc(s.roles[g])+'</span></div>').join(""):s.standalone?'<div class="verified21"><div><b>'+esc(s.standalone.sector||"自動化設備")+'</b>'+link(s.standalone.source,"查核來源")+'</div><span>'+esc(s.standalone.role)+'</span></div>':'<p class="dtmuted">'+esc(s.newsRole||'')+' 本期新聞提及，未列入選股與題材統計。</p>';
 const rev=s.revenue==null?'尚未查得公告':(s.revenue>0 && s.revenue<1000000?num(s.revenue/10000,1)+' 萬元':num(s.revenue/100000000,5)+' 億元');
 const roleLinks=(s.sourceNotes||[]).map(([label,url])=>link(url,label)).join("");const priceClass=signClass(s.changePct);
 choose("detailbody").innerHTML='<div class="dtlead"><div><small class="dtmuted">'+s.code+' · '+esc(s.market)+'</small><h2 id="detailname">'+esc(s.name)+'</h2></div><div class="dtprice">'+'<b>'+(s.close==null&&!priorClose(s)?'無收盤資料':displayPrice(s)+' 元')+'</b><small class="'+priceClass+'">'+(priorClose(s)?esc(s.lastTraded.label)+' 最後收盤':s.changePct==null?'':signed(s.changePct)+'%')+'</small></div></div><p class="dtmuted">'+sessionDay+(priorClose(s)?' 減資換股停牌':alt?' 興櫃可查成交'+(s.code==='4980'?' 11:35':s.code==='7415'?' 14:00':'')+'，漲跌幅相較前一日均價':s.close==null?' 無有效價格':' 收盤')+'</p><div>'+maLabel(s)+status(s)+'</div>'+profile28(s)+cesDetail(s)+stockImpact(s)+'<h3 class="dtsection">台股業務與題材</h3><div class="dtbody">'+roleHTML+'</div>'+spark(s)+
 (hasDatedQuotes&&!priorClose(s)&&!(alt&&s.above==null)?'<div class="dtfields">'+[5,10,20].map(n=>field(n+' 日均線',s['ma'+n]==null?'資料不足':num(s['ma'+n],4)+' 元')).join('')+'</div>':'')+
 (s.maNote?'<p class="dtmuted">'+esc(s.maNote)+'</p>':'')+
 (s.nextTarget!=null?'<div class="dtfields">'+field(sessionDay+' 靜態門檻',num(s.staticTarget)+' 元')+field('次日試算門檻',num(s.nextTarget)+' 元')+'</div><p class="dtmuted">'+(!s.above&&s.gapPct!=null?'收盤距 '+sessionDay+' 門檻尚差 '+num(s.gap)+' 元（'+num(s.gapPct)+'%）。':'')+'下一交易日收盤若達 '+num(s.nextTarget)+' 元，即高於含當天價格的三條均線。'+(s.nextLimit&&s.nextTarget>s.nextLimit?'此價高於次日漲停價 '+num(s.nextLimit)+' 元，一般漲跌幅內無法達到。':'')+'</p>':(!s.above&&s.gapPct!=null?'<p class="dtmuted">相對 '+sessionDay+' 均線，股價需達 '+num(s.staticTarget)+' 元，尚差 '+num(s.gap)+' 元（'+num(s.gapPct)+'%）。</p>':''))+
 linkedUS(s)+related(s)+mentions(s)+'<h3 class="dtsection">營收與估值</h3><div class="dtfields">'+field(s.revenueYearMonth?(s.revenueYearMonth.replace("-"," 年 ")+" 月營收"):(labMeta.revenueMonthLabel||"最新月營收"),rev)+field("營收月增率",s.mom==null?"無法比較":signed(s.mom)+"%")+field("營收年增率",s.yoy==null?"無法比較":signed(s.yoy)+"%")+field("月營收是否創高",s.revenueHigh===true?"創可查歷史新高":s.revenueHigh===false?"未創新高":"待確認")+field(s.epsH1?'2026 上半年基本 EPS':s.staticNew&&!s.epsDirect?'2026 Q1–Q3 EPS 加總':'2026 前三季基本 EPS',s.eps==null?"未列示":num(s.eps)+" 元")+(s.code==="1717"?field('11 月每股稅前盈餘','0.15 元')+field('前 11 月每股稅前盈餘','2.55 元'):'')+(s.monthlyEPS?field(s.monthlyEPS.period+' 自結 EPS',s.monthlyEPS.value.toFixed(2)+' 元')+field('單月 EPS 年增率',s.code==='6241'?'由虧轉盈':signed(s.monthlyEPS.yoy)+'%'):'')+field(sessionDay+" "+(s.pbrTime?esc(s.pbrTime)+" ":"")+"股價淨值比",s.pbr==null?"未取得":num(s.pbr)+" 倍")+'</div><p class="dtmuted">'+esc((s.revenueBasis||'依可查歷月營收比較。').replaceAll('；','。'))+'</p>'+
 (priorClose(s)||alt?'':'<h3 class="dtsection">'+sessionDay+' 三大法人買賣超</h3><div class="dtfields">'+field("外資",funds(s.foreignLots))+field("投信",funds(s.trustLots))+field("自營商",funds(s.dealerLots))+field("三大法人合計",funds(s.totalLots))+'</div><h3 class="dtsection">近五日合計｜'+esc(labMeta.fiveDayRange||"近五個交易日")+'</h3><div class="dtfields">'+field("外資",funds(s.foreignFive))+field("投信",funds(s.trustFive))+field("自營商",funds(s.dealerFive))+field("三大法人合計",funds(s.totalFive))+'</div>')+
 '<h3 class="dtsection">交易公告</h3><p>'+esc(s.attention===true?sessionDay+' 列為注意股。':s.attention===false?sessionDay+' 未列入當日注意名單。':sessionDay+' 注意狀態尚待確認。')+' '+esc(alt?'處置另查櫃買公告。':s.disposition===true?reportDay+' 處置中，公告期間 '+s.dispositionStart+' 至 '+s.dispositionEnd+'。':s.disposition===false?reportDay+' 未列入有效處置名單。':reportDay+' 處置狀態尚待確認。')+'</p>'+
 '<div class="dtsources">'+(s.pbr==null?'':link(s.pbrURL||"https://stockanalysis.com/quote/"+(s.market==="上市"?"tpe":"tpex")+"/"+s.code+"/statistics/","估值來源"))+link(s.priceURL||"https://stockanalysis.com/quote/"+(s.market==="上市"?"tpe":"tpex")+"/"+s.code+"/history/",alt?"興櫃行情":"個股日線")+(s.flowLink?link(s.flowLink,"個股籌碼"):"")+(alt?link("https://www.tpex.org.tw/zh-tw/","興櫃行情查詢"):link(lab.marketLinks[s.market+"行情"],"每日行情")+link(lab.marketLinks[s.market+"法人"],"法人明細")+link(lab.marketLinks[s.market+"處置"],"處置公告"))+link("https://mops.twse.com.tw/mops/#/web/t05st10","公開資訊觀測站")+link(s.market!=="上市"?"https://www.tpex.org.tw/zh-tw/":"https://www.twse.com.tw/zh/","交易所資料")+(s.epsSource?link(s.epsSource,"EPS 來源"):"")+(s.revenueSource?link(s.revenueSource,"營收資料"):'')+roleLinks+'</div>';
 const dlg=choose("detail");if(!dlg.open)dlg.showModal();dlg.scrollTop=0;choose("close").focus({preventScroll:true});
}
function hashUpdate(){
 // Older bookmarks should lead to the relevant theme or the ranking.
 const previous=location.hash.match(/^#us-([A-Z]+)$/);
 if(previous){
  const theme=groups.find(g=>g.quotes.some(q=>q[0]===previous[1]));
  history.replaceState(null,"",theme?"#"+theme.id:"#stocks");
 }
 const redirects={"#afterhours":"#rank-after","#uscompare":"#ranking","#interests":"#ranking","#globalflow":"#world","#item-ind24":"#policy","#item-sp24":"#satellite","#item-nv22":"#chip-law","#item-nand24":"#item-dram24","#viewslist":"#yearend","#window":"#flows"};
 if(Object.hasOwn(redirects,location.hash)){
  history.replaceState(null,"",redirects[location.hash]);
  choose(location.hash.slice(1))?.scrollIntoView({block:"start"});
 }
 if(location.hash==="#rank-after"){
   usMode="after";
   document.querySelectorAll("[data-us-mode]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.usMode==="after")));
   renderRank();render();history.replaceState(null,"","#ranking");
 }
 if(location.hash==="#ranking"){
  if(choose("detail").open)choose("detail").close();
  const panel=choose(location.hash.slice(1));
  panel.open=true;
  panel.scrollIntoView({block:"start"});
  return;
 }
 if(location.hash==="#stocks"||groups.some(g=>location.hash==="#"+g.id))foldTools();
 if(location.hash==="#stocks"&&(state.theme!=="all"||state.filter!=="all")&&!choose("detail").open){selectTheme("all");return;}const group=groups.find(g=>location.hash==="#"+g.id);if(group){if(choose("detail").open)choose("detail").close();if(state.theme!==group.id)selectTheme(group.id);choose(["ai-glasses","pqc","cybersecurity","robot","nvidia","leo"].includes(group.id)?"marketStart":"stocks").scrollIntoView({block:"start"});return}const m=location.hash.match(/^#stock-(\d{4})$/);const s=m&&byCode.get(m[1]);if(s){details(s)}else if(choose("detail").open){choose("detail").close()}}
function closeDetail(){if(history.state?.detail){history.back()}else{history.replaceState(null,"",location.pathname+location.search);hashUpdate()}}
choose("themePick").innerHTML=labels.map((g,i)=>'<option value="'+g.id+'">'+(i?String(i).padStart(2,'0')+'　':'')+esc(g.name)+'</option>').join("");
choose("themePick").addEventListener("change",e=>{const t=e.target.value;history.replaceState(null,"",t==="all"?"#stocks":"#"+t);selectTheme(t)});
choose("q").addEventListener("input",e=>{state.q=e.target.value;state.page=0;render()});choose("sort").addEventListener("change",e=>{state.sort=e.target.value;state.page=0;render()});
document.addEventListener("click",e=>{const b=e.target.closest("button");if(!b)return;const d=b.dataset;
 if(d.theme){history.replaceState(null,"",d.theme==="all"?"#stocks":"#"+d.theme);selectTheme(d.theme)}else if(d.filter){state.filter=d.filter;state.page=0;render()}else if(d.metric){history.replaceState(null,"","#stocks");selectTheme("all",d.metric);choose("stocks").scrollIntoView()}else if(d.page){state.page+=Number(d.page);render();choose("count").scrollIntoView({block:"nearest"})}else if(d.stock){if(!byCode.has(d.stock))return;history.pushState({detail:true},"","#stock-"+d.stock);hashUpdate()}
});
choose("close").onclick=closeDetail;choose("detail").addEventListener("cancel",e=>{e.preventDefault();closeDetail()});choose("detail").addEventListener("click",e=>{if(e.target===choose("detail")){const rect=e.target.getBoundingClientRect();if(e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom)closeDetail()}});window.addEventListener("popstate",hashUpdate);window.addEventListener("hashchange",hashUpdate);
document.addEventListener("click",event=>{
 const jump=event.target.closest('a[href="#ranking"],a[href="#stocks"]');
 if(jump&&jump.hash===location.hash&&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey)hashUpdate();
 const l=event.target.closest('a[href^="#stock-"]');
 if(!l||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
 event.preventDefault();history.pushState({detail:true},"",l.hash);hashUpdate();
});
 choose("methods").innerHTML=lab.method.paragraphs.map(p=>'<p>'+esc(p)+'</p>').join('')+'<p>'+Object.entries(lab.marketLinks).map(([name,url])=>link(url,name)).join('　')+'</p>';
for(const id of ["positive","record","buyOnly"]){
 choose(id).addEventListener("change",event=>{


  state.page=0;
  render();
 });
}
function renderRank(){
 const ranking=lab.groups.map(g=>{
  const quotes=coreQuotes21(g);
  const name=g.name;
  const pct=quotes.length?quotes.reduce((sum,q)=>sum+q[1],0)/quotes.length:null;
  return {name,pct,id:g.id,count:quotes.length,total:g.benchmark?1:g.tickers.length};
 }).filter(t=>Number.isFinite(t.pct)).sort((a,b)=>b.pct-a.pct);
 choose('rankInfo').textContent=(usMode==='after'?(labMeta.afterWindowLabel||('盤後相對正式收盤，台北 '+reportDay+' 各股成交快照。分數表示有報價檔數／追蹤檔數。')):(usCloseDay+' 美股收盤相較前收，矽晶圓缺報價。'))+' 低軌衛星採 SpaceX（SPCX）漲跌幅，其他題材採有報價個股的等權平均。點題材看台股。';
 choose("rankRows").innerHTML=ranking.map(({name,pct,id,count,total},i)=>
  '<li'+(id==='leo'?' class="leoRank"':'')+'><span class="place">'+String(i+1).padStart(2,"0")+'</span><a href="#'+id+'">'+esc(name)+(id==="leo"?' <small class="spcxNote">SpaceX</small>':usMode==="after"||count<total?' <small>'+count+'/'+total+'</small>':'')+'</a><strong class="'+signClass(pct)+'">'+signed(pct)+'%</strong></li>'
 ).join("");
}
renderRank();metrics();render();hashUpdate();
