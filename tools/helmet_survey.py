"""A local, no-order choice deck. The bound original module owns all state and scoring."""

import hashlib
import json
import re

import helmet_package as archive


def require(ok):
    if not ok:
        raise ValueError("DECK")


def identifier(value):
    return (type(value) is str and re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}", value)
            and not value.startswith("__") and value not in {
                "prototype", "constructor", "then", "toString", "valueOf", "default",
            })


def text_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def shortcut_steps(steps, data=None):
    """One complete deck with explicit checkpoints. No free-form key sequences."""
    require(type(steps) is list and len(steps) == 52 and all(type(s) is dict for s in steps))
    for i in range(24):
        pick, advance = steps[2*i:2*i+2]
        require(pick.get("key") in ("a", "b", "c", "d")
                and all(type(s.get("question")) is int for s in (pick, advance))
                and pick == dict(action="key", key=pick["key"], question=i+1)
                and advance == dict(action="key", key="Enter", question=i+1))
    require(steps[48] == dict(action="assert", selector="#result", transition=True)
            and steps[48]["transition"] is True)
    for s, selector in zip(steps[49:], ("#prompt", "#voteMark", "#count"), strict=True):
        digest = s.get("textSha256")
        require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest)
                and s == dict(action="assert", selector=selector, textSha256=digest))
    require(steps[51]["textSha256"] == text_hash("24 / 24"))
    if data is not None:
        require(len(data["questions"]) == 24)


STORY_MOVES = ("secondPrimary", "secondaryEnd", "start")
STORY_START = 54


def story_moves(steps):
    return ("firstPrimary", *STORY_MOVES) if len(steps) == 61 else STORY_MOVES


def story_deltas(steps):
    return (96, 264, 2048, -2048) if len(steps) == 61 else (360, 2048, -2048)


def story_mark(steps, index):
    moves = story_moves(steps)
    require(STORY_START <= index < STORY_START + len(moves))
    return moves[index - STORY_START]


# Isolated observer only. Read the final rendered line's bounds without
# returning any story text, changing focus or setting scrollTop.
STORY_MONITOR = r"""
;(()=>{
 const moves=__STORY_MOVES__,deltas=__STORY_DELTAS__,end=moves.length-1;
 let active=null,last=null,sequence=0;
 function snapshot(){
   const root=document.getElementById("stories"),more=document.getElementById("more");
   if(!root||!more||!more.parentElement.open||more.parentElement.parentElement!==root||
      statusForDesktop().privateInput||root.closest("[data-private]")||
      root.querySelector("[data-private]")||root.scrollHeight<=root.clientHeight)return;
   const parts=[...root.querySelectorAll("details>section")];
   if(parts.length!==3||parts.some((part,i)=>part.id!=="story"+(i+1)||
      part.dataset.rank!==(i===2?"secondary":"primary")))return;
   if(parts[2].querySelector("small")?.textContent!=="__SECONDARY_VOTES__ / 24 票")return;
   return {root,more,parts,top:root.scrollTop,pageY:scrollY}
 }
 function matches(s,p){
   return !!s&&!!p&&s.root===p.root&&s.more===p.more&&s.pageY===p.pageY&&
      s.parts.every((item,i)=>item===p.parts[i])
 }
 function visible(node,root,box){
   const b=root.getBoundingClientRect(),x=(box.left+box.right)/2,y=(box.top+box.bottom)/2;
   const clear=14;
   return node.checkVisibility({opacityProperty:true,visibilityProperty:true})&&
      box.width>0&&box.height>0&&box.top>=Math.max(0,b.top+clear)&&
      box.bottom<=Math.min(innerHeight,b.bottom-clear)&&box.left>=Math.max(0,b.left)&&
      box.right<=Math.min(innerWidth,b.right)&&node.contains(document.elementFromPoint(x,y))
 }
 globalThis.armStory=(i,x,y)=>{
   const s=snapshot();
   if(!s||active||i!==sequence||i>end||!s.root.contains(document.elementFromPoint(x,y))||
      (i===0?s.top!==0:!matches(s,last)||s.top!==last.top))return false;
   active={s,x,y,count:0};
   return true
 };
 addEventListener("wheel",e=>{
   if(!e.isTrusted||!active)return;
   const a=active;
   if(!a.s.root.contains(e.target)||a.x!==e.clientX||a.y!==e.clientY||
      e.deltaMode!==0||e.deltaX!==0||e.deltaY!==deltas[sequence])
     a.invalid=true;
   a.count++
 },true);
 globalThis.storyPosition=finish=>{
   const s=snapshot(),a=active;
   if(!a||a.invalid||a.count!==1||!matches(s,a.s))return false;
   const root=s.root,i=sequence;
   if(i===end){
     if(s.top!==0||a.s.top<=0||!visible(s.more,root,s.more.getBoundingClientRect()))return false
   }else{
     const atEnd=Math.abs(root.scrollHeight-root.clientHeight-s.top)<=1;
     if(s.top<=0||s.top<a.s.top||s.top===a.s.top&&!atEnd||i===end-1&&!atEnd)
       return false;
     const target={firstPrimary:0,secondPrimary:1,secondaryEnd:2}[moves[i]];
     const p=s.parts[target].querySelector("p+p");
     if(!p||!p.textContent.trim())return false;
     const r=document.createRange();
     r.selectNodeContents(p);
     const boxes=[...r.getClientRects()].filter(b=>b.width>0&&b.height>0);
     const tail=boxes.at(-1);
     if(!tail)return false;
     // A single line can contain several bidi or fallback-font runs.
     const line=boxes.filter(b=>b.top<tail.bottom&&b.bottom>tail.top);
     if(!line.every(b=>visible(p,root,b)))return false
   }
   if(!finish){a.at=s.top;return true}
   if(s.top!==a.at)return false;
   ++sequence;
   active=null;
   last=s;
   return true
 }
})();
"""


