"use strict";
document.getElementById("print-report").addEventListener("click", () => window.print());
const sessionButtons = document.querySelectorAll("[data-us-mode]");
for (const button of sessionButtons) {
  button.addEventListener("click", () => {
    usMode = button.dataset.usMode;
    for (const item of sessionButtons) item.setAttribute("aria-pressed", String(item.dataset.usMode === usMode));
    renderRank();
    render();
  });
}
(() => {
 function toggles(id,labels,fn){
  const node=choose(id);
  labels.forEach((label,i)=>{
   const btn=document.createElement("button");
   btn.type="button";
   btn.textContent=label;
   btn.setAttribute("aria-pressed",String(i===0));
   btn.onclick=()=>{
    for(const b of node.children)b.setAttribute("aria-pressed",String(b===btn));
    fn(i);
   };
   node.append(btn);
  });
 }
 const directions=["全部","利多","利空","分歧"];
 const dirCounts=directions.map((d,i)=>i===0?lab.stories.length:lab.stories.filter(x=>x.tone===d).length);
 const dirLabels=directions.map((d,i)=>d+" ("+dirCounts[i]+")");
 let current=0, expanded=false;
 const more=choose('morestories');
 function news(){
  const items=lab.stories.filter(x=>!current||x.tone===directions[current]);
  more.hidden=items.length<=10;
  more.textContent=expanded?'收合新聞':'顯示全部 '+items.length+' 則新聞';
  more.setAttribute('aria-expanded',String(expanded));
  if(!items.length){
   choose("stocknews").innerHTML='<p class="empty">本期無「'+esc(directions[current])+'」類別個股新聞。</p>';
   return;
  }
  choose("stocknews").innerHTML=items.slice(0,expanded?items.length:10).map(j=>{
   const validCodes=(j.codes||[]).filter(c=>byCode.has(c));
   const rows=validCodes.map(c=>{
    const s=byCode.get(c);
    const pct=s.changePct;
    const change=pct==null?'未列示':(pct>0?"+":"")+pct.toFixed(2)+"%";
    return '<a href="#stock-'+c+'"><b>'+esc(s.name)+' <small>'+c+'</small></b><span class="'+signClass(pct)+'">'+change+'</span><span class="'+signClass(s.totalLots)+'">'+(s.totalLots==null?'未列示':signed(Math.round(s.totalLots))+' 張')+'</span></a>';
   }).join("");
   const priceLinks=validCodes.filter(c=>byCode.get(c).priceURL).map(c=>link(byCode.get(c).priceURL,byCode.get(c).name)).join("");
   const prices=priceLinks?'<details class="quotes23"><summary>收盤報價來源</summary><div class="mrSources">'+priceLinks+'</div></details>':'';
   return '<article class="story" id="item-'+esc(j.key)+'"><div class="storycap"><small>'+esc(j.sector)+'</small><b class="stamp s'+esc(j.tone)+'">'+esc(j.tone)+'</b></div><h3>'+esc(j.title)+'</h3><p>'+esc(j.body)+'</p>'+analysisLines21(j)+'<div class="newstbl"><div><span>股名</span><span>'+esc(sessionDay)+' 漲跌</span><span>法人買賣超</span></div>'+rows+'</div><div class="mrSources">'+analysisLinks21(j)+'</div>'+prices+(j.topic?'<div class="stocktags"><a href="#'+esc(j.topic)+'">'+esc(themeName(j.topic))+'選股</a>'+(j.also?'<a href="#'+esc(j.also)+'">'+esc(themeName(j.also))+'選股</a>':'')+'</div>':'')+'</article>' ;
  }).join('');
 }
 toggles('newsfilter',dirLabels,i=>{current=i;expanded=false;news()});
 function openLinkedStory(){
  if(!location.hash.startsWith("#item-"))return;
  const id=location.hash.slice(1);
  if(!lab.stories.some(j=>"item-"+j.key===id))return;
  if(current)choose("newsfilter").children[0].onclick();
  if(!document.getElementById(id)){expanded=true;news()}
  document.getElementById(id)?.scrollIntoView({block:"start"});
 }
 window.addEventListener("hashchange",openLinkedStory);
 document.addEventListener('click',ev=>{
  const a=ev.target.closest('a[href^="#item-"]');
  if(a&&a.hash===location.hash)openLinkedStory();
 });
 more.onclick=()=>{expanded=!expanded;news();if(!expanded)choose('companies').scrollIntoView()};
 news();openLinkedStory();
 const listtypes=['三大法人','外資','投信','自營商'];
 let who=0,five=0;
 function update(){
  const key=['total','foreign','trust','dealer'][who]+(five?'Five':'Lots');
  const period=five?'近五日':sessionDay;
  const all=lab.stocks.filter(s=>Number.isFinite(s[key])).sort((a,b)=>b[key]-a[key]||a.code.localeCompare(b.code));
  const buys=all.filter(s=>s[key]>0),sells=all.filter(s=>s[key]<0).reverse();
  const pct=(100*buys.length/all.length).toFixed(1);
  const lower=buys.filter(s=>s.changePct<0).length;
  function ranking(data,type){
   return '<div class="flowtable"><h4 class="'+(type==='買超'?'rise':'fall')+'">'+type+'前五名 <small>單位／張</small></h4>'+data.slice(0,5).map((s,i)=>'<a href="#stock-'+s.code+'"><span class="order">'+(i+1)+'</span><b>'+esc(s.name)+' <small>'+s.code+'</small></b><strong class="'+signClass(s[key])+'">'+(s[key]>0?'+':'')+num(s[key],0)+'</strong></a>').join('')+'</div>';
  }
  choose('buyers').innerHTML='<div class="flowinfo"><div class="donut" style="--pct:'+pct+'%"><strong>'+pct+'%</strong><small>買超占比</small></div><div><h3>'+period+' '+listtypes[who]+'買超 '+buys.length+' 檔</h3><p>研究名單有 '+all.length+' 檔有買賣超資料，'+sells.length+' 檔賣超，'+(all.length-buys.length-sells.length)+' 檔買賣相抵。</p><p>其中，'+lower+' 檔獲買超卻在 '+esc(sessionDay)+' 收跌。</p></div></div><div class="flowtables">'+ranking(buys,'買超')+ranking(sells,'賣超')+'</div>';
 }
 toggles('who',listtypes,i=>{who=i;update()});
 toggles('period',[sessionDay+' 單日','近五日'],i=>{five=i;update()});
 update();
})();

