"""Desktop reading rail and lifetime adapters for independent folio mounts."""

from string import Template

import helmet as h
import helmet_folio as folio
import helmet_folio_bridge as first
import helmet_hold_bridge as second

STYLE = """
#story{position:relative}
#title:focus{outline:none}
#bookRail,#leafAction{
  position:absolute;left:0;width:100%;display:grid;justify-items:center;
  font-size:clamp(15px,1.75vh,19px);letter-spacing:.09em;line-height:1.7;
}
#bookRail{bottom:calc(100% + clamp(14px,3vh,40px));color:#e1c585;gap:.6em}
#chapterMark{letter-spacing:.28em;text-indent:.28em;color:#ffdd98}
#chapterMark::before,#chapterMark::after{
  content:"";display:inline-block;vertical-align:middle;width:2.9em;height:1px;
  margin:0 .7em;background:linear-gradient(90deg,transparent,#d5b36a);
}
#chapterMark::after{transform:rotate(180deg)}
#bookRail>div{display:flex;align-items:center;gap:1.05em}
#spine{display:flex;gap:.65em}
#spine i{width:.48em;height:.48em;transform:rotate(45deg);border:1px solid #bf9e5e}
#spine i.done{background:#ffdf95;box-shadow:0 0 .5em #ffd56091}
#leafAction{top:calc(100% + clamp(22px,4vh,50px));gap:.8em}
#bookNote{margin:0;max-width:19em;text-wrap:balance;color:#ffe6ad}
#turnPage,#retryBook{
  font:inherit;letter-spacing:.16em;color:#ffe4a8;background:#173c2f;
  border:1px solid #d0af6d;box-shadow:inset 0 0 0 3px #18372c,inset 0 0 0 4px #bd975771;
  padding:.6em 1.5em;cursor:pointer;min-height:44px;
}
#turnPage:hover,#retryBook:hover{background:#2c523e;color:#fff6d4}
#turnPage:focus-visible,#retryBook:focus-visible{outline:2px solid #ffe2a1;outline-offset:5px}
#turnPage::after{content:"⟶";display:inline-block;margin-left:.8em;letter-spacing:0}
#turnPage[data-back]::after{display:none}
#turnPage[data-back]::before{content:"⟵";margin-right:.8em;letter-spacing:0}
#bookNote:empty{display:none}
"""

RAIL = """
<header id="bookRail"><strong id="chapterMark"></strong>
<div><span id="spine" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
<output id="bookCount"></output></div></header>
<nav id="leafAction" aria-label="篇章">
<button type="button" id="turnPage" hidden></button>
<p role="status" id="bookNote"></p>
<button type="button" id="retryBook" hidden>重试</button>
</nav>
"""


# Keep the two-page layout and focus order byte-for-byte for already sealed books.
_LINKS = """<div id="leafButtons">
<button type="button" id="prevPage" data-back hidden>上一章</button>
<button type="button" id="turnPage" hidden>下一章</button>
</div>"""

_THREE_STYLE = STYLE.replace("#turnPage", ":is(#turnPage,#prevPage)") + """
#leafButtons{display:flex;gap:1em;justify-content:center;flex-wrap:wrap}
#leafButtons button{white-space:nowrap;padding-inline:1.05em}
body[data-chapter="1"] #copy{text-align:center;text-indent:0;text-wrap:balance}
"""


_AWARD = '<strong id="bookAward" role="status" hidden>全篇完成</strong>'
_AWARD_STYLE = """
#bookAward{
  position:absolute;bottom:calc(100% + 1.2em);padding:.22em 1em;
  font-size:.96em;letter-spacing:.16em;text-indent:.16em;
  border-block:1px solid #dcbd7977;color:#ffdc92;text-shadow:0 0 .8em #ffdb844c
}
#bookAward::before,#bookAward::after{
  content:"";display:inline-block;width:.46em;height:.46em;margin:0 .75em;
  transform:rotate(45deg);vertical-align:.12em;background:#e7b35f
}
"""


