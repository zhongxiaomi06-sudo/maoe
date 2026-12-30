"""A synthetic five-module graph for the private surface-only API."""

import hashlib
import os
from pathlib import Path


def sha(body):
    return hashlib.sha256(body.encode()).hexdigest()


def hashes(files):
    return dict(files=files, sha256={n: sha(v) for n, v in files.items()})


def fixture():
    module = """
      import * as T from 'three/webgpu'
      import {next, count, a1, a2, a3} from './values'
      import {unit, prop1} from './table'
      import {offset} from './base'
      const n = 160
      export const meta = {width: n}
      export const alpha = () => 255
      export const base = () => 10
      export const lift = () => 120
      export const tap = () => 0
      export function sample(i:number){return next(i)+count+a1+a2+a3+unit+prop1+offset}
      let stored:T.DataTexture | null = null
      export function make(){
        if(stored) return stored
        const buf=new Uint8Array(n*n*4)
        for(let j=0;j<n*n;j++){
          buf[j*4] = sample(j)%256
          buf[j*4+3] = alpha()
        }
        const obj = new T.DataTexture(buf,n,n,T.RGBAFormat,T.UnsignedByteType)
        obj.minFilter = obj.magFilter = T.LinearFilter
        obj.wrapS = obj.wrapT = T.ClampToEdgeWrapping
        obj.colorSpace=T.NoColorSpace
        obj.generateMipmaps = false
        obj.needsUpdate=true
        stored=obj
        return obj
      }
    """
    values = """
      import {other} from '../levels/one'
      import {unit,prop1} from './table'
      import {offset, edge} from './base'
      export const next=(i:number)=>i+other+unit+prop1+offset+edge
      export const count=0,a1=0,a2=0,a3=0,a4=0,a5=0,a6=0
    """
    surface = dict(entry="data/generator.ts", **hashes({
        "data/generator.ts": module,
        "data/values.ts": values,
    }))
    prev = hashes({
        "data/base.ts": "export const offset=0,edge=0,b=0,c=0,d=0,e=0,f=0",
        "levels/one.ts": "export const other=0,one=0,two=0",
        "data/table.ts": "import {edge} from './base';export const unit=edge," +
                         ",".join(f"prop{n}=0" for n in range(1, 34)),
        **{f"other/world{n}.ts": "throw Error('must not execute');" for n in range(5)},
    })
    library = Path(os.environ["MAOE_PINNED_LIBRARY"])
    prev["library"] = {name: (library / name).read_text() for name in [
        "LICENSE", "package.json", "build/three.core.js",
        "build/three.tsl.js", "build/three.webgpu.js"]}
    return prev, surface
