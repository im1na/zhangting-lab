"use strict";
(()=>{
 for(const bar of document.querySelectorAll('.lensSwitch[data-target]')){
  const board=document.getElementById(bar.dataset.target);
  const buttons=[...bar.querySelectorAll('button[data-lens]')];
  const rows=[...board.querySelectorAll('[data-set]')];
  function filter(btn){
   for(const b of buttons)b.setAttribute('aria-pressed',String(btn===b));
   const key=btn.dataset.lens;
   for(const row of rows)row.hidden=key!=='全部'&&!row.dataset.set.split(' ').includes(key);
  }
  for(const btn of buttons)btn.addEventListener('click',()=>filter(btn));
  filter(buttons[0]);
 }
})();
