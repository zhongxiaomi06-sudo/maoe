// Server only. Never include this local list in Web assets or model prompts.
import {readFileSync} from 'node:fs'

function loadNames(){
  try{
    return readFileSync(new URL('../.maoe/private-names.txt',import.meta.url),'utf8')
      .split(/\r?\n/).map(v=>v.trim()).filter(Boolean).sort((a,b)=>b.length-a.length)
  }catch(error){
    if(error.code==='ENOENT')return []
    throw error
  }
}
const names=loadNames()

export function redactNames(text,source='',list=names){
  for(const name of list){
    if(!source.includes(name))text=text.replaceAll(name,'〔称呼已隐去〕')
  }
  return text
}