def page(title, *, third=False, fourth=False):
    h.check(not fourth or third, "BOOK_PAGE")
    shell = folio.page().decode()
    h.check(shell.count("<title></title>") == shell.count("</style>") ==
            shell.count('<h1 id="title"') == 1, "BOOK_PAGE")
    rail = RAIL
    if third:
        rail = rail.replace('<button type="button" id="turnPage" hidden></button>', _LINKS)
    style = _THREE_STYLE if third else STYLE
    if fourth:
        rail = rail.replace("</header>", _AWARD+"</header>")
        style += _AWARD_STYLE
    sheet = first.style().decode()+style+'</style><style id="heatStyle" media="not all">'+second.STYLE
    return (shell.replace("<title></title>", "<title>"+title+"</title>")
            .replace("</style>", sheet+"</style>")
            .replace("</head>", '<script defer src="./maoe-progress.js"></script>'
                                '<script defer src="./maoe-book.js"></script></head>')
            .replace('<h1 id="title"', rail+'<h1 tabindex="-1" id="title"')).encode()


def _wrap(code, template, close, marker):
    """Change only the engine-owned suffix. Keep even the unused source untouched."""
    suffix = template + b"\n})();"
    h.check(code.endswith(suffix) and b"__folioOwner92" not in code, "BOOK_TEMPLATE")
    start = b"    const lease=owner.begin()"
    opening = b"  function round(){"
    h.check(template.count(start) == template.count(opening) == template.count(marker) == 1,
            "BOOK_TEMPLATE")
    # The two templates declare different sibling locals beside the lease.
    boundary = template.index(b";", template.index(start))+1
    original = template
    template = template[:boundary]+b"\n    __folioOwner92.begin(lease);"+template[boundary:]
    template = template.replace(opening, b"  __folioOwner92.own("+close+b");\n"+opening)
    template = template.replace(marker, marker+b"\n      __folioOwner92.done(lease);")
    ready = b"document.body.append(ready);"
    h.check(template.count(ready) == 1, "BOOK_READY")
    template = template.replace(ready, ready+b"__folioOwner92.ready(lease);")
    restored = (template.replace(b"__folioOwner92.ready(lease);", b"")
                .replace(b"\n    __folioOwner92.begin(lease);", b"")
                .replace(b"  __folioOwner92.own("+close+b");\n", b"")
                .replace(b"\n      __folioOwner92.done(lease);", b""))
    h.check(restored == original, "BOOK_TEMPLATE")
    return b"function(__folioOwner92){\n"+code[:-len(suffix)]+template+b"\n})();\n}"


def script(reader, heating, spec, *, third=None, fourth=None):
    mounts = [_wrap(reader, first.script(), b"stop", b"          finished.hidden=false;"),
              _wrap(heating, second.SCRIPT.encode(), b"end", b"      input.stop();")]
    if third is not None:
        h.check(type(third) is bytes and third.startswith(b"function(__folioOwner92){")
                and third.rstrip().endswith(b"}"), "BOOK_TEMPLATE")
        mounts.append(third)
    nav = THREE_SCRIPT if third is not None else SCRIPT
    if fourth is not None:
        h.check(third is not None and type(fourth) is bytes and
                fourth.startswith(b"function(__folioOwner92){") and
                fourth.rstrip().endswith(b"}"), "BOOK_TEMPLATE")
        mounts.append(fourth)
        # Keep the sealed two- and three-chapter readers unchanged. The fourth
        # completion flag and the reward must agree, even when reopening a book.
        for old, new in (
            ("n<=3&&value[reward]===false", "n<=4&&value[reward]===(n===4)"),
            ('"第三章"][index]', '"第三章","第四章"][index]'),
            ('total.textContent=', 'get("bookAward").hidden=n!==4;\n  total.textContent='),
        ):
            h.check(nav.count(old) == 1, "BOOK_TEMPLATE")
            nav = nav.replace(old, new)
    return (b';(()=>{"use strict";const setup='+spec+b",chapters=["+b",\n".join(mounts)+
            b"];\n"+nav.encode()+b"\n})();\n")