def story_steps(plan):
    """One fixed result inspection, optionally splitting its first downward wheel."""
    steps = plan["steps"]
    require(len(steps) in (60, 61) and all(type(s) is dict for s in steps))
    for i in range(0, 48, 2):
        require(set(steps[i]) == {"action", "selector"}
                and steps[i]["action"] == "click" and type(steps[i]["selector"]) is str
                and re.fullmatch("#pick[A-D]", steps[i]["selector"])
                and steps[i+1] == dict(action="click", selector="#next"))
    require(steps[48] == dict(action="assert", selector="#result", transition=True)
            and steps[48]["transition"] is True)
    for index, name in ((49, "#prompt"), (50, "#voteMark"), (51, "#count"), (-1, "#count")):
        digest = steps[index].get("textSha256")
        require(type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest)
                and steps[index] == dict(action="assert", selector=name, textSha256=digest))
        if name == "#count":
            require(digest == text_hash("24 / 24"))
    for i, visible in ((52, True), (-3, False)):
        require(steps[i] == dict(action="click", selector="#more")
                and steps[i+1] == dict(action="assert", selector="#story1", visible=visible)
                and steps[i+1]["visible"] is visible)
    for i, dy in enumerate(story_deltas(steps), STORY_START):
        require(steps[i] == dict(action="wheel", x=round(plan["width"]*.7),
                                 y=plan["height"]//2, deltaY=dy)
                and all(type(steps[i][k]) is int for k in ("x", "y", "deltaY")))


def story_ranks(data, steps):
    """Check the chosen distribution without changing the original scorer or deck."""
    from collections import Counter

    require(len(data["questions"]) == 24)
    counts = Counter()
    for i, question in enumerate(data["questions"]):
        code = steps[2*i]["selector"][-1]
        match = [o for o in question["options"] if o["id"] == code]
        require(len(match) == 1)
        counts[match[0]["type"]] += 1
    ordered = counts.most_common()
    require(len(ordered) >= 3 and ordered[0][1] == ordered[1][1] > ordered[2][1]
            and (len(ordered) == 3 or ordered[2][1] > ordered[3][1]))
    require(all(data["results"][key].get("clarification") for key, _ in ordered[:3]))
    require(steps[50]["textSha256"] == text_hash(f"并列最高 · 各 {ordered[0][1]} 票"))
    a, b = (data["results"][key]["title"] for key, _ in ordered[:2])
    require(a != b and steps[49]["textSha256"] in {text_hash(a+" · "+b), text_hash(b+" · "+a)})
    return ordered[2][1]


def story_monitor(source, steps):
    """Pin the third section to the independently counted unique runner-up.

    Read only the engine's inert JSON literal. Neither text nor expressions
    from the deck enter the isolated world.
    """
    prefix = b'Object.defineProperty(globalThis,"MAOEData",{value:JSON.parse('
    suffix = b')});'
    require(source.startswith(prefix) and source.endswith(suffix))
    payload = json.loads(source[len(prefix):-len(suffix)])
    require(type(payload) is str)
    votes = story_ranks(json.loads(payload), steps)
    require(type(votes) is int and 1 <= votes <= 7)
    return (STORY_MONITOR.replace("__SECONDARY_VOTES__", str(votes))
            .replace("__STORY_DELTAS__", json.dumps(story_deltas(steps)))
            .replace("__STORY_MOVES__", json.dumps(story_moves(steps))))


def rescore_steps(steps, data=None):
    """Permit only one complete end-to-end input trace beyond the normal limit."""
    require(type(steps) is list and len(steps) == 72 and all(type(s) is dict for s in steps))
    trace = iter(steps)

    def click(selector):
        require(next(trace) == dict(action="click", selector=selector))

    def choice():
        step = next(trace)
        selector = step.get("selector")
        require(type(selector) is str and re.fullmatch("#pick[A-D]", selector)
                and step == dict(action="click", selector=selector))
        return selector

    def transition(selector):
        step = next(trace)
        require(step == dict(action="assert", selector=selector, transition=True)
                and step["transition"] is True)

    def text(selector, value=None):
        step = next(trace)
        expected = step.get("textSha256")
        require(type(expected) is str and re.fullmatch("[0-9a-f]{64}", expected)
                and step == dict(action="assert", selector=selector, textSha256=expected))
        if value is not None:
            require(expected == text_hash(value))
        return expected

    for _ in range(24):
        last = choice()
        click("#next")
    transition("#result")
    before = text("#prompt")
    text("#count", "24 / 24")
    click("#reviewBtn")
    transition("#review")
    for _ in range(11):
        click("#forward")
    text("#counter", "第 12 页")
    click("#edit1")
    prompt = text("#prompt")
    require(choice() != last)
    text("#count", "24 / 24")
    click("#next")
    transition("#result")
    after = text("#prompt")
    require(before != after and next(trace, None) is None)
    if data is not None:
        require(len(data["questions"]) == 24
                and prompt == text_hash(data["questions"][-1]["prompt"]))
        titles = [text_hash(item["title"]) for item in data["results"].values()]
        require(titles.count(before) == titles.count(after) == 1)


def validate(req):
    require(type(req) is dict and set(req) - {"confirm"} == {"survey", "data", "modules", "plans"})
    options = req["survey"]
    require(type(options) is dict and set(options) == {
        "init", "reduce", "score", "pair", "coreSha256", "title"
    })
    names = [options[k] for k in ("init", "reduce", "score", "pair")]
    require(all(map(identifier, names)) and len(set(names)) == 4)
    digest, title = options["coreSha256"], options["title"]
    require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest))
    require(type(title) is str and re.fullmatch(r"[\u3400-\u9fffA-Za-z ·]{2,18}", title)
            and title == title.strip() and not archive.SECRETS.search(title.encode()))
    m, data = req["modules"], req["data"]
    require(type(m) is dict and set(m) == {"source", "entry", "aliases"}
            and type(m["entry"]) is str
            and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,62}\.ts", m["entry"])
            and m["aliases"] == {})
    require(type(data) is dict and data.get("fields") == ["questions", "results"]
            and data.get("images") == {})
    plans = req["plans"]
    require(type(plans) is list and len(plans) == 2)
    stories = any(s["action"] == "wheel" for p in plans for s in p["steps"])
    if stories:
        for plan in plans:
            require(set(plan) == {"width", "height", "steps", "subdirectory"}
                    and plan["subdirectory"] is True)
            story_steps(plan)
        a, b = (plan["steps"] for plan in plans)
        require(len(a) == len(b) and a[:STORY_START] == b[:STORY_START])
        return
    for plan in plans:
        require(set(plan) - {"readability", "geometry"} ==
                {"width", "height", "steps", "subdirectory"}
                and plan["subdirectory"] is True and 1 <= len(plan["steps"]) <= 72)
        if any("question" in s for s in plan["steps"]):
            require(plans[0]["steps"] == plans[1]["steps"])
            shortcut_steps(plan["steps"])
            continue
        if len(plan["steps"]) > 60:
            require(plans[0]["steps"] == plans[1]["steps"])
            rescore_steps(plan["steps"])
        for step in plan["steps"]:
            require(step["action"] in {"wait", "assert", "click", "key"})
            if step["action"] == "click":
                require("selector" in step)
            if step["action"] == "key":
                require(step.get("key") in {"Enter", "Space", "Tab"} and "focus" in step)


