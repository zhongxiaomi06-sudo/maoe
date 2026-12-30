"""Room textures only. No game, external URL, model or original decoder executes here."""

import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_glb_library as library  # noqa: E402
import helmet_glb_render as render  # noqa: E402
from helmet_room_images import DIMS, check_images  # noqa: E402

LIMIT = 1_150_000
_SAMPLE = dict(textures=10, foregrounds=2, textureDisposals=10, bitmapsClosed=2,
               glDraws=10, requests=15, closed=True, workers=0, sceneLoaded=False)
# Executed only in the engine's private page. Each image must contribute alpha
# over an independently cleared transparent background. Return no pixel data.
RUN = r"""async rows=>{
  const T=await import('three')
  if(T.REVISION!=='180'||rows.length!==12)return null
  const r=new T.WebGLRenderer({alpha:true,antialias:false,preserveDrawingBuffer:true})
  const size=192
  r.setSize(size,size,false)
  r.setClearColor(0,0)
  const gl=r.getContext(),loader=new T.TextureLoader()
  const scene=new T.Scene(),camera=new T.OrthographicCamera(-1,1,1,-1,0.1,10)
  camera.position.z=2
  const geometry=new T.PlaneGeometry(2,2)
  const pixels=new Uint8Array(size*size*4)
  const visible=a=>a.some((v,i)=>i%4===3&&v>0)
  const valid=(img,row)=>img.complete&&img.currentSrc===row[0]&&
    img.naturalWidth===row[1]&&img.naturalHeight===row[2]
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=size
  const ctx=canvas.getContext('2d',{willReadFrequently:true})
  let released=0,draws=0,closed=0
  try{
    for(const row of rows.slice(0,10)){
      const texture=await loader.loadAsync(row[0])
      const material=new T.MeshBasicMaterial({map:texture,transparent:true})
      const mesh=new T.Mesh(geometry,material)
      texture.addEventListener('dispose',()=>released++)
      try{
        if(!valid(texture.image,row))return null
        scene.add(mesh)
        r.clear()
        r.render(scene,camera)
        pixels.fill(0)
        gl.readPixels(0,0,size,size,gl.RGBA,gl.UNSIGNED_BYTE,pixels)
        if(gl.isContextLost()||gl.getError()!==gl.NO_ERROR||!visible(pixels)||
           r.info.render.calls!==1||r.info.memory.textures!==1)return null
        draws++
      }finally{
        scene.remove(mesh)
        material.dispose()
        texture.dispose()
        texture.image.removeAttribute('src')
      }
      if(r.info.memory.textures!==0)return null
    }
    for(const row of rows.slice(10)){
      const img=new Image()
      img.src=row[0]
      await img.decode()
      if(!valid(img,row))return null
      const bitmap=await createImageBitmap(img)
      try{
        if(bitmap.width!==row[1]||bitmap.height!==row[2])return null
        ctx.clearRect(0,0,size,size)
        ctx.drawImage(bitmap,0,0,size,size)
        if(!visible(ctx.getImageData(0,0,size,size).data))return null
      }finally{
        bitmap.close()
        img.removeAttribute('src')
      }
      if(bitmap.width||bitmap.height)return null
      closed++
    }
  }finally{
    canvas.width=canvas.height=0
    geometry.dispose()
    r.dispose()
    r.forceContextLoss()
  }
  return window.__maoeDenied===false?[draws,released,closed]:null
}"""


def _observe(files, pictures, dims):
    h.check(set(files) == set(render._FILES) and len(pictures) == len(dims) == 12, "ROOM_COUNT")
    entries = {render._PAGE: ("document", "text/html", render._HTML)}
    for k in render._FILES[:2]:
        entries[render._ROOT+k] = ("script", "text/javascript", files[k])
    rows = []
    for i, (data, (w, height)) in enumerate(zip(pictures, dims, strict=True)):
        mime = "image/png" if i == 11 else "image/webp"
        url = render._ROOT+"room-"+str(i)
        entries[url] = ("image", mime, data)
        rows.append([url, w, height])
    try:
        reply = asyncio.run(asyncio.wait_for(render._run(entries, rows, room=True), 150))
    except TimeoutError:
        raise ValueError("ROOM_TIMEOUT") from None
    except Exception:
        raise ValueError("ROOM_BROWSER") from None
    h.check(h.canonical(reply) == b"[10,10,2]", "ROOM_SAMPLE")
    return _SAMPLE.copy()


def verify(req):
    pics = check_images(req)
    files, proof = library.read_library()
    evidence = _observe(files, pics, DIMS)
    digest = h.sha(h.canonical(["room-images", 1, req["origins"], req["sha256"],
                                req["roles"], proof, evidence]))
    return dict(status="observed", libraryProof=proof, imageProof=digest, sample=evidence,
                accepted=False, submitted=False, modelCalls=0)


def main():
    try:
        h.check(len(sys.argv) == 1, "ROOM_INPUT")
        raw = sys.stdin.buffer.read(LIMIT+1)
        h.check(len(raw) <= LIMIT, "ROOM_LIMIT")
        req = json.loads(raw.decode("utf-8"), object_pairs_hook=h.unique)
        result = verify(req)
    except Exception as exc:
        code = h.reason(exc)
        print(json.dumps(dict(status="blocked", code=code if code.startswith("ROOM_") else "ROOM_INPUT",
                              accepted=False, submitted=False, modelCalls=0)))
        return 2
    print(h.canonical(result).decode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
