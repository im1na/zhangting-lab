"use strict";
(()=>{
 const bar=document.querySelector(".rankbar22");
 for (const b of bar.querySelectorAll("button")) b.addEventListener("click",()=>{
   for(const tab of bar.querySelectorAll("button")){
    tab.setAttribute("aria-pressed",String(tab===b));
    document.getElementById(tab.getAttribute("aria-controls")).hidden=tab!==b;
   }
 });
})();
