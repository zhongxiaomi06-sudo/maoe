"""Run only the pinned library and synthetic geometry, never a project scene."""

import asyncio
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engineering_ui as ui  # noqa: E402
import helmet_glb_library as library  # noqa: E402
import helmet_glb_render as render  # noqa: E402
import helmet_glb_sample as sample  # noqa: E402
import helmet_room_scope as scope  # noqa: E402

_NAMES = (
    "Scene Color PerspectiveCamera WebGLRenderer pixelRatio AmbientLight DirectionalLight "
    "Group BoxGeometry MeshStandardMaterial Mesh SphereGeometry MeshBasicMaterial TextureLoader "
    "RepeatWrapping PlaneGeometry CylinderGeometry CapsuleGeometry GLTFLoader Box3 Vector3 "
    "AnimationMixer Raycaster Vector2 Plane dispose"
).split()

_RUN = r"""async a=>{
 const THREE=await import("three"),{GLTFLoader}=await import("./examples/jsm/loaders/GLTFLoader.js");
 const create=__FACTORY__;
 const reject=f=>{try{f();return false}catch(e){return String(e.message).startsWith("ROOM_PLATFORM_")}};
 const orphan=document.createElement("canvas");
 const mount=(canvas,ratio)=>create(THREE,GLTFLoader,canvas,ratio);
 if(!reject(()=>mount(orphan,1)))return null;
 const prior=[];
 // Cache only the three synthetic same-page inputs across the two mounts.
 THREE.Cache.enabled=true;
 for(const pass of [0,1]){
  const canvas=document.body.appendChild(document.createElement("canvas"));
  const other=document.body.appendChild(document.createElement("canvas"));
  if([NaN,Infinity,0,5].some(x=>!reject(()=>mount(canvas,x))))return null;
  const scope=mount(canvas,pass?2:1);
  if(!Object.isFrozen(scope)||Object.keys(scope).join()!==a.names.join()||
    scope.pixelRatio!==pass+1||!reject(()=>new scope.WebGLRenderer({canvas:other})))return null;
  const options={antialias:true,alpha:false};
  const r=new scope.WebGLRenderer(pass?{...options,canvas}:options);
  if(r.domElement!==canvas||!reject(()=>new scope.WebGLRenderer({canvas})))return null;
  r.setPixelRatio(scope.pixelRatio);r.setSize(240/scope.pixelRatio,160/scope.pixelRatio,false);
  const gl=r.getContext();
  if(gl.drawingBufferWidth!==240||gl.drawingBufferHeight!==160)return null;
 const count={made:0,closed:0,revoked:0},first=URL.createObjectURL.bind(URL),last=URL.revokeObjectURL.bind(URL);
 const blobs=new Set();
 URL.createObjectURL=b=>{if(b.type!=="image/png")throw Error("mime");const u=first(b);blobs.add(u);count.made++;return u};
 URL.revokeObjectURL=u=>{if(!blobs.delete(u))throw Error("handle");count.revoked++;last(u)};
 const [atlas,rig,solid]=await Promise.all([
  new scope.TextureLoader().loadAsync(a.urls[0]),
  ...a.urls.slice(1).map(u=>new scope.GLTFLoader().setMeshoptDecoder(null).loadAsync(u))
 ]);
 const scene=new scope.Scene(),cam=new scope.PerspectiveCamera(50,1.5,0.1,60);
 cam.position.z=6;
 const plane=new scope.Mesh(new scope.PlaneGeometry(5,4),new scope.MeshBasicMaterial({map:atlas}));
 plane.position.z=-2;
 rig.scene.position.x=-1.4;solid.scene.position.x=1.4;
 scene.add(plane,rig.scene,solid.scene,new scope.AmbientLight(0xffffff,2));
 const mixers=[rig,solid].map(o=>{const m=new scope.AnimationMixer(o.scene); m.clipAction(o.animations[0]).play();return m});
 let loops=0,draws=[],paint=[],changes=0,prev;
 await new Promise((ok,no)=>{
   const budget=setTimeout(()=>no(Error('loop')),7000);
   r.setAnimationLoop(()=>{
    try{
     for(const m of mixers)m.update(0.2);
     r.render(scene,cam);
     draws.push(r.info.render.calls);
     const buf=new Uint8Array(240*160*4);
     gl.readPixels(0,0,240,160,gl.RGBA,gl.UNSIGNED_BYTE,buf);
     paint.push(buf.some((x,i)=>i%4!==3&&x>0));
     if(prev&&buf.some((x,i)=>x!==prev[i]))changes++;
     prev=buf;
     if(++loops===4){r.setAnimationLoop(null);clearTimeout(budget);ok()}
    }catch(e){no(e)}
   });
 });
 const clean=new Set();
 scene.traverse(o=>{if(!o.isMesh)return;clean.add(o.geometry);clean.add(o.material);if(o.material.map)clean.add(o.material.map);if(o.skeleton)clean.add(o.skeleton)});
 for(const m of mixers){m.stopAllAction();m.uncacheRoot(m.getRoot())}
 for(const o of clean){o.dispose();if(o.image instanceof ImageBitmap){o.image.close();if(!o.image.width)count.closed++}}
 scene.clear();
 const left=[r.info.memory.geometries,r.info.memory.textures];
 const good=gl.getError()===gl.NO_ERROR&&!gl.isContextLost();

  const lost=new Promise(resolve=>{
   const timer=setTimeout(()=>resolve(false),2500);
   canvas.addEventListener("webglcontextlost",e=>{
     clearTimeout(timer);resolve(e.isTrusted&&e.target===canvas&&gl.isContextLost());
   },{once:true});
  });
  if(pass)r.dispose();
  scope.dispose();scope.dispose();
  if(!reject(()=>new scope.WebGLRenderer({canvas})))return null;
  prior.push({good,draws,paint,changes,count,left,clips:[rig.animations.length,solid.animations.length],
    released:await lost,handles:blobs.size});
  canvas.remove();other.remove();
  URL.createObjectURL=first;URL.revokeObjectURL=last;
 }
 THREE.Cache.clear();THREE.Cache.enabled=false;
 return {prior,version:THREE.REVISION,denied:window.__maoeDenied};
}"""