_SCRIPT = Template(r"""
const get=id=>document.getElementById(id);
const [bits,cursor,reward,status,result]=setup.fields;
const turn=get("turnPage"),retry=get("retryBook"),note=get("bookNote"),total=get("bookCount");
const title=get("title"),stage=get("stage"),core=globalThis.MAOECore;$controls
let page=null,progress=null,pending=null,closed=false;
function need(ok){if(!ok)throw Error("BOOK_STATE")}
function record(value,names){
  need(value&&Object.getPrototypeOf(value)===Object.prototype&&
    Reflect.ownKeys(value).length===names.length);
  for(const name of names){
    const d=Object.getOwnPropertyDescriptor(value,name);
    need(d&&d.enumerable&&Object.hasOwn(d,"value"));
  }
}
function level(value){
  record(value,[bits,cursor,reward]);
  const n=value[cursor],flags=value[bits];
  need(Number.isInteger(n)&&n>=0&&n<=$limit&&value[reward]===false&&
    Array.isArray(flags)&&flags.length===4&&Object.getPrototypeOf(flags)===Array.prototype&&
    Reflect.ownKeys(flags).length===5);
  for(let i=0;i<4;i++)need(Object.hasOwn(flags,i)&&flags[i]===(i<n));
  return n;
}
function frozen(value){
  level(value);
  Object.freeze(value[bits]);
  return Object.freeze(value);
}
function read(){
  const raw=localStorage.getItem(setup.storage);
  if(raw===null)return frozen({[bits]:[false,false,false,false],[cursor]:0,[reward]:false});
  need(raw.length<=480);
  const stored=frozen(JSON.parse(raw));
  need(JSON.stringify(stored)===raw);
  return stored;
}
function advance(index){
  const before=level(progress);
  need(index<=before&&Reflect.ownKeys(core).length===1&&Object.hasOwn(core,setup.entry));
  const fn=core[setup.entry];
  need(typeof fn==="function"&&fn.length===3);
  const outcome=fn(progress,index,4);
  record(outcome,[status,result]);
  const after=outcome[result],fresh=index===before;
  need(after!==progress&&after[bits]!==progress[bits]&&level(progress)===before&&
    level(after)===before+Number(fresh)&&
    outcome[status]===(fresh?setup.advanced:setup.unchanged));
  return frozen(after);
}
function render(){
  const n=level(progress);
  total.textContent="已完成 "+n+" / 4";
  Array.from(get("spine").children).forEach((el,i)=>el.classList.toggle("done",i<n));
  $visibility
}
function message(text,attempt){
  note.textContent=text;
  pending=attempt||null;
  retry.hidden=!pending;
  $hide
  get("restart").disabled=!!pending;
}
function save(run,lease,next){
  if(run!==page||!lease.active()||closed)return;
  const expected=level(next);
  try{
    const stored=level(read());
    need(stored>=level(progress)&&stored<=expected);
    if(stored!==expected)localStorage.setItem(setup.storage,JSON.stringify(next));
    const actual=read();
    need(level(actual)===expected);
    progress=actual;
  }catch{
    message("本章进度未能确认，请重试保存。",()=>save(run,lease,next));
    return;
  }
  message("");
  render();
}
function remove(){
  const old=page;
  page=null;
  $hide
  if(old&&old.dispose)old.dispose();
  get("keyboardHint")?.remove();$reset
  need(!get("ready")&&!stage.children.length);
}
function fail(){
  closed=true;
  try{remove()}finally{
    message("暂时无法继续，请重新打开。");
    get("restart").disabled=true;
    stage.inert=true;
  }
}
function open(index,focus){
  need(!closed&&!pending&&($allowed));
  remove();
  const run={index,dispose:null,lease:null,ready:false,completed:false};
  page=run;
  get("heatStyle").media=index===1?"all":"not all";
  $heading
  get("count").textContent="";
  $caption
  render();
  function current(lease){return !closed&&page===run&&run.lease===lease&&lease.active()}
  const hooks=Object.freeze({
    own(dispose){
      need(!run.dispose&&typeof dispose==="function");
      run.dispose=dispose;
    },
    begin(lease){
      need(page===run&&run.dispose&&!closed&&!pending&&lease.active());
      run.lease=lease;
      run.completed=run.ready=false;
      $hide
      lease.own(()=>{
        if(page===run){
          run.ready=false;
          $hide
        }
      });
    },
    ready(lease){
      need(current(lease)&&!run.ready&&get("ready")&&!stage.inert);
      run.ready=true;
      render();
    },
    done(lease){
      need(current(lease)&&run.ready&&!run.completed&&!get("finished").hidden);
      run.completed=true;
      try{save(run,lease,advance(index))}catch{fail()}
    }
  });
  chapters[index](hooks);
  need(run.dispose);
  document.title=title.textContent;
  if(focus)title.focus({preventScroll:true});
}
function boot(){
  try{progress=read()}catch{
    message("无法读取本篇进度，请检查浏览器存储。",boot);
    return;
  }
  message("");
  try{open($resume)}catch{fail()}
}
retry.addEventListener("click",event=>{
  if(!event.isTrusted||closed||!pending||retry.hidden)return;
  const job=pending;
  pending=null;
  job();
});
$navigate
window.addEventListener("pagehide",()=>{closed=true;pending=null;remove()},{once:true});
boot();
""")