def check_data(raw, steps=()):
    data = json.loads(raw)
    require(type(data) is dict and set(data) == {"questions", "results"})
    questions, results = data["questions"], data["results"]
    require(type(questions) is list and 2 <= len(questions) <= 48 and len(questions) % 2 == 0)
    require(type(results) is dict and 2 <= len(results) <= 32)
    require(all(re.fullmatch("[A-Za-z0-9_-]{1,32}", key) and
                key not in {"__proto__", "prototype", "constructor"} for key in results))

    def label(value, cap):
        return type(value) is str and 0 < len(value.strip()) <= len(value) <= cap

    ids, codes = set(), set()
    for question in questions:
        require(type(question) is dict and set(question) == {"id", "prompt", "options"})
        require(label(question["id"], 48) and label(question["prompt"], 100))
        ids.add(question["id"])
        opts = question["options"]
        require(type(opts) is list and len(opts) == 4)
        for i, opt in enumerate(opts):
            require(type(opt) is dict and set(opt) == {"id", "label", "type"}
                    and opt["id"] == "ABCD"[i] and label(opt["label"], 80)
                    and type(opt["type"]) is str)
            codes.add(opt["type"])
    require(len(ids) == len(questions) and codes == set(results))
    for result in results.values():
        require(type(result) is dict and set(result) - {"clarification"} == {
            "title", "subtitle", "description"
        })
        require(all(label(v, 500) for v in result.values()))
    if any(s.get("action") == "wheel" for s in steps):
        story_ranks(data, steps)
    elif len(steps) > 60:
        rescore_steps(steps, data)
    if any("question" in s for s in steps):
        shortcut_steps(steps, data)


