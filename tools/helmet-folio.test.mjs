import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {test} from 'node:test'
import {runInNewContext} from 'node:vm'
import {analyze} from './helmet-gesture.mjs'
import {fixture} from './helmet-folio-fixture.mjs'
import {link} from './helmet-folio.mjs'

const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')

test('six synthetic proofs bind the local ports and the ordered illustrations',()=>{
  const data=fixture(),r=analyze(data.input,true,true,true,true,true)
  assert.deepEqual(r.directCounts,[13,1,1])
  assert.deepEqual(r.context.tags,{div:3,span:0,i:1,b:0,em:0,other:0})
  assert.deepEqual(r.context.input,{parameters:1,single:true,uses:3,reads:2,distinct:2,
    nested:1,nestedReads:0,aliases:0,computed:0,writes:0,forwarded:1,other:0})
  assert.deepEqual(r.context.completion,{delay620:true,inside:true,sameParameter:true})
  const linked=link(data)
  assert.deepEqual(linked.foreground,['a6.png','a7.png','a8.png'])
  assert.deepEqual(linked.sound,['miss','hit'])
  assert.equal(linked.fx,'flash')
  assert.deepEqual(linked.ctx,['chapter','stage'])
  assert.deepEqual(linked.style,['--angle','--scale','locked'])
  assert.equal(linked.lockValue,'yes')
  assert.equal(linked.requireArrival,false)
  assert.deepEqual(link({...data,ctx:['chapter',null]}).ctx,linked.ctx)
  assert.deepEqual(Object.values(data.chapter),
    ['a0.png','a1.png','a2.png','a3.png','a4.png','a5.webp','a1.png'])
  assert.doesNotMatch(linked.text,/DISCARDED_|addEventListener|style\.transform/)
  assert.match(linked.text,/style\.translate/)
})

test('a separately pinned degree expression allows the two style roles to be inferred',()=>{
  const data=fixture(),{input}=data
  const old=input.source.match(/function position\([\s\S]*?\n\}/)[0]
  assert.equal(hash(old),input.display.position)
  const next=old.replace('"0deg"','0+"deg"')
  input.source=input.source.replace(old,next)
  input.sha256=hash(input.source)
  input.display.position=hash(next)
  assert.throws(()=>link(data),/GESTURE_HISTORY/)
  const r=analyze(input,true,true,true,true,true)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(v=>v.proof)
  assert.deepEqual(link({...data,proofs,style:[null,null,'locked']}).style,data.style)
})

test('an altered source, proof, illustration order or host mapping fails closed',()=>{
  const data=fixture(),[a,b,c]=data.foreground
  const rejects=(change,code)=>assert.throws(()=>link({...data,...change}),code)
  rejects({input:{...data.input,source:data.input.source+' '}},/GESTURE_SOURCE/)
  rejects({proofs:data.proofs.slice(1)},/GESTURE_HISTORY/)
  for(let i=0;i<data.proofs.length;i++){
    const proofs=data.proofs.slice()
    proofs[i]='0'.repeat(64)
    rejects({proofs},/GESTURE_HISTORY/)
  }
  rejects({foreground:[a,c,b]},/FOLIO_FOREGROUND/)
  rejects({foreground:[a,b,hash('spark')]},/FOLIO_FOREGROUND/)
  rejects({foreground:[a,b,b]},/FOLIO_IMAGES/)
  rejects({foreground:[a,b,'0'.repeat(64)]},/FOLIO_LITERAL/)
  for(const ctx of [['chapter','chapter'],['constructor',null],['chapter','wrong']])
    rejects({ctx},/FOLIO_CONTEXT/)
  for(const style of [['--angle','--angle','locked'],['--angle','--other','locked'],
    ['--angle','--scale','missing']])rejects({style},/FOLIO_STYLE/)
})

test('only the first argument of the pinned constructor supplies foreground names',()=>{
  const data=fixture(),{input}=data
  const old=input.source.match(/sampleTable\.collect=function[\s\S]*?\n};/)[0]
  assert.equal(hash(old),input.pins[0])
  // A second, local five-parameter binding also has seven direct call sites.
  // It is not the display helper, even though its spelling and arity match.
  const local=['b0.png','b1.png','b2.png']
  const shadow=[
    '{const position=(key,x,y,w,opt)=>key;',
    ...local.map(key=>'position("'+key+'",10,12,13,{});'),
    'position(1,2,3,4);',...Array(3).fill('position(1,2,3,4,{});'),'}',
  ].join('\n')
  const next=old.replace('chapter.goal,50,68,35','chapter.goal,50,68,"bait.png"')
    .replace('const mark=meter',shadow+'\n  const mark=meter')
  input.source=input.source.replace(old,next)
  input.sha256=hash(input.source)
  input.pins[0]=hash(next)
  const r=analyze(input,true,true,true,true,true)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(v=>v.proof)
  const linked=foreground=>link({...data,proofs,foreground})
  assert.equal(linked(data.foreground).foreground.length,3)
  assert.throws(()=>linked(local.map(hash)),/FOLIO_FOREGROUND/)
  assert.throws(()=>linked([hash('bait.png'),...data.foreground.slice(1)]),/FOLIO_FOREGROUND/)
})

