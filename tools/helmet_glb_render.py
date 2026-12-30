"""Model-only WebGL probe. No project code, arbitrary module URLs or image output."""

import asyncio
import re

import engineering_ui as ui
import helmet_browser as desktop
from helmet_glb_pose import POSE

_ROOT = "https://pose.invalid/"
_PAGE = _ROOT + "index.html"
_HTML = """<!doctype html><meta charset="utf-8"><title>Motion</title>
<script type="importmap">{"imports":{"three":"./build/three.module.js"}}</script>"""
_FILES = ("build/three.module.js", "build/three.core.js",
          "examples/jsm/loaders/GLTFLoader.js", "examples/jsm/utils/BufferGeometryUtils.js")
_FIELDS = {"meshes", "skinnedMeshes", "joints", "tracks", "clips", "samples",
           "movingClips", "visibleClips", "minPixels", "maxPixels"}

_RUN = r"""async profiles=>{
  "use strict";
  function must(valid,code){ if(!valid)throw Error(code); }
  const created=new Set(), used=new Set(), active=new Set();
  const make=URL.createObjectURL.bind(URL), revoke=URL.revokeObjectURL.bind(URL);
  const revokeAll=()=>{ for(const url of active)revoke(url);active.clear(); };
  const results=[];
  let renderer,cleaned=false,bitmapsClosed=0, stage="GLB_POSE_MODULE",remaining=[];
  try{
    const THREE=await import("three");
    const {GLTFLoader}=await import("./examples/jsm/loaders/GLTFLoader.js");
    must(THREE.REVISION==="180","GLB_POSE_REVISION");
    stage="GLB_POSE_WEBGL";
    renderer=new THREE.WebGLRenderer({antialias:false,alpha:true,preserveDrawingBuffer:true});
    renderer.setPixelRatio(1);
    renderer.setSize(256,256,false);
    renderer.setClearColor(0,0);
    const gl=renderer.getContext();
    must(gl instanceof WebGL2RenderingContext&&!gl.isContextLost(),stage);

    URL.createObjectURL=blob=>{
      const idx=remaining.findIndex(([mime,size])=>blob instanceof Blob&&
                                                         blob.type===mime&&blob.size===size);
      must(idx>=0,"GLB_POSE_IMAGE");
      remaining.splice(idx,1);
      const url=make(blob);
      must(url.startsWith("blob:"+location.origin+"/")&&!created.has(url),"GLB_POSE_BLOB");
      created.add(url);active.add(url);
      return url;
    };
    URL.revokeObjectURL=url=>{
      must(active.delete(url)&&used.has(url),"GLB_POSE_REVOKE");
      revoke(url);
    };
    for(let i=0;i<2;i++){
      const profile=profiles[i];
      const manager=new THREE.LoadingManager();
      let bad=false;
      manager.onError=()=>{bad=true;};
      manager.setURLModifier(url=>{
        must(active.has(url)&&!used.has(url),"GLB_POSE_URL");
        used.add(url);
        return url;
      });
      stage="GLB_POSE_BINARY";
      const response=await fetch("./"+i+".glb",{credentials:"omit",redirect:"error"});
      must(response.ok&&response.url===location.origin+"/"+i+".glb",stage);
      const model=await response.arrayBuffer();
      must(model.byteLength===profile.bytes,stage);
      stage="GLB_POSE_LOAD";
      remaining=profile.images.map(([mime,size])=>[mime,size]);
      const raw=await new GLTFLoader(manager).parseAsync(model,"");
      const materials=new Set(), geometries=new Set(), textures=new Set(),
            skins=new Set(), bitmaps=new Set();
      try{
        must(!bad&&!active.size&&!remaining.length&&raw.scenes.length===1&&
             raw.scene===raw.scenes[0],"GLB_POSE_PARSE");
        raw.scene.traverse(node=>{
          if(!node.isMesh)return;
          geometries.add(node.geometry);
          if(node.isSkinnedMesh)skins.add(node.skeleton);
          for(const m of [node.material].flat())materials.add(m);
        });
        for(const m of materials)for(const t of Object.values(m))if(t?.isTexture){
          textures.add(t);
          must(t.image instanceof ImageBitmap,"GLB_POSE_BITMAP");
          bitmaps.add(t.image);
        }
        must(bitmaps.size===profile.images.length&&[...bitmaps].every(b=>
              b.width===profile.width&&b.height===profile.height),"GLB_POSE_TEXTURE");
        stage="GLB_POSE_SAMPLE";
        const row=checkPose(THREE,raw,renderer);
        must(gl.getError()===gl.NO_ERROR&&!gl.isContextLost(),"GLB_POSE_CONTEXT");
        results.push(row);
      }finally{
        for(const group of [geometries,materials,textures,skins])for(const o of group)o.dispose();
        for(const b of bitmaps){b.close();if(!b.width&&!b.height)bitmapsClosed++;}
        renderer.renderLists.dispose();
      }
    }
    stage="GLB_POSE_RELEASE";
    must(!window.__maoeDenied&&active.size===0&&created.size===used.size&&
         bitmapsClosed===created.size,stage);
    renderer.dispose();
    renderer.forceContextLoss();
    cleaned=true;
    return {models:results,bitmapsClosed,blobsRevoked:created.size,disposed:true};
  }catch(e){
    const code=String(e?.message||"");
    return {error:/^GLB_POSE_[A-Z_]{2,32}$/.test(code)?code:stage};
  }finally{
    revokeAll();
    if(renderer&&!cleaned){ renderer.dispose();renderer.forceContextLoss(); }
  }
""" + POSE + "\n}"