def assets(spec):
    names = {key: value for key, value in spec.items() if key != "coreSha256"}
    encoded = json.dumps(names, ensure_ascii=True, sort_keys=True)
    return _PAGE.encode(), _CODE.replace("__OPTIONS__", encoded).encode()


# Loaded only in the isolated browser world. Do not accept click simulation,
# a different active control or an unobserved answer on the way to the result.
SHORTCUT_MONITOR = r"""
;(()=>{
 let step;
 const visible=id=>desktopTarget("#"+id)==="VISIBLE";
 const label=id=>document.getElementById(id)?.innerText;
 const neutral=()=>document.visibilityState==="visible"&&document.hasFocus()&&
   document.activeElement===document.body&&!statusForDesktop().privateInput;
 const counter=i=>label("counter")==="第 "+i+" 题";
 const count=i=>label("count")===String(i).padStart(2,"0")+" / 24";
 function controls(chosen){
   for(const code of "ABCD"){
     const id="pick"+code, el=document.getElementById(id);
     if(!(el instanceof HTMLButtonElement)||el.matches(":disabled,[form]")||el.form||
        !visible(id)||el.getAttribute("aria-pressed")!==String(code===chosen))return false;
   }
   const next=document.getElementById("next");
   return visible("next")&&next instanceof HTMLButtonElement&&!next.form&&
     next.disabled===(chosen===null)
 }
 let last=null;
 globalThis.armDeck=(key,i)=>{
   const advance=key==="Enter", answer=advance?last:key.toUpperCase();
   if(step||!neutral()||!visible("counter")||!visible("count")||!visible("prompt")||
      !counter(i)||!count(advance?i:i-1)||advance!==(last!==null)||!controls(last))return false;
   step={code:advance?"Enter":"Key"+answer,i,answer,advance,down:false,up:false,bad:false};
   return true
 };
 for(const type of ["blur","pagehide","visibilitychange"]){
   addEventListener(type,()=>{if(step)step.bad=true},true)
 }
 for(const type of ["keydown","keyup","click","focusin"]){
   addEventListener(type,e=>{
     if(!step)return;
     if(!e.isTrusted||e.target!==document.body||e.code!==step.code||e.repeat||e.isComposing||
        e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||step.up||
        type!==(step.down?"keyup":"keydown")){
       step.bad=true;e.preventDefault();e.stopImmediatePropagation();return
     }
     if(step.down)step.up=true;else step.down=true
   },true)
 }
 globalThis.checkDeck=finish=>{
   const s=step;
   if(!s||s.bad||!s.down||!s.up||!neutral()||!visible("count")||
      !visible("prompt")||!visible("counter")||!count(s.i))return false;
   if(s.advance&&s.i===24){
     if(!visible("result")||!visible("voteMark")||visible("play"))return false
   }else if(!counter(s.i+Number(s.advance))||!controls(s.advance?null:s.answer))return false;
   if(finish){last=s.advance?null:s.answer;step=null}
   return true
 };
})();
"""


