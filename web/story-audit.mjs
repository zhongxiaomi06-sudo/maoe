import {constant,refNames} from './story-ast.mjs';
import {riskFindings} from './story-risk.mjs';
export function auditStories({id,files}){
 const data='server/src/pantry/pantry.data.ts',ap='server/src/pantry/pantry.assets.ts',jp='.tmp/eazo-original/zh-CN.json';
 const book=constant(files[data],'PANTRY_BOOK')||{},all=constant(files[data],'PANTRY_STORIES')||[],dict=constant(files[ap],'PANTRY_ASSETS')||{},orig=JSON.parse(files[jp]).story;
 const originals=Object.fromEntries(Object.entries(orig).filter(([,v])=>v?.ch1)),findings=[...riskFindings(files)],stories=[],used=new Set(refNames(book)),backgrounds=new Set();
 const fields=['title','sub','blurb','gate','endingNoName','endingLine','cardName'],cf=['label','prompt','hint','done','short'];
 let texts=0,matched=0,chapters=0;
 const line=o=>typeof o?.$line==='number'?o.$line:o?.$line?.line||1;
 const add=(code,source,o)=>findings.push({priority:'P1',code,source,line:line(o)});
 const validUrl=(name,sid,o)=>{const v=dict[name],u=v?.url;if(!u)return;try{const x=new URL(u);if(x.hostname!=='lf-aihub.douyinpic.com')add('ASSET_HOST',ap,v);if(sid&&!x.pathname.split('/').includes(sid))add('ASSET_CARD',ap,v)}catch{add('ASSET_URL',ap,v)}};
 for(const [sid,o]of Object.entries(originals))if(!all.some(s=>s?.id===sid))add('STORY_MISSING',data,o);
 const seen=new Set();
 for(const s of all){
  const sid=s?.id;if(!originals[sid]){if(sid)add('STORY_EXTRA',data,s);continue}
  if(seen.has(sid)){add('STORY_DUPLICATE',data,s);continue}seen.add(sid);
  const o=originals[sid],issues=[];
  for(const k of fields){texts++;if(s[k]===o[k])matched++;else issues.push('TEXT_'+k.toUpperCase())}
  for(const n of refNames(s)){used.add(n);if(!dict[n])add('ASSET_MISSING',data,s)}
  const cs=Array.isArray(s.chapters)?s.chapters:[],out=[];
  for(let i=0;i<cs.length;i++){
   const c=cs[i],n=i+1,oc=o['ch'+n],ci=[],assets=[...new Set(refNames(c))],keys=cf;
   if(!oc)ci.push('CHAPTER_EXTRA');
   if(typeof c.type!=='string'||!/^[a-z][a-zA-Z]*$/.test(c.type))ci.push('CHAPTER_TYPE');
   if(c.bg)backgrounds.add(c.bg);
   if(oc)for(const k of cf){texts++;if(c[k]===oc[k])matched++;else ci.push('TEXT_'+k.toUpperCase())}
   for(const a of assets){if(!dict[a]){ci.push('ASSET_MISSING');add('ASSET_MISSING',data,c)}validUrl(a,sid,dict[a])}
   chapters++;issues.push(...ci);out.push({number:n,type:String(c.type||''),keys,assets,issues:[...new Set(ci)],line:line(c)});
  }
  for(let n=cs.length+1;o['ch'+n];n++){issues.push('CHAPTER_MISSING');add('CHAPTER_MISSING',data,s)}
  for(const x of issues)add(x.startsWith('TEXT_')?'TEXT_MISMATCH':x,data,s);
  stories.push({id:sid,chapters:out});
 }
 for(const n of used)validUrl(n,null,dict[n]);
 return{stories,findings,stats:{texts,matched,chapters,assets:Object.keys(dict).length,used:used.size,backgrounds:backgrounds.size}};
}
