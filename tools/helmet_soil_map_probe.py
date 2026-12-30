"""Offline first creation and second cached access, with no renderer or GPU."""

import asyncio
import hashlib
import re

import helmet_world_probe as host

CODES = frozenset({
    "SURFACE_HASH", "SURFACE_BIND", "SURFACE_TEXTURE", "SURFACE_FORMAT",
    "SURFACE_DIMENSIONS", "SURFACE_SAMPLING", "SURFACE_FLAT", "SURFACE_CACHE",
    "SURFACE_RELEASE", "SURFACE_POLICY", "SURFACE_TIMEOUT", "SURFACE_BROWSER",
    "SURFACE_SAMPLE", "SURFACE_CALL", "SURFACE_DIGEST",
})
_PROBE = host._POLICY + r"""
  let factory, api, started=false, duplicate=false;
  const digest=crypto.subtle.digest.bind(crypto.subtle);
  const U8=Uint8Array, size=Number.isSafeInteger;
  pin(window,"__maoeSurfaceBind",function(f,m){
    if(factory||started||arguments.length!==2||typeof f!=="function"||f.length!==0||
       !m||!frozen(m)||keys(m).length!==6||typeof m.DataTexture!=="function"){
      duplicate=true;
      return;
    }
    factory=f;
    api=m;
  });
  async function inspect(){
    if(started||!factory||duplicate)return "SURFACE_BIND";
    started=true;
    let first, second, outcome, releases=0;
    function released(e){if(e.target===first)releases++}
    const validFormat=t=>t.format===api.RGBAFormat&&t.type===api.UnsignedByteType&&
      t.colorSpace===api.NoColorSpace;
    const validSampling=t=>t.minFilter===api.LinearFilter&&t.magFilter===api.LinearFilter&&
      t.wrapS===api.ClampToEdgeWrapping&&t.wrapT===api.ClampToEdgeWrapping&&
      t.generateMipmaps===false;
    async function measure(){
      if(!clean())return "SURFACE_POLICY";
      first=factory();
      if(!(first instanceof api.DataTexture)||first.isDataTexture!==true||
         !first.image||first.version<1||!size(first.version))return "SURFACE_TEXTURE";
      first.addEventListener("dispose",released);
      if(!validFormat(first))return "SURFACE_FORMAT";
      if(!validSampling(first))return "SURFACE_SAMPLING";
      const {width,height,data:values}=first.image;
      if(!size(width)||width!==height||width<128||width>512||
          !(values instanceof U8)||proto(values)!==U8.prototype||
          values.length!==4*width*height)return "SURFACE_DIMENSIONS";
      const before=values.slice(),version=first.version;
      second=factory();
      if(second!==first||second.isDataTexture!==true||!validFormat(second)||!validSampling(second)||
         second.image.data!==values||second.version!==version||
         second.image.width!==width||second.image.height!==height||
         values.length!==before.length||releases!==0)return "SURFACE_CACHE";
      let mask=0;
      for(let i=0;i<before.length;i++){
        if(before[i]!==values[i])return "SURFACE_CACHE";
        if(before[i]!==before[i%4])mask|=1<<(i%4);
      }
      if(!mask)return "SURFACE_FLAT";
      let fingerprint="";
      try{
        const bytes=new U8(await digest("SHA-256",before));
        for(const n of bytes)fingerprint+=n.toString(16).padStart(2,"0");
      }catch{return "SURFACE_DIGEST"}
      return {side:width,bytes:before.length,channels:mask,sha256:fingerprint,
              requests:2,workers:0,graphics:0,calls:2,cached:true,releases:1};
    }
    try{outcome=await measure()}catch{outcome="SURFACE_CALL"}
    finally{
      try{
        if(second&&second!==first&&second instanceof api.DataTexture)second.dispose();
        if(first instanceof api.DataTexture){
          first.dispose();
          first.removeEventListener("dispose",released);
        }
      }catch{return "SURFACE_RELEASE"}
    }
    if(duplicate||!clean())return "SURFACE_POLICY";
    if(typeof outcome!=="string"&&releases!==1)return "SURFACE_RELEASE";
    return outcome;
  }
  pin(window,"__maoeHostProbe",inspect);
})()"""


def observer_digest():
    return hashlib.sha256((host.ui.GUARD + ";\n" + _PROBE).encode()).hexdigest()


def validate(value):
    def exact(field, wanted):
        return type(value.get(field)) is type(wanted) and value[field] == wanted

    expected = dict(requests=2, workers=0, graphics=0, calls=2, cached=True, releases=1)
    if not (type(value) is dict and set(value) == expected.keys() | {"side", "bytes", "sha256", "channels"}
            and all(exact(k, v) for k, v in expected.items())
            and type(value["side"]) is int and 128 <= value["side"] <= 512
            and exact("bytes", 4*value["side"]**2)
            and type(value["channels"]) is int and 0 < value["channels"] <= 15
            and type(value["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", value["sha256"])):
        raise ValueError("SURFACE_SAMPLE")


async def run(body, sha):
    if type(body) is not bytes or not 0 < len(body) <= 16_000_000 or hashlib.sha256(body).hexdigest() != sha:
        raise ValueError("SURFACE_HASH")
    loop = asyncio.get_running_loop()
    prior, failed = loop.get_exception_handler(), False

    def failure(*_):
        nonlocal failed
        failed = True

    loop.set_exception_handler(failure)
    try:
        async with host.desktop._browser(raster_2d=True) as browser:
            result = await asyncio.wait_for(host._page(browser, body, sha, None, _PROBE), timeout=55)
        if failed:
            raise ValueError("SURFACE_BROWSER")
        if type(result) is str:
            raise ValueError(result if result in CODES else "SURFACE_SAMPLE")
        validate(result)
        return result
    except TimeoutError:
        raise ValueError("SURFACE_TIMEOUT") from None
    except Exception as exc:
        code = exc.args[0] if type(exc) is ValueError and len(exc.args) == 1 else None
        if code == "HOST_POLICY":
            code = "SURFACE_POLICY"
        raise ValueError(code if type(code) is str and code in CODES else "SURFACE_BROWSER") from None
    finally:
        loop.set_exception_handler(prior)