_PAGE = """<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>选择手记</title><style>
:root{--ink:#122d57;--blue:#244dc7;--paper:#fff9ed;--sun:#ffda59;--coral:#f77253;--mint:#80dfc4}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--paper);
font:17px/1.55 "PingFang SC","Microsoft YaHei",system-ui,sans-serif}
button{font:inherit;cursor:pointer;border:0;color:inherit;background:none;padding:0}
button:disabled{cursor:default;opacity:.4}button:focus-visible{outline:4px solid var(--coral);
outline-offset:5px} [hidden]{display:none!important}
main{display:grid;grid-template-columns:42% 58%;min-height:100svh}
aside{position:relative;color:var(--paper);background:var(--blue);isolation:isolate;
display:flex;flex-direction:column;justify-content:space-between;align-items:center;
overflow:hidden;padding:clamp(24px,5vh,56px) 0}
aside:before{content:"";position:absolute;inset:0;z-index:-1;opacity:.16;
background:radial-gradient(var(--paper) .8px,transparent 1px) 0 0/9px 9px}
aside:after{content:"";position:absolute;right:-9px;top:0;height:100%;width:18px;
background:radial-gradient(var(--paper) 7px,transparent 7.5px) 0 0/18px 22px}
header,aside footer{width:82%;display:flex;align-items:center;
justify-content:space-between;gap:16px}
header{font-weight:700;letter-spacing:.08em}
header i{font-size:28px;color:var(--sun);font-style:normal}
aside footer,small,#counter{font:600 14px/1.3 ui-monospace,monospace;letter-spacing:.09em}
#legend{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
#legend span{display:inline-flex;gap:6px;align-items:center}
#legend i{width:12px;height:12px;border-radius:50%}
#count{white-space:nowrap}
#plate{width:min(37vw,65vh,690px);aspect-ratio:1;display:block;
filter:drop-shadow(0 12px 0 #142f904d)}
article{align-self:center;width:78%;max-width:820px;margin:0 auto;padding:44px 0}
#counter{display:block;color:var(--blue);margin-bottom:24px}
h1,h2,h3,p{margin:0}h1{font:800 clamp(30px,2.6vw,52px)/1.4 "Songti SC",STSong,serif;
letter-spacing:.025em;text-wrap:balance;overflow-wrap:anywhere}
article:has(#play:not([hidden])) h1{min-height:2.8em}
article:has(#play:not([hidden])) #again[hidden]{display:block!important;visibility:hidden}
#choices{display:grid;gap:12px;margin:clamp(24px,5vh,54px) 0 24px}
.choice{display:flex;gap:18px;align-items:center;text-align:left;width:100%;
border:2px solid #122d5738;
border-radius:16px;padding:12px 20px;font-size:clamp(17px,1.25vw,23px);min-height:66px;
transition:background .14s,border-color .14s;overflow-wrap:anywhere}
.choice:hover{border-color:var(--blue)}.choice[aria-pressed=true]{background:var(--sun);
border-color:var(--ink);box-shadow:0 3px var(--ink)}
.choice b{font:italic bold 22px Georgia,serif;border:1.5px solid currentColor;
border-radius:50%;min-width:35px;line-height:33px;text-align:center}
.choice[aria-pressed=true] b{background:var(--ink);color:var(--sun)}
nav{display:flex;gap:24px;align-items:center;justify-content:space-between;margin-top:28px}
nav button{font-weight:650;min-height:48px}nav button:last-child{border-radius:32px;
background:var(--ink);color:var(--paper);padding:0 34px}nav button:last-child:hover:not(:disabled){
background:var(--blue)}
#result section{margin:22px 0;padding-left:22px;border-left:5px solid var(--coral)}
summary{cursor:pointer;color:var(--blue);font-weight:650}
summary:focus-visible{outline:3px solid var(--coral);outline-offset:5px}
#stories small{display:inline-block;color:var(--ink);background:var(--sun);padding:4px 9px;
border-radius:8px;margin-bottom:6px}
h2{font-size:24px}h3{color:var(--blue);font-size:18px;margin:6px 0}
p{line-height:1.8}#review .choice{margin:14px 0;display:block}
#review span{display:block;color:var(--blue);margin-top:4px}
#again{margin-top:30px;color:var(--blue);font-size:16px;text-decoration:underline;
text-underline-offset:6px}
#confirmBox{margin-top:24px;border-top:2px solid var(--ink);padding-top:16px}
#guide{font-size:14px;color:#465c7f}
#guide .native,body:has(button:focus) #guide .fast{display:none}
body:has(button:focus) #guide .native{display:inline}
#tools{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
kbd{font:600 13px ui-monospace,monospace;color:var(--ink);border:1px solid #122d5752;
border-bottom-width:2px;padding:2px 6px;border-radius:5px}
#stories{overflow-wrap:anywhere}#stories p{max-width:40em}
#stories:focus-visible{outline:2px dashed var(--blue);outline-offset:4px}
#stories details{padding-block:8px}
#stories .score{display:flex;align-items:center;gap:12px}
#stories .score:after{content:"";width:60px;height:1px;background:#122d5733}
#stories section[data-rank="secondary"]{border-color:#e6aa27}
#stories section[data-rank="even"]{border-color:#2aa88b}
@media(min-width:821px){
  article:has(#result:not([hidden])){padding-block:26px}
  #stories{max-height:52svh;overflow-y:auto;overscroll-behavior:contain;
    margin-top:12px;padding:0 12px 2px 0;scrollbar-color:#91a8d0 transparent}
  #stories:has(details[open]){
    padding-block:16px;
    mask-image:linear-gradient(transparent,#000 14px,#000 calc(100% - 14px),transparent)}
  #stories section{margin:16px 0}
  #stories section p{text-wrap:pretty}
  #stories section p+p{font-size:15px;margin-top:10px;color:#465c7f}
  #result nav{margin-top:20px}
  #result details summary{padding:5px}
}
@media(min-width:821px) and (max-height:790px){
  article{padding-block:22px}#counter{margin-bottom:16px}
  #choices{gap:10px;margin:22px 0 20px}.choice{min-height:60px;padding-block:10px}
  #again{margin-top:24px}nav{margin-top:20px}
}
@media(min-width:821px) and (max-height:740px){
  #stories details[open]{padding-top:4px}
  #stories details[open]>section:first-of-type{margin-top:10px}
}
@media(max-width:820px){main{display:block}aside{padding:15px}aside:after{display:none}
header,aside footer{width:94%}#plate{width:min(40vw,190px)}article{width:88%;padding:26px 0}
h1{font-size:25px}nav{gap:12px}nav button:last-child{padding:0 18px}}
@media(prefers-reduced-motion:reduce){.choice{transition:none}}
</style></head><body><main><aside><header><span id="title"></span><i>✳</i></header>
<canvas id="plate" width="1500" height="1500" aria-hidden="true"></canvas>
<footer><span id="legend"></span><span id="count"></span></footer></aside>
<article><div id="counter"></div><h1 aria-live="polite" id="prompt"></h1>
<section id="play"><div id="choices"></div><nav><button id="prev">← 上一题</button>
<button id="next">下一题 →</button></nav></section>
<section hidden id="result"><div id="stories"></div><nav><button id="reviewBtn">回看选择</button>
<button id="againStart">再玩一次</button></nav></section>
<section hidden id="review"><div id="items"></div><nav><button id="back">上一页</button>
<button id="return">回到结果</button><button id="forward">下一页</button></nav></section>
<div id="tools"><button hidden id="again">重新开始</button>
<p id="guide"><span class="fast"><kbd>A–D</kbd> 选择　<kbd>Enter</kbd> 继续</span>
<span class="native"><kbd>Tab</kbd> 移动　<kbd>Enter</kbd> 确认</span></p></div>
<section hidden id="confirmBox">
<p>清空本轮选择，重新开始吗？</p><nav><button id="cancel">保留选择</button>
<button id="reset">清空并重玩</button></nav></section></article></main></body></html>"""


