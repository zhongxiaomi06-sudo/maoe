"""Optional discrete keyboard gestures on the bound thermal dial."""

# The canvas reaches both viewport edges vertically. Keep the outline inside.
STYLE = "#surface:focus-visible{outline:3px solid #ffe2a0;outline-offset:-5px}"
HINT = "左右方向键微调"


def validate(pair):
    """The observation supplies one allowed anchor, never arbitrary pointer coordinates."""
    if (type(pair) is not dict
            or any(type(k) is not str or type(v) is not int for k, v in pair.items())
            or pair != {"x": 305, "y": 658, "degrees": 5}):
        raise ValueError("THERMAL_KEYS")


def script(pair):
    """Insert directly after pointers(run) inside the surface mount."""
    validate(pair)
    return _SCRIPT


_SCRIPT = r"""
    {
      const dial=run.canvas,held=new Set();
      const dx=width/390,dy=height/844,angle=5*Math.PI/180;
      const x=(195+110*Math.cos(angle))*dx,offset=110*Math.sin(angle);
      let presses=0,hits=0,stepping=false;
      dial.tabIndex=0;
      dial.ariaKeyShortcuts="ArrowLeft ArrowRight";
      dial.dataset.keyPresses="0";
      dial.dataset.keyHits="0";
      // A miss or a second finger may be held without a captured scene drag.
      listen(window,"pointerdown",e=>held.add(e.pointerId),run);
      for(const type of ["pointerup","pointercancel"])
        listen(window,type,e=>held.delete(e.pointerId),run);
      listen(window,"pointermove",e=>{if(!e.buttons)held.delete(e.pointerId)},run);
      listen(window,"blur",()=>held.clear(),run);
      listen(document,"visibilitychange",()=>{if(document.hidden)held.clear()},run);
      const active=()=>current===run&&!run.events.signal.aborted&&run.ready&&
        !run.drag&&!held.size&&dial.isConnected&&!document.hidden&&
        document.activeElement===dial&&document.hasFocus();
      listen(dial,"keydown",e=>{
        if(stepping||!e.isTrusted||e.target!==dial||e.defaultPrevented||e.repeat||
          e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||
          (e.key!=="ArrowLeft"&&e.key!=="ArrowRight")||e.code!==e.key||!active())return;
        e.preventDefault();
        stepping=true;
        dial.dataset.keyPresses=String(++presses);
        let cancel=false;
        try{
          const hit=run.down(305*dx,658*dy);
          guard(typeof hit==="boolean");
          if(!hit)return;
          cancel=true;
          if(!active())return;
          // Screen coordinates increase downward. The scene owns all snapping.
          run.move(x,(658+(e.key==="ArrowRight"?offset:-offset))*dy);
          if(!active())return;
          run.up();
          cancel=false;
          dial.dataset.keyHits=String(++hits);
        }finally{
          try{if(cancel&&current===run&&!run.events.signal.aborted)run.cancel()}
          finally{stepping=false}
        }
      },run);
    }
"""