SCRIPT = _SCRIPT.substitute(
    controls="", limit="2", hide="turn.hidden=true;", reset="",
    visibility="turn.hidden=!page||!page.ready||pending!==null||n<1;",
    allowed="index===0||index===1&&level(progress)>=1",
    heading='get("chapterMark").textContent=index===0?"第一章":"第二章";',
    caption="""turn.textContent=index===0?"下一章":"重读第一章";
  turn.toggleAttribute("data-back",index===1);""",
    resume="progress[cursor]===0?0:1,false",
    navigate="""turn.addEventListener("click",event=>{
  if(!event.isTrusted||closed||!page?.ready||!page.lease.active()||pending||
    turn.hidden||event.detail>1||get("restart").disabled)return;
  try{open(1-page.index,true)}catch{fail()}
});""",
)

# Page indices are zero based. The cursor is the number of completed chapters,
# so a fully read three-page book still opens on the last available chapter.
THREE_SCRIPT = _SCRIPT.substitute(
    controls='\nconst prev=get("prevPage");', limit="3", hide="turn.hidden=prev.hidden=true;",
    visibility="""const locked=!page||!page.ready||pending!==null;
  turn.hidden=locked||page.index+1>=chapters.length||page.index>=n;
  prev.hidden=locked||page.index===0;""",
    allowed="Number.isInteger(index)&&index>=0&&index<chapters.length&&index<=level(progress)",
    reset="""
  get("heatStyle").media="not all";
  delete document.body.dataset.chapter;
  get("finished").hidden=true;
  get("finished").textContent="";
  get("instruction").textContent="";""",
    heading="""document.body.dataset.chapter=String(index+1);
  get("chapterMark").textContent=["第一章","第二章","第三章"][index];""",
    caption="", resume="Math.min(progress[cursor],chapters.length-1),true",
    navigate="""for(const [button,delta] of [[prev,-1],[turn,1]]){
  button.addEventListener("click",event=>{
    if(!event.isTrusted||closed||!page?.ready||!page.lease.active()||pending||
      button.hidden||event.detail>1||get("restart").disabled)return;
    try{open(page.index+delta,true)}catch{fail()}
  });
}""",
)