_CODE = r""";(()=>{
"use strict";
const spec=__OPTIONS__, core=globalThis.MAOECore, data=globalThis.MAOEData;
const $=id=>document.getElementById(id);
const must=value=>{if(!value)throw Error("DECK")};
const {questions,results}=data, n=questions.length;
const root=document.querySelector("article");
const make=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el};
const pad=x=>String(x).padStart(2,"0");
function method(key){
  const name=spec[key];
  must(Object.hasOwn(core,name)&&typeof core[name]==="function");
  const fn=core[name];
  return (...args)=>{
    const value=fn(...args);
    must(value&&typeof value==="object"&&!("then" in value));
    return value
  }
}
const init=method("init"), reduce=method("reduce"), score=method("score"), pair=method("pair");
let state=init(), busy=false, broken=false;
const picks=[], colors={primary:"#ff8469",secondary:"#ffda59",other:"#c5d6ff",even:"#80dfc4"};
function failure(){
  broken=true;
  root.replaceChildren(make("h1","无法读取本轮进度"));
  console.error("DECK")
}
function check(s){
  must(["question","result","review"].includes(s.step)&&Number.isSafeInteger(s.revision));
  must(Array.isArray(s.answers)&&s.answers.length===n&&
    Array.from(s.answers).every(x=>x===null||["A","B","C","D"].includes(x)));
  must(typeof s.confirmingReset==="boolean");
  if(s.step==="question")must(Number.isInteger(s.question)&&s.question>=0&&s.question<n);
  else must(!s.answers.includes(null))
}
function draw(chart){
  const ctx=$("plate").getContext("2d");
  const paper="#fff9ed", ink="#122d57", blue="#244dc7", tau=2*Math.PI;
  function disk(r,c,x=0,y=0){
    ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.fill()
  }
  function ring(r,w,c){
    ctx.lineWidth=w;ctx.strokeStyle=c;ctx.beginPath();ctx.arc(0,0,r,0,tau);ctx.stroke()
  }
  ctx.setTransform(2.5,0,0,2.5,750,750);ctx.clearRect(-300,-300,600,600);
  disk(288,paper);ring(281,1,blue);ring(276,2,blue);ring(268,5,blue);
  const legend=$("legend");legend.replaceChildren();
  if(chart){
    for(const [key,name] of Object.entries({
      primary:"主型",secondary:"次型",other:"其余",even:"各型均分"
    })){
      if(!chart.tiles.some(t=>t.rank===key))continue;
      const title=make("span",name),dot=make("i","");
      dot.style.backgroundColor=colors[key];
      title.prepend(dot);legend.append(title)
    }
  }else legend.textContent="已选择";
  const size=state.answers.length;
  for(let i=0;i<size;i++){
    const a=state.answers[i], hot=state.step==="question"&&state.question===i;
    ctx.save();ctx.rotate(tau*i/size);
    const angle=tau/size*.45;
    ctx.beginPath();
    ctx.arc(0,0,258,-Math.PI/2-angle,-Math.PI/2+angle);
    ctx.arc(0,0,171,-Math.PI/2+angle,-Math.PI/2-angle,true);
    ctx.closePath();
    ctx.fillStyle=chart?colors[chart.tiles[i].rank]:hot?ink:a?"#ffda59":"#dbe4fe";
    ctx.fill();
    const c=hot?paper:blue;
    disk(4,c,0,-242);
    ctx.strokeStyle=c;ctx.lineWidth=1.7;
    ctx.beginPath();ctx.moveTo(0,-190);ctx.lineTo(0,-230);ctx.stroke();
    for(const sign of [-1,1]){
      ctx.save();ctx.translate(0,-202);ctx.rotate(sign*.44);
      ctx.fillStyle=c;ctx.beginPath();ctx.ellipse(0,-11,3.2,12,0,0,tau);ctx.fill();ctx.restore()
    }
    if(hot)disk(8,ink,0,-273);
    if(chart&&chart.tiles[i]!==chart.tiles[(i+size-1)%size]){
      ctx.save();ctx.rotate(-tau/size/2);disk(4.5,ink,0,-273);ctx.restore()
    }
    ctx.restore()
  }
  ring(161,3,blue);ring(155,1.5,blue);
  const finished=state.step!=="question";
  const value=chart?chart.top:finished?n:state.question+1;
  ctx.textAlign="center";ctx.fillStyle=ink;
  ctx.font="italic bold 124px Georgia,serif";ctx.fillText(pad(value),-5,32);
  ctx.font="bold 18px system-ui,sans-serif";
  ctx.fillText(chart?(chart.even?"每型票数":"最高票数"):finished?"已完成":"/  "+pad(n),0,83);
  for(let i=0;i<8;i++){
    ctx.save();ctx.translate(0,-82);ctx.rotate(i*tau/8);
    ctx.fillStyle=blue;ctx.beginPath();ctx.ellipse(0,-10,3.7,10,0,0,tau);ctx.fill();ctx.restore()
  }
  disk(6,"#ffda59",0,-82)
}
function send(type,extra={}){
  if(broken||busy)return;
  busy=true;
  try{
    const before=state;
    const i=before.question, oldPage=before.reviewPage, confirmed=before.confirmingReset;
    const expected=before.answers.slice();
    if(type==="choose")expected[i]=extra.choice;
    if(type==="reset")expected.fill(null);
    const next=reduce(state,{type,revision:before.revision,...extra},n);
    check(next);
    must(expected.every((choice,j)=>next.answers[j]===choice));
    if(type==="choose")must(next.step==="question"&&next.question===i&&next.answers[i]===extra.choice);
    if(type==="next"||type==="prev")must(next.step==="question"&&
      next.question===i+(type==="next"?1:-1));
    if(type==="reveal"||type==="result")must(next.step==="result");
    if(type==="review")must(next.step==="review"&&next.reviewPage===0);
    if(type==="review-prev"||type==="review-next")
      must(next.step==="review"&&next.reviewPage===oldPage+(type==="review-next"?1:-1));
    if(type==="edit")must(next.step==="question"&&next.question===extra.question);
    if(type==="confirm")must(next.confirmingReset);
    if(type==="reset")must(confirmed&&next.step==="question"&&next.question===0&&
      !next.confirmingReset&&next.answers.every(x=>x===null));
    if(type==="cancel")must(!next.confirmingReset);
    state=next;
    render();
    if(type!=="choose")window.scrollTo(0,0)
  }catch{failure()}finally{busy=false}
}
function click(node,fn){
  node.addEventListener("click",e=>{
    if(e.isTrusted&&!node.disabled&&!node.closest("[hidden]")&&!broken)fn()
  })
}
function showResults(){
  const answers=state.answers.slice(), ballot=answers.slice();
  const ballotQuestions=structuredClone(questions);
  const result=score(ballotQuestions,ballot);
  must(ballot.length===n&&answers.every((v,i)=>ballot[i]===v&&state.answers[i]===v));
  must(JSON.stringify(ballotQuestions)===JSON.stringify(questions));
  const {primary,secondary,platter}=result;
  must(Array.isArray(primary)&&Array.isArray(secondary)&&typeof platter==="boolean");
  must(result.totalVotes===n);
  const all=[...primary,...secondary];
  must(platter?all.length===0:primary.length>0);
  must(new Set(all).size===all.length);
  must(all.every(k=>typeof k==="string"&&Object.hasOwn(results,k)));
  // The original scorer owns the ranking. Independently reconcile the sum
  // and each type against the frozen choices before showing even one sector.
  const actual=new Map(Object.keys(results).map(key=>[key,0]));
  for(const [i,choice] of answers.entries()){
    const type=questions[i].options.find(o=>o.id===choice).type;
    actual.set(type,actual.get(type)+1)
  }
  const counts=new Map();
  must(Array.isArray(result.entries));
  for(const entry of result.entries){
    const key=entry.type;
    must(actual.has(key)&&!counts.has(key)&&actual.get(key)===entry.count);
    counts.set(key,entry.count)
  }
  const top=Math.max(...actual.values());
  const even=[...actual.values()].every(x=>x===top);
  must(even===platter&&all.every(k=>counts.get(k)>0));
  for(const [key,v] of actual){
    must(v===0||counts.has(key));
    must(platter||primary.includes(key)===(v===top))
  }
  const tiles=[];
  for(const key of [...all,...[...actual.keys()].filter(k=>!all.includes(k))]){
    const group={rank:platter?"even":primary.includes(key)?"primary":
      secondary.includes(key)?"secondary":"other"};
    for(let i=0;i<actual.get(key);i++)tiles.push(group)
  }
  must(tiles.length===n);
  $("prompt").textContent=platter?"每种选择，恰好一样多":
    primary.map(k=>results[k].title).join(" · ");
  const stories=$("stories");stories.replaceChildren();stories.scrollTop=0;
  const mark=make("small",platter?"每型 "+top+" 票":
    primary.length>1?"并列最高 · 各 "+top+" 票":top+" / "+n+" 票");
  mark.id="voteMark";mark.className="score";
  if(primary.length!==1)stories.append(mark);
  const types=platter?Object.keys(results):all;
  const parts=[];
  for(const key of types){
    const r=results[key], part=document.createElement("section");
    const entry=result.entries.find(item=>item.type===key);
    must(entry&&Number.isInteger(entry.count)&&entry.count>=0&&entry.count<=n);
    part.dataset.rank=platter?"even":primary.includes(key)?"primary":"secondary";
    part.append(primary.length===1&&key===primary[0]?mark:make("small",entry.count+" / "+n+" 票"));
    if(platter||primary.length!==1||key!==primary[0])part.append(make("h2",r.title));
    part.append(make("h3",r.subtitle),make("p",r.description));
    if(r.clarification)part.append(make("p",r.clarification));
    if(!platter&&primary.length===1&&key===primary[0])stories.append(part);
    else parts.push(part)
  }
  if(parts.length){
    const list=document.createElement("details");
    const caption=make("summary",primary.length===1?"查看其他倾向":"逐项查看");
    caption.id="more";parts.forEach((el,i)=>el.id="story"+(i+1));
    list.append(caption,...parts);stories.append(list)
  }
  return {tiles,top,even}
}
function showReview(){
  const p=state.reviewPage, ids=pair(p);
  must(Number.isInteger(p)&&p>=0&&p<n/2&&Array.isArray(ids)&&ids.length===2&&ids[0]!==ids[1]);
  $("items").replaceChildren();
  for(const [slot,i] of ids.entries()){
    must(Number.isInteger(i)&&i>=0&&i<n);
    const q=questions[i], item=make("button",pad(i+1)+"  "+q.prompt);
    item.id="edit"+slot;item.className="choice";
    const choice=q.options.find(x=>x.id===state.answers[i]);
    item.append(make("span",choice.label+"  ·  修改"));
    click(item,()=>send("edit",{question:i}));$("items").append(item)
  }
  $("prompt").textContent="回看选择";
  $("back").disabled=p===0;$("forward").disabled=p===n/2-1
}
function render(){
  check(state);
  const s=state.step, i=state.question, q=questions[i], confirm=state.confirmingReset;
  let chart=null;
  $("guide").hidden=s!=="question"||confirm;
  $("count").textContent=pad(state.answers.filter(x=>x!==null).length)+" / "+pad(n);
  $("counter").textContent=s==="question"?"第 "+(i+1)+" 题":
    s==="result"?"本轮结果":"第 "+(state.reviewPage+1)+" 页";
  $("play").hidden=s!=="question"||confirm;
  $("result").hidden=s!=="result"||confirm;
  $("review").hidden=s!=="review"||confirm;
  $("again").hidden=s!=="question"||confirm||state.answers.every(x=>x===null);
  $("confirmBox").hidden=!confirm;
  if(confirm)$("prompt").textContent="重新开始";
  else if(s==="question"){
    $("prompt").textContent=q.prompt;
    for(const [k,button] of picks.entries()){
      button.lastChild.textContent=q.options[k].label;
      button.setAttribute("aria-pressed",String(state.answers[i]===q.options[k].id))
    }
    $("prev").disabled=i===0;$("next").disabled=state.answers[i]===null;
    $("next").textContent=i===n-1?"查看结果 →":"下一题 →"
  }else if(s==="review")showReview();
  else chart=showResults();
  draw(chart)
}
try{
  $("title").textContent=document.title=spec.title;
  for(const id of "ABCD"){
    const el=make("button","");el.id="pick"+id;el.className="choice";
    el.append(make("b",id),make("span",""));
    click(el,()=>send("choose",{question:state.question,choice:id}));
    $("choices").append(el);picks.push(el)
  }
  for(const [id,type] of Object.entries({prev:"prev",reviewBtn:"review",back:"review-prev",
      forward:"review-next",return:"result",again:"confirm",againStart:"confirm",
      cancel:"cancel",reset:"reset"}))click($(id),()=>send(type));
  click($("next"),()=>send(state.question===n-1?"reveal":"next"));
  document.addEventListener("keydown",e=>{
    if(!e.isTrusted||e.repeat||e.isComposing||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||
       e.defaultPrevented||state.step!=="question"||state.confirmingReset||broken||busy||
       !document.hasFocus()||document.visibilityState!=="visible")return;
    const el=e.target;
    if(el!==document.body||document.activeElement!==el||el.isContentEditable)return;
    if(/^Key[A-D]$/.test(e.code)){
      e.preventDefault();
      send("choose",{question:state.question,choice:e.code.slice(3)})
    }else if(e.code==="Enter"&&!$("next").disabled){
      e.preventDefault();
      send(state.question===n-1?"reveal":"next")
    }
  });
  must(state.step==="question"&&state.question===0&&state.answers.every(v=>v===null));
  render()
}catch{failure()}
})();"""
