"""Per-frame grid accent counts in the desktop monitor's isolated world."""

MONITOR = r"""
;globalThis.desktopAccents=(groups,opts,initial=false)=>{
  const scope='ACCENT_SCOPE';
  const sensitive='input,textarea,select,[role~=textbox i],[role~=searchbox i],'
    +'[data-private],[contenteditable]:not([contenteditable=false i])';
  const privateNode=el=>el&&(el.isContentEditable||el.closest(sensitive));
  const visible=el=>{
    if(!el.checkVisibility({
      opacityProperty:true,visibilityProperty:true,contentVisibilityAuto:true
    }))return null;
    const rect=el.getBoundingClientRect();
    return rect.width>0&&rect.height>0?rect:null
  };
  const seen=new Set();
  const select=(selector,count)=>{
    const nodes=document.querySelectorAll(selector);
    if(nodes.length!==count)throw scope;
    for(const el of nodes){
      if(privateNode(el)||el.querySelector(sensitive))throw 'PRIVACY';
      if(seen.has(el))throw scope;
      seen.add(el)
    }
    return Array.from(nodes)
  };
  try{
    if(statusForDesktop().privateInput||privateNode(document.activeElement))return 'PRIVACY';
    if(!Array.isArray(groups)||groups.length<8||groups.length>15||
       !opts||Object.keys(opts).length!==('trace' in opts?4:3))return scope;
    const {notice,mark,exporting}=opts;
    if(typeof notice!=='string'||!/^[.#][A-Za-z_][A-Za-z0-9_-]{0,94}$/.test(notice)||
       typeof mark!=='string'||!/^\.[A-Za-z_][A-Za-z0-9_-]{0,94}$/.test(mark)||
       typeof exporting!=='string'||!/^\.[A-Za-z_][A-Za-z0-9_-]{0,94}$/.test(exporting)||
       !document.body||document.body.matches(exporting))return scope;

    // Resolve the roles afresh after each action. A reset may replace the tiles.
    let total=0;
    const selectors=new Set([notice,mark,exporting]);
    if(selectors.size!==3)return scope;
    if('trace' in opts){
      if(typeof opts.trace!=='string'||!/^#[A-Za-z_][A-Za-z0-9_-]{0,94}$/.test(opts.trace)||
         selectors.has(opts.trace))return scope;
      selectors.add(opts.trace)
    }
    const roles=groups.map(([selector,count,mode],i)=>{
      if(typeof selector!=='string'||!/^[.#][A-Za-z_][A-Za-z0-9_-]{0,94}$/.test(selector)||
         selectors.has(selector)||!Number.isInteger(count)||count<1||(total+=count)>128||
         (i!==5&&i!==6&&count!==1)||mode!==(i<5?'frame':i===6?'copy':'hit'))throw scope;
      selectors.add(selector);
      return select(selector,count)
    });
    const [[shell],[stage],[panel],[grid],[toolbar],cells,captions]=roles;
    const buttons=roles.slice(7).map(([el])=>el);
    const [banner]=select(notice,1), stamps=select(mark,cells.length);
    if(!shell.contains(stage)||!stage.contains(panel)||!panel.contains(grid)||
       shell.contains(toolbar)||toolbar.contains(shell)||banner.parentElement!==toolbar||
       cells.some(el=>!(el instanceof HTMLButtonElement)||!grid.contains(el))||
       toolbar.querySelectorAll('button').length!==buttons.length||
       buttons.some(el=>!(el instanceof HTMLButtonElement)||!toolbar.contains(el)))return scope;
    const owners=new Set(cells), missing=new Set(cells);
    for(const caption of captions)if(!owners.delete(caption.closest('button')))return scope;
    for(const cell of owners)if(!cell.disabled)return scope;
    for(const stamp of stamps)if(!missing.delete(stamp.parentElement))return scope;

    const result={marks:0,oval:0,notices:0,overlap:0,clipped:0};
    if('trace' in opts){
      result.traces=0;
      const layers=document.querySelectorAll(opts.trace);
      if(layers.length>1||(initial&&layers.length))return scope;
      if(layers.length===1){
        const [svg]=select(opts.trace,1);
        if(!(svg instanceof SVGSVGElement)||svg.parentElement!==grid.parentElement||
           !(grid.compareDocumentPosition(svg)&Node.DOCUMENT_POSITION_FOLLOWING)||
           !panel.contains(svg)||!svg.hasAttribute('viewBox')||
           svg.preserveAspectRatio.baseVal.align!==SVGPreserveAspectRatio.SVG_PRESERVEASPECTRATIO_NONE)
          return scope;
        const rect=svg.viewBox.baseVal,cs=getComputedStyle(svg);
        const a=svg.getBoundingClientRect(),b=grid.getBoundingClientRect();
        if(['left','top','right','bottom'].some(k=>Math.abs(a[k]-b[k])>6))return scope;
        const lines=Array.from(svg.children);
        const reference=document.createElement('div').style;
        reference.maskImage='linear-gradient(#0007,#0007)';
        if(rect.x!==0||rect.y!==0||rect.width!==100||rect.height!==100||
           cs.position!=='absolute'||cs.pointerEvents!=='none'||cs.mixBlendMode!=='multiply'||
           !reference.maskImage||cs.maskImage!==reference.maskImage||
           !lines.length||lines.length>16||lines.some(el=>!(el instanceof SVGLineElement)||
              el.children.length||getComputedStyle(el).pointerEvents!=='none'))return scope;
        if(visible(svg))result.traces=lines.filter(el=>{
          const style=getComputedStyle(el);
          // Accept computed sRGB paints only. An invisible stroke may still have
          // stroke-opacity 1 when the paint itself is transparent.
          const color=style.stroke.match(/^rgba?\([\d.]+,\s*[\d.]+,\s*[\d.]+(?:,\s*([\d.]+))?\)$/);
          return style.display!=='none'&&style.visibility==='visible'&&
              Number(style.opacity)>0&&color&&Number(color[1]??1)>0&&
              parseFloat(style.strokeWidth)>0&&parseFloat(style.strokeOpacity)>0&&
              el.getTotalLength()>0
        }).length
      }
    }
    for(const stamp of stamps){
      if(!visible(stamp))continue;
      // Layout dimensions ignore the stamp's animated rotation and scaling.
      if(!(stamp instanceof HTMLElement))return scope;
      const w=stamp.offsetWidth,h=stamp.offsetHeight;
      if(!w||!h)continue;
      result.marks++;
      if(Math.abs(w-h)>1)result.oval++
    }
    const box=visible(banner);
    if(box){
      result.notices=1;
      if(box.left<0||box.top<0||box.right>innerWidth||box.bottom>innerHeight)
        result.clipped=1;
      // Count an overlapping notice once, even if it covers several controls.
      if(buttons.some(button=>{
        const r=visible(button);
        return r&&box.left<r.right&&box.right>r.left&&box.top<r.bottom&&box.bottom>r.top
      }))result.overlap=1
    }
    return result
  }catch(error){
    return error==='PRIVACY'?error:scope
  }
};
"""
