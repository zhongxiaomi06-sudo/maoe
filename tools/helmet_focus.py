"""A fixed Tab and native-button route. Never set focus or synthesize activation."""

MONITOR = r"""
;(()=>{
 let run=null;
 const target=selector=>{
   const all=document.querySelectorAll(selector);
   if(all.length!==1)return null;
   const el=all[0];
   if(!(el instanceof HTMLButtonElement)||el.form||el.tabIndex<0||
      el.matches(':disabled,[form],[popovertarget],[commandfor]')||
      el.closest('a,form,[inert],[hidden],[aria-disabled=true i],[data-private]')||
      el.isContentEditable||el.querySelector('[data-private],a,input,textarea,select,button')||
      statusForDesktop().privateInput)return null;
   return el;
 };
 const active=s=>target(s.selector)===s.el&&document.hasFocus()&&
   document.activeElement===s.el&&s.el.matches(':focus')&&desktopTarget(s.selector)==='VISIBLE';
 // Only the fixed dial route may change pages in a native Space click.
 // Pin both buttons before dispatch, including the one on the hidden page.
 const unique=selector=>{
   const all=document.querySelectorAll(selector);
   return all.length===1?all[0]:null;
 };
 const dialPage=(shown,hidden)=>{
   const inPlan=shown.selector==='#start';
   const page=inPlan?'#plan':'#run', other=inPlan?'#run':'#plan';
   return active(shown)&&shown.el.closest('section')===unique(page)&&
     desktopTarget(page)==='VISIBLE'&&
     hidden.el===unique(hidden.selector)&&hidden.el.closest('section')===unique(other)&&
     unique(other)?.hidden===true&&desktopTarget(other)==='ABSENT'&&
     desktopTarget(hidden.selector)==='ABSENT'&&
     unique('#edit')?.hidden===true&&unique('#review')?.hidden===true;
 };
 const dialLanded=s=>dialPage(s.transfer,s)&&(s.transfer.selector==='#start'
   ? desktopTarget('#feedback')==='VISIBLE'
   : desktopTarget('#step')==='VISIBLE'&&unique('#step')?.innerText==='1 / 8');
 // A native Enter click can synchronously disable the very button it
 // activated. Only the sealed deck's checked next-question route may
 // release on the document body. Never allow a different focused control.
 const releasedNext=s=>s.question&&s.clicked&&s.el.isConnected&&s.el.disabled&&
   s.el===document.getElementById('next')&&document.hasFocus()&&
   document.activeElement===document.body&&!statusForDesktop().privateInput&&
   desktopTarget('#next')==='VISIBLE'&&desktopTarget('#counter')==='VISIBLE'&&
   desktopTarget('#prompt')==='VISIBLE'&&
   document.getElementById('counter').innerText==='第 '+(s.question+1)+' 题';
 globalThis.armButtonKey=(code,selector,advance=false,transfer=null)=>{
   const el=target(selector);
   run=null;
   if(!el)return false;
   const s={code,selector,el,tab:code==='Tab',down:false,up:false,landed:false,
            clicked:false,bad:false};
   if(!s.tab&&!active(s))return false;
   if(transfer!==null){
     if(advance!==false||code!=='Space'||
        !(selector==='#start'&&transfer==='#next'||selector==='#next'&&transfer==='#start'))
       return false;
     s.transfer={selector:transfer,el:unique(transfer)};
     if(!(s.transfer.el instanceof HTMLButtonElement)||!dialPage(s,s.transfer))return false;
     if(selector==='#next'&&(desktopTarget('#step')!=='VISIBLE'||
        unique('#step')?.innerText!=='8 / 8'||el.innerText!=='结束预演'))return false;
   }
   if(advance&&code==='Enter'&&selector==='#next'){
     const label=document.getElementById('counter')?.innerText;
     const m=/^第 ([1-9]|[1-3][0-9]|4[0-7]) 题$/.exec(label);
     if(m)s.question=Number(m[1])
   }
   run=s;
   return true;
 };
 const reject=e=>{
   run.bad=true;
   e.preventDefault();
   e.stopImmediatePropagation();
 };
 for(const name of ['keydown','keyup','click','focusin']){
   addEventListener(name,e=>{
     const s=run;
     if(!s)return;
     if(s.bad||!e.isTrusted)return reject(e);
     if(name==='focusin'){
       if(s.tab&&s.down&&!s.landed&&e.target===s.el)s.landed=true;
       else if(s.transfer&&s.down&&s.up&&s.clicked&&!s.landed&&
               s.activation.eventPhase===Event.AT_TARGET&&
               e.target===s.transfer.el&&dialLanded(s))s.landed=true;
       else s.bad=true;
       return;
     }
     if(name==='click'){
       if(s.tab||!s.down||s.clicked||e.detail!==0||e.target!==s.el||!active(s))return reject(e);
       if(s.transfer){
         if(!s.up||!dialPage(s,s.transfer))return reject(e);
         s.activation=e;
       }
       s.clicked=true;
       return;
     }
     if(e.code!==s.code||e.repeat||e.altKey||e.ctrlKey||e.shiftKey||e.metaKey)return reject(e);
     if(name==='keydown'){
       if(s.down||(!s.tab&&(e.target!==s.el||!active(s))))return reject(e);
       s.down=true;
     }else{
       if(s.down&&!s.up&&e.target===document.body&&releasedNext(s)){
         s.released=true;s.up=true;return
       }
       if(!s.down||s.up||e.target!==s.el||!active(s))return reject(e);
       s.up=true;
     }
   },true);
 }
 globalThis.buttonKeyObserved=finish=>{
   const s=run;
   if(finish)run=null;
   return !!s&&!s.bad&&s.down&&s.up&&(!s.released||releasedNext(s))&&
     (s.tab?s.landed&&active(s):s.clicked)&&
     (!s.transfer||s.landed&&dialLanded(s));
 };
})();
"""
