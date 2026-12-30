"""Read-only desktop layout checks for the browser's isolated monitor world."""

MONITOR = r"""
;let frameTrace;
globalThis.desktopReadability=async (groups,gridLayout)=>{
  const unstable='READABILITY_UNSTABLE', countError='READABILITY_COUNT';
  const sensitive='input,textarea,select,[role~=textbox i],[role~=searchbox i],'
    +'[data-private],[contenteditable]:not([contenteditable=false i])';
  const privateNode=el=>el&&(el.isContentEditable||el.closest(sensitive));
  const guard=el=>{
    if(privateNode(el)||el?.querySelector(sensitive))throw 'PRIVACY'
  };
  const visible=el=>el.checkVisibility({
    opacityProperty:true,visibilityProperty:true,contentVisibilityAuto:true
  });
  const outside=(r,b,x=true,y=true)=>
    (x&&(r.left<b.left-1||r.right>b.right+1))||
    (y&&(r.top<b.top-1||r.bottom>b.bottom+1));
  try{
    if(!Array.isArray(groups)||!groups.length||groups.length>16)return countError;
    let total=0;
    for(const row of groups){
      if(!Array.isArray(row)||row.length!==3)return countError;
      const [name,n,mode]=row;
      if(typeof name!=='string'||!/^[.#][A-Za-z_][A-Za-z0-9_-]{0,94}$/.test(name)||
         !Number.isInteger(n)||n<1||(total+=n)>128||
         !['frame','copy','hit'].includes(mode))return countError
    }
    const select=()=>{
      if(statusForDesktop().privateInput||privateNode(document.activeElement))throw 'PRIVACY';
      const result=[];
      for(const [name,n] of groups){
        const nodes=document.querySelectorAll(name);
        if(nodes.length!==n)throw countError;
        for(const el of nodes){guard(el);result.push(el)}
      }
      return result
    };
    const nodes=select(), unique=new Set(nodes);
    const owners=new Map();
    if(gridLayout){
      const [shell,stage,panel,grid,toolbar]=nodes;
      const from=5+groups[5][1], end=from+groups[6][1];
      const cells=nodes.slice(5,from);
      if(unique.size!==nodes.length||!shell.contains(stage)||!stage.contains(panel)||
         !panel.contains(grid)||shell.contains(toolbar)||toolbar.contains(shell)||
         cells.some(el=>!grid.contains(el)||el.localName!=='button')||
         nodes.slice(end).some(el=>!toolbar.contains(el)||el.localName!=='button'))
        return countError;
      const labelled=new Set();
      for(const label of nodes.slice(from,end)){
        const cell=label.closest('button');
        if(!cells.includes(cell)||labelled.has(cell))return countError;
        labelled.add(cell);
        owners.set(label,cell)
      }
      if(cells.some(el=>!labelled.has(el)&&!el.disabled))return countError
    }
    // Settle finite entrance effects once, before either side of the screenshot.
    // Do not freeze a moving screen, retry a sample or suppress trace drift.
    if(!frameTrace){
      const ready=async()=>{
        await document.fonts.ready;
        await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
        const effects=document.getAnimations().filter(a=>{
          if(a.playState!=='running'||!a.effect)return false;
          const timing=a.effect.getComputedTiming();
          return Number.isFinite(timing.endTime)&&timing.endTime>0&&timing.endTime<=2000
        });
        if(effects.length>256)return false;
        await Promise.all(effects.map(a=>a.finished.catch(()=>{})));
        await document.fonts.ready;
        return true
      };
      let timer;
      const started=await Promise.race([
        ready(),new Promise(done=>{timer=setTimeout(()=>done(false),3000)})
      ]);
      clearTimeout(timer);
      if(!started)return 'READABILITY_START'
    }
    const sample=async()=>{
      const entries=await new Promise((resolve,reject)=>{
        let stamp,done=false;
        const pending=new Map();
        const finish=error=>{
          if(done)return;
          done=true;clearTimeout(timer);observer.disconnect();
          if(error)reject(error);else resolve(pending)
        };
        // A slow callback may be delivered in parts. Never merge different
        // sampling instants, duplicate targets or a partial set into a proof.
        const accept=rows=>{
          if(done)return;
          for(const entry of rows){
            if(!unique.has(entry.target)||pending.has(entry.target)||
               !Number.isFinite(entry.time)||(stamp!==undefined&&stamp!==entry.time))
              return finish('READABILITY_INTERSECTION');
            stamp=entry.time;
            pending.set(entry.target,entry)
          }
          if(pending.size===unique.size)finish()
        };
        const observer=new IntersectionObserver(accept);
        const timer=setTimeout(()=>{
          accept(observer.takeRecords());
          if(!done)finish(pending.size?'READABILITY_INCOMPLETE':'READABILITY_TIMEOUT')
        },4000);
        for(const el of unique)observer.observe(el)
      });
      const current=select();
      if(!entries||entries.size!==unique.size)throw 'READABILITY_INTERSECTION';
      if(nodes.some((el,i)=>el!==current[i]))throw 'READABILITY_REPLACED';
      if(document.fonts.status!=='loaded')throw 'READABILITY_FONT';
      const viewport={left:0,top:0,right:innerWidth,bottom:innerHeight};
      const trace=[innerWidth,innerHeight,scrollX,scrollY];
      const record=r=>trace.push(r.x,r.y,r.width,r.height);
      const styles=new Map();
      let walked=0,units=0,boxes=0,edges=0;

      // Use computed font sizes and ancestor zoom/transform scales, not glyph
      // heights. No text, attribute value or style string enters the result.
      const metrics=(el,depth=0)=>{
        if(depth>64)throw unstable;
        if(styles.has(el))return styles.get(el);
        const parent=el.parentElement?metrics(el.parentElement,depth+1):{x:1,y:1};
        const s=getComputedStyle(el), b=el.getBoundingClientRect();
        const factor=t=>t.endsWith('%')?parseFloat(t)/100:Number(t);
        const scale=s.scale==='none'?[1]:s.scale.split(/\s+/).map(factor);
        const zoom=factor(s.zoom);
        const m=new DOMMatrixReadOnly(s.transform==='none'?undefined:s.transform);
        const x=parent.x*zoom*Math.abs(scale[0])*Math.hypot(m.a,m.b);
        const y=parent.y*zoom*Math.abs(scale[1]??scale[0])*Math.hypot(m.c,m.d);
        const font=parseFloat(s.fontSize)*(s.writingMode==='horizontal-tb'?y:x);
        if(!Number.isFinite(font)||!m.is2D||s.perspective!=='none')throw unstable;
        const box=s.display!=='inline'&&s.display!=='contents';
        const clamp=parseInt(s.webkitLineClamp,10)>0||parseInt(s.lineClamp,10)>0;
        const clipX=box&&s.overflowX!=='visible', clipY=box&&(s.overflowY!=='visible'||clamp);
        const left=b.left+el.clientLeft*x, top=b.top+el.clientTop*y;
        const bounds={left,top,right:left+el.clientWidth*x,bottom:top+el.clientHeight*y};
        const shortened=(clamp&&(el.scrollHeight-el.clientHeight)*y>1)||
          (clipX&&s.textOverflow==='ellipsis'&&(el.scrollWidth-el.clientWidth)*x>1);
        const info={font,x,y,bounds,clipX,clipY,shortened};
        styles.set(el,info);
        record(b);
        trace.push(el,font,x,y,clipX,clipY,shortened,el.clientWidth,el.clientHeight);
        return info
      };
      const copy=(el,flags)=>{
        // Only inspect rendered geometry. Empty and collapsed whitespace have
        // no positive text rectangles and cannot serve as readable copy.
        const walker=document.createTreeWalker(el,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);
        const range=document.createRange();
        let found=false;
        for(let node=walker.nextNode();node;node=walker.nextNode()){
          if(++walked>4096)throw unstable;
          if(node.nodeType!==Node.TEXT_NODE)continue;
          if((units+=node.length)>65536)throw unstable;
          const owner=node.parentElement;
          if(!owner||!visible(owner))continue;
          range.selectNodeContents(node);
          for(const rect of range.getClientRects()){
            if(++boxes>4096)throw unstable;
            if(rect.width<=0||rect.height<=0)continue;
            found=true;
            trace.push(node);
            record(rect);
            if(metrics(owner).font<12)flags.small=true;
            if(outside(rect,viewport))flags.truncated=true;
            if(gridLayout){
              const cell=owners.get(el);
              const at=document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2);
              guard(at);
              trace.push(at);
              if(!cell?.contains(el)||!at||!cell.contains(at)||
                 outside(rect,cell.getBoundingClientRect()))flags.truncated=true
            }
            for(let p=owner;p;p=p.parentElement){
              if(++edges>65536)throw unstable;
              const info=metrics(p);
              if(info.shortened||outside(rect,info.bounds,info.clipX,info.clipY))
                flags.truncated=true
            }
          }
        }
        if(!found)flags.hidden=true
      };

      let index=0;
      const results=[];
      for(const [,count,mode] of groups){
        const row={count,hidden:0,clipped:0,truncated:0,blocked:0,small:0};
        for(let i=0;i<count;i++){
          const el=nodes[index++], entry=entries.get(el);
          const b=entry.boundingClientRect, v=entry.intersectionRect;
          const live=el.getBoundingClientRect();
          if(['x','y','width','height'].some(k=>Math.abs(b[k]-live[k])>0.05))
            throw 'READABILITY_MOVING';
          record(b);record(v);
          const area=b.width>0&&b.height>0;
          const intersects=entry.isIntersecting&&v.width>0&&v.height>0;
          const flags={
            hidden:!area||!intersects||!visible(el),
            clipped:area&&(!intersects||outside(b,v)),
            truncated:false,blocked:false,small:false
          };
          if(mode==='copy')copy(el,flags);
          if(mode==='hit'){
            const hit=area?document.elementFromPoint(b.left+b.width/2,b.top+b.height/2):null;
            guard(hit);
            trace.push(hit);
            flags.blocked=!hit||!el.contains(hit)
          }
          for(const [key,value] of Object.entries(flags)){
            trace.push(value);
            if(value)row[key]++
          }
        }
        results.push(row)
      }
      return {trace,results}
    };
    const first=await sample(), second=await sample();
    const matches=a=>a.length===second.trace.length&&a.every((v,i)=>v===second.trace[i]);
    if(!matches(first.trace))return 'READABILITY_MOVING';
    if(frameTrace&&!matches(frameTrace))return 'READABILITY_CAPTURE';
    frameTrace=frameTrace?null:second.trace;
    return second.results
  }catch(error){
    return ['PRIVACY',countError,'READABILITY_INTERSECTION','READABILITY_REPLACED',
      'READABILITY_INCOMPLETE','READABILITY_TIMEOUT',
      'READABILITY_MOVING','READABILITY_FONT'].includes(error)?error:unstable
  }
};
"""