def inputs():
    files, _ = library.read_library()
    assert set(files) == set(render._FILES)
    base = render._ROOT
    entries = {render._PAGE: ("document", "text/html", render._HTML)}
    entries.update({base+k: ("script", "text/javascript", b) for k, b in files.items()})
    urls = []
    for kind, mime, data, suffix in (
        ("image", "image/png", sample._texture(), ".png"),
        ("fetch", "model/gltf-binary", sample.sample(), ".glb"),
        ("fetch", "model/gltf-binary", sample.sample(skinned=False), ".glb"),
    ):
        key = "./r/"+hashlib.sha256(data).hexdigest()+suffix
        entries[base+key[2:]] = (kind, mime, data)
        urls.append(key)
    assert len(entries) == 8
    return entries, urls


class RoomMount(unittest.TestCase):
    async def observe(self):
        entries, urls = inputs()
        seen, done, fault = set(), [], []
        headers = ui.headers(render._HTML)
        headers["Content-Security-Policy"] = headers["Content-Security-Policy"].replace(
            "connect-src 'self';", "connect-src 'self' blob:; img-src 'self';")

        async with render.desktop._browser() as browser:
            ctx = await browser.new_context(offline=True, service_workers="block", permissions=[],
                                            accept_downloads=False, bypass_csp=False)

            async def route(task):
                req = task.request
                if (req.url in seen or req.url not in entries or req.method != "GET"
                        or req.frame != page.main_frame or req.redirected_from is not None
                        or req.resource_type != entries[req.url][0]
                        or req.is_navigation_request() != (req.url == render._PAGE)):
                    fault.append("request")
                    await task.abort()
                    return
                seen.add(req.url)
                _, mime, body = entries[req.url]
                await task.fulfill(content_type=mime, body=body, headers=headers)

            async def socket(ws):
                fault.append("socket")
                await ws.close()

            await ctx.route("**/*", route)
            await ctx.route_web_socket("**/*", socket)
            await ctx.add_init_script(script=ui.GUARD)
            page = await ctx.new_page()
            for name in ("page", "serviceworker", "requestfailed"):
                ctx.on(name, lambda *_: fault.append("context"))
            for name in ("frameattached", "pageerror", "popup", "crash", "dialog", "download", "worker"):
                page.on(name, lambda *_: fault.append("page"))
            page.on("console", lambda msg: fault.append("error") if msg.type == "error" else None)
            ctx.on("requestfinished", lambda q: done.append(q.url))
            try:
                await page.goto(render._PAGE, wait_until="load", timeout=15000)
                code = _RUN.replace("__FACTORY__", scope._PLATFORM.read_text(encoding="utf-8"))
                probe = await page.evaluate(code, dict(names=_NAMES, urls=urls))
                self.assertEqual((page.url, len(page.frames), len(ctx.pages)), (render._PAGE, 1, 1))
                self.assertFalse(page.workers or ctx.service_workers)
            finally:
                await ctx.close()
        self.assertEqual(seen, set(entries))
        self.assertEqual(sorted(done), sorted(seen))
        self.assertEqual(fault, [])
        return probe

    def test_both_pixel_ratios_and_teardown_orders(self):
        evidence = asyncio.run(asyncio.wait_for(self.observe(), 75))
        lap = dict(good=True, draws=[3]*4, paint=[True]*4, changes=3,
                   count=dict(made=1, closed=1, revoked=1), left=[0, 0], clips=[1, 1],
                   released=True, handles=0)
        self.assertEqual(evidence, dict(prior=[lap, lap], version="180", denied=False))


if __name__ == "__main__":
    unittest.main()