(()=>{
 const range=choose('simRange');
 const vals=lab.taiex;
 const display=x=>x.toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2});
 function refreshLine(){
  const v=Number(range.value);
  choose('simClose').textContent=num(v)+' 點';
  const avgs=[5,10,20].map(n=>(vals.slice(1-n).reduce((a,x)=>a+Math.round(x*100),0)+v*100)/(n*100));
  const gap=v-Math.max(...avgs);
  const result=gap>0?'高出 '+display(gap)+' 點，站上三線':gap===0?'剛好碰線，尚未站上':'還差 '+display(-gap)+' 點，未過三線';
  choose('simResponse').innerHTML=avgs.map((x,i)=>'<span>'+[5,10,20][i]+' 日線 <b>'+display(x)+'</b></span>').join('')+'<strong class="'+(gap>0?'rise':'fall')+'">'+result+'</strong>';
  document.querySelectorAll('[data-level]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.level)===v)));
 }
 range.addEventListener('input',refreshLine);
 document.querySelectorAll('[data-level]').forEach(b=>b.addEventListener('click',()=>{range.value=b.dataset.level;refreshLine()}));
 refreshLine();
})();

(()=>{
 const buttons=document.querySelectorAll('#ranking [data-us-mode]');
 function mirror(){
  const box=choose('inlineSessions');if(!box)return;
  for(const b of box.children)b.setAttribute("aria-pressed",String(b.dataset.period===usMode));
 }
 const box=document.createElement('div');box.className='switcher';box.id='inlineSessions';box.setAttribute('aria-label','選股美股對照時段');
 for(const main of buttons){
  const b=document.createElement('button');b.type='button';b.dataset.period=main.dataset.usMode;
  b.textContent=main.textContent.replace('美股 ','');
  b.onclick=()=>main.click();main.addEventListener('click',mirror);box.append(b);
 }
 choose("themeHead").before(box);mirror();window.addEventListener('hashchange',mirror);
})();

"use strict";
(() => {
  const issue = lab.chipPolicy;
  const cards = choose('lawCards');
  const filters = choose('lawFilters');
  if (!issue?.impact || !cards || !filters) return;
  const {impact, impactOrder: order} = issue;
  const segments = [...new Set(order.map(code => impact[code].sector)), '全部'];
  for (const code of order) {
    const item = impact[code];
    const card = document.createElement('article');
    card.dataset.sector = item.sector;
    const heading = esc(item.name) + ' <small>' + esc(code) + '</small>';
    const stock = byCode.has(code) ? '<a href="#stock-' + esc(code) + '">' + heading + '</a>' : heading;
    const detail = byCode.has(code)
      ? '<a href="#stock-' + esc(code) + '" aria-label="查看' + esc(item.name) + '均線與籌碼">均線與籌碼</a>' : '';
    card.innerHTML = '<div class="lawStock"><h4>' + stock + '</h4><b>' + esc(item.view) +
      '</b></div><p class="lawAngle">' + esc(item.angle) + '</p>' + impactLines(item) +
      '<div class="lawRefs">' + link(item.source[1], item.source[0]) + detail + '</div>';
    cards.append(card);
  }
  function select(segment) {
    for (const b of filters.children) b.setAttribute('aria-pressed', String(b.dataset.sector === segment));
    for (const card of cards.children) card.hidden = segment !== '全部' && card.dataset.sector !== segment;
    cards.classList.toggle('lawThree', segment === '設備商');
  }
  for (const segment of segments) {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.sector = segment;
    b.setAttribute('aria-controls', cards.id);
    b.textContent = segment === '焦點' ? '輝達、台積電' : segment === '全部' ? '全部 ' + order.length + ' 檔' : segment;
    b.addEventListener('click', () => select(segment));
    filters.append(b);
  }
  select(segments[0]);
})();