def _require(test, code="GLB_POSE_POLICY"):
    if not test:
        raise ValueError(code)


def _row_valid(row, expected):
    return (type(row) is dict and set(row) == _FIELDS
            and all(type(v) is int and 0 <= v <= 65536 for v in row.values())
            and all(row[k] == v for k, v in expected.items())
            and 0 < row["minPixels"] <= row["maxPixels"] < 65536
            and 0 < row["clips"] and row["samples"] == 4*row["clips"]
            and row["movingClips"] <= row["clips"] and row["visibleClips"] <= row["clips"])


def _checked(raw, expected, count):
    if type(raw) is dict and set(raw) == {"error"}:
        code = raw["error"]
        _require(type(code) is str and re.fullmatch("GLB_POSE_[A-Z_]{2,32}", code))
        raise ValueError(code)
    _require(type(raw) is dict and set(raw) == {"models", "bitmapsClosed", "blobsRevoked", "disposed"}
             and raw["disposed"] is True
             and all(type(raw[k]) is int and raw[k] == count for k in ("bitmapsClosed", "blobsRevoked"))
             and type(raw["models"]) is list and len(raw["models"]) == len(expected) == 2
             and all(_row_valid(r, e) for r, e in zip(raw["models"], expected, strict=True)),
             "GLB_POSE_RESULT")
    return dict(raw, requests=7, workers=0, closed=True, modelsLoaded=2, sceneLoaded=False)


async def _drive(browser, entries, profiles, *, room=False):
    ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                    accept_downloads=False, bypass_csp=False)
    headers = ui.headers(_HTML)
    csp = headers["Content-Security-Policy"]
    # The model path alone needs blob handles. External textures have their
    # own fixed observer and receive no fetch permission or GLB loader.
    observer = _RUN
    if room:
        from helmet_room import RUN
        observer = RUN
        headers["Content-Security-Policy"] = csp.replace(
            "connect-src 'self';", "connect-src 'none'; img-src 'self';")
    else:
        headers["Content-Security-Policy"] = csp.replace("connect-src 'self';",
                                                       "connect-src 'self' blob:;")
    seen, done = set(), []
    denied = False

    def deny(*_):
        nonlocal denied
        denied = True

    async def route(task):
        req = task.request
        if (req.url in entries and req.url not in seen and req.method == "GET"
                and req.frame == page.main_frame and req.redirected_from is None):
            kind, mime, body = entries[req.url]
            if req.resource_type == kind and req.is_navigation_request() == (kind == "document"):
                seen.add(req.url)
                await task.fulfill(content_type=mime, body=body, headers=headers)
                return
        deny()
        await task.abort()

    async def socket(ws):
        deny()
        await ws.close()

    async def dialog(box):
        deny()
        await box.dismiss()

    try:
        await ctx.add_init_script(script=ui.GUARD)
        await ctx.route("**/*", route)
        await ctx.route_web_socket("**/*", socket)
        ctx.on("requestfailed", deny)
        ctx.on("requestfinished", lambda req: done.append(req.url))
        ctx.on("serviceworker", deny)
        page = await ctx.new_page()
        ctx.on("page", deny)
        page.on("dialog", dialog)
        for name in ("frameattached", "pageerror", "popup", "crash", "download", "worker"):
            page.on(name, deny)
        page.on("console", lambda msg: deny() if msg.type == "error" else None)
        await page.goto(_PAGE, wait_until="load", timeout=15000)
        try:
            result = await page.evaluate(observer, profiles)
        except Exception:
            raise ValueError("GLB_POSE_EVALUATE") from None
        _require(page.url == _PAGE and len(page.frames) == 1 and not page.workers and
                 len(ctx.pages) == 1 and not ctx.service_workers)
    finally:
        await asyncio.wait_for(ctx.close(), 10)
    if type(result) is dict and "error" in result:
        _checked(result, [], 0)
    _require(not denied)
    _require(seen == set(entries) and sorted(done) == sorted(seen), "GLB_POSE_REQUESTS")
    return result


async def _run(entries, profiles, *, room=False):
    failed = False

    def deny(*_):
        nonlocal failed
        failed = True

    asyncio.get_running_loop().set_exception_handler(deny)
    async with desktop._browser() as browser:
        result = await asyncio.wait_for(_drive(browser, entries, profiles, room=room), 70)
    _require(not failed)
    return result


def observe(files, models, rows, expected):
    _require(set(files) == set(_FILES) and len(models) == len(rows) == len(expected) == 2)
    entries = {_PAGE: ("document", "text/html", _HTML)}
    entries.update({_ROOT+p: ("script", "text/javascript", files[p]) for p in _FILES})
    profiles = []
    for index, (model, images) in enumerate(zip(models, rows, strict=True)):
        entries[_ROOT+str(index)+".glb"] = ("fetch", "model/gltf-binary", model)
        p = dict(bytes=len(model), images=[
            ["image/png" if item["png"] else "image/jpeg", item["bytes"]] for item in images])
        if images:
            _require(len({(i["width"], i["height"]) for i in images}) == 1)
            p.update(width=images[0]["width"], height=images[0]["height"])
        profiles.append(p)
    try:
        result = asyncio.run(asyncio.wait_for(_run(entries, profiles), 150))
    except ValueError:
        raise
    except TimeoutError:
        raise ValueError("GLB_POSE_TIMEOUT") from None
    except Exception:
        raise ValueError("GLB_POSE_DRIVER") from None
    return _checked(result, expected, sum(map(len, rows)))