// A 500 x 800 stage with square mock images. The real bridge supplies centering via CSS.
function element(tag,klass){
  const classes=new Set()
  return {tag,klass,children:[],dataset:{},
    style:{setProperty(k,v){this[k]=v}},
    append(...children){this.children.push(...children)},
    setAttribute(k,v){this[k]=v},
    setPointerCapture(id){this.captured=id},
    classList:{add:k=>classes.add(k),remove:k=>classes.delete(k),contains:k=>classes.has(k),
      toggle:(k,on)=>on?classes.add(k):classes.delete(k)},
    getBoundingClientRect(){
      const [dx,dy]=(this.style.translate||'0 0').split(' ').map(parseFloat)
      const width=parseFloat(this.style.width)*5
      const left=parseFloat(this.style.left)*5+dx-width/2
      const top=parseFloat(this.style.top)*8+dy-width/2
      return {left,top,width,height:width,right:left+width,bottom:top+width}
    },
  }
}

test('linked synthetic gestures retain centering, locks and one delayed completion',()=>{
  const data=fixture(),linked=link(data)
  const mount=runInNewContext(linked.text+'\n__maoeMount',{},
    {timeout:1000,contextCodeGeneration:{strings:false,wasm:false}})
  const root=element('div'),ctx={[linked.ctx[0]]:data.chapter,[linked.ctx[1]]:root}
  const timers=[],completed=[],noise=[],pulses=[],sessions=[],cleanups=[]
  const node=(tag,klass)=>{
    assert.ok(['div','i'].includes(tag))
    return element(tag,klass)
  }
  const image=(key,klass,alt)=>({...element('img',klass),key,alt})
  const particles=()=>({[linked.fx](...args){pulses.push(args)}})
  const audio=Object.fromEntries(linked.sound.map(method=>[method,(...args)=>{
    assert.equal(args.length,0)
    noise.push(method)
  }]))
  // Exercise both paths of the shared end handler. Only a release forwards a
  // measured box to the scene. This shim does not test browser event trust.
  function session(el,install,commit,own){
    assert.equal(own,true)
    const listeners=new Map()
    let event
    install((kind,fn)=>listeners.set(kind,fn),(...args)=>{
      if(event==='pointerup')commit(...args)
    })
    assert.equal(listeners.size,4)
    assert.equal(listeners.get('pointercancel'),listeners.get('pointerup'))
    sessions.push({el,send(kind,x,y){
      event=kind
      listeners.get(kind)({pointerId:2,clientX:x,clientY:y})
      event=null
    }})
    return ()=>listeners.clear()
  }
  mount(node,image,particles,audio,value=>completed.push(value),(fn,ms)=>{
    assert.equal(ms,620)
    timers.push(fn)
  },session,fn=>cleanups.push(fn))(ctx)
  const [back,mid,front,meter,...effects]=root.children
  assert.equal(effects.length,3)
  assert.deepEqual(back.children.map(img=>img.key),['a0.png'])
  assert.deepEqual(meter.children.map(dot=>dot.tag),['i','i','i'])
  const sprite=el=>{
    assert.equal(el.tag,'div')
    assert.equal(el.children.length,1)
    assert.equal(el.children[0].tag,'img')
    assert.equal(el.style['--angle'],'0deg')
    assert.equal(el.style['--scale'],'1')
    return el.children[0].key
  }
  assert.deepEqual(front.children.map(sprite),linked.foreground)
  assert.deepEqual(mid.children.map(sprite),['a4.png','a5.webp','a1.png','a2.png','a3.png'])
  const places=mid.children.map(({style:s})=>[s.left,s.top,s.width])
  assert.deepEqual(places[0],['50%','68%','35%'])
  assert.deepEqual(places.slice(2),['20%','50%','80%'].map(x=>[x,'35%','16%']))
  assert.deepEqual(sessions.map(s=>s.el),mid.children.filter(el=>el.role==='button'))
  const drag=(i,kind='pointerup',x=250)=>{
    const {el,send}=sessions[i]
    const before=el.getBoundingClientRect()
    send('pointerdown',100+i*150,280)
    send('pointermove',x,544)
    assert.equal(el.captured,2)
    if(!el.dataset.locked)assert.equal(el.getBoundingClientRect().left,x-40)
    send(kind,x,544)
    assert.deepEqual(el.getBoundingClientRect(),before)
    assert.equal(el.classList.contains('moving'),false)
  }
  drag(0,'pointercancel')
  assert.deepEqual(noise,[])
  drag(0,'pointerup',50)
  assert.deepEqual(noise,['miss'])
  assert.equal(sessions[0].el.dataset.locked,undefined)
  for(const i of [0,1,2]){
    assert.equal(timers.length,0)
    drag(i)
    assert.equal(sessions[i].el.dataset.locked,'yes')
    drag(i)
    assert.equal(meter.children.filter(dot=>dot.classList.contains('active')).length,i+1)
    assert.equal(pulses.length,i+1)
    assert.deepEqual(pulses[i],['spark',250,544])
  }
  assert.deepEqual(noise,['miss','hit','hit','hit'])
  assert.equal(timers.length,1)
  assert.equal(completed.length,0)
  timers[0]()
  assert.equal(completed.length,1)
  assert.equal(completed[0],ctx)
  assert.equal(cleanups.length,3)
  cleanups.forEach(fn=>fn())
})