(() => {
 const board=choose('eight');
 board.addEventListener('click', (event)=>{
   const a=event.target.closest('.themeLink24');
   if(!a||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||event.button!==0)return;
   const key=a.hash.slice(1);
   if(!groups.some(g=>g.id===key))return;
   event.preventDefault();
   if(usMode!=='current')document.querySelector('#ranking [data-us-mode="current"]').click();
   if(location.hash!==a.hash)history.pushState(null,'',a.hash);
   selectTheme(key);
   choose('marketStart').scrollIntoView({block:'start'});
 });
})();

(()=>{
 const cat=choose('cesCat'),filter=choose('cesFilters'),cnt=choose('cesCount');
 if(!cat||!filter||!cnt)return;
 const rows=[...document.querySelectorAll('.cesRow')];
 function select(){
  const group=cat.querySelector('[aria-pressed="true"]')?.textContent||'全部題材';
  const kind=filter.querySelector('[aria-pressed="true"]')?.textContent||'全部';
  for(const el of rows){
   const data=el.dataset;
   el.hidden=!(group==='全部題材'||group===data.category)||
     !(kind==='全部'||(kind==='預告展出'&&data.tag==='展出')||(kind==='延伸觀察'&&data.tag==='延伸')||(kind==='站上三線'&&data.above==='1')||(kind==='尚未站上'&&data.above==='0'));
  }
  const visible=rows.filter(el=>!el.hidden);
  cnt.textContent=visible.length?sessionDay+' 收盤　｜　'+visible.length+' 檔中，'+visible.filter(el=>el.dataset.above==='1').length+' 檔站上三線。點股名查均線與門檻。':'沒有同時符合的個股，請切換題材或篩選條件。';
 }
 for(const b of [cat,filter])b.addEventListener('click',e=>{
  const btn=e.target.closest('button');if(!btn)return;
  for(const option of b.children)option.setAttribute('aria-pressed',String(option===btn));
  select();
 });
 select();
})();

(()=>{
 for(const set of document.querySelectorAll('.tabs28')){
  const buttons=[...set.querySelectorAll('button[data-show28]')];
  for(const b of buttons)b.addEventListener('click',()=>{
   for(const el of buttons){
    el.setAttribute('aria-pressed',String(el===b));
    const target=choose(el.dataset.show28);
    if(target)target.hidden=el!==b;
   }
  });
 }
 function jumpToComparison(){
  const panel=document.getElementById(location.hash.slice(1));
  if(!panel||!panel.classList.contains('panel28'))return;
  const group=panel.closest('.tabs28');
  if(!group)return;
  const picked=[...group.querySelectorAll('button[data-show28]')].find(b=>b.dataset.show28===panel.id);
  if(!picked)return;
  if(panel.hidden)picked.click();
  group.scrollIntoView({block:'start'});
 }
 window.addEventListener('hashchange',jumpToComparison);
 document.addEventListener('click',e=>{
  const a=e.target.closest('a[href^="#"]');
  if(a&&a.hash===location.hash&&document.getElementById(a.hash.slice(1))?.classList.contains('panel28')){
   e.preventDefault();jumpToComparison();
  }
 });
 jumpToComparison();
 const opened=new Set();
 window.addEventListener('beforeprint',()=>{
  for(const fold of document.querySelectorAll('.fold28:not([open])')){opened.add(fold);fold.open=true;}
 });
 window.addEventListener('afterprint',()=>{
  for(const el of opened)el.open=false;
  opened.clear();
 });
 document.addEventListener('click',e=>{
  const btn=e.target.closest('.moreRowsBtn');
  if(!btn)return;
  const panel=btn.closest('.panel28');
  if(!panel)return;
  const extras=[...panel.querySelectorAll('tr.extraRow28')];
  const open=btn.dataset.expanded==='1';
  for(const tr of extras)tr.hidden=open;
  btn.dataset.expanded=open?'0':'1';
  btn.textContent=open?btn.dataset.labelMore:'收合清單（只看前 10 檔）';
 });
})();

(()=>{
 const board=choose('intl-rows');
 if(!board)return;
 const buttons=[...document.querySelectorAll('#international button[data-lens]')];
 for(const b of buttons)b.addEventListener('click',()=>{
  board.dataset.mode=b.dataset.lens;
  for(const other of buttons)other.setAttribute('aria-pressed',String(other===b));
 });
 const expanded=new Set();
 window.addEventListener('beforeprint',()=>{
  for(const d of board.querySelectorAll('details:not([open])')){expanded.add(d);d.open=true;}
 });
 window.addEventListener('afterprint',()=>{
  for(const el of expanded)el.open=false;
  expanded.clear();
 });
})();
