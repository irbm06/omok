"""AI 대전형 아케이드 오목 — Streamlit 앱. 실행: streamlit run app.py"""
import json
import os
import random
import time

import streamlit as st
import streamlit.components.v1 as components

import game_logic as g

st.set_page_config(page_title="오목", page_icon="⚫", layout="wide")

S = st.session_state
ANIM_SCALE = float(os.environ.get("OMOK_ANIM_SCALE", "1"))  # 테스트용: 0 이면 대기 없음
MIN_GAP = 6                    # 이벤트 사이 최소 착수 수
CS, PAD, ST = 36, 18, 30       # 애니메이션 보드: 칸 / 여백 / 돌 지름
BW = 14 * CS + 2 * PAD         # 540px
HALF = ST // 2
COLS = "ABCDEFGHIJKLMNO"


def coord(r, c):
    return f"{COLS[c]}{r + 1}"


# ---------------------------------------------------------------- 상태
def init_state():
    S.board = g.new_board()
    S.turn = g.PLAYER
    S.moves = 0
    S.winner = None
    S.last = None
    S.last_event_at = 0
    S.events_n = 0
    S.anim = None
    S.log = [("CLASSIC", "게임 시작 — 흑(●) 선공")]
    S.ai_say = ""
    S.llm_err = ""


if "board" not in S:
    init_state()


def log(tag, msg):
    S.log = (S.log + [(tag, msg)])[-8:]


def place(who, r, c):
    S.board[r][c] = who
    S.moves += 1
    S.last = (r, c)
    log("PLAYER" if who == g.PLAYER else "AI", f"{'흑' if who == g.BLACK else '백'} {coord(r, c)}")


def check_end():
    w = g.find_winner(S.board)
    if len(w) == 2:
        S.winner = "draw"
        log("RESULT", "이벤트 후 양쪽 동시 5목 — 무승부")
    elif w:
        S.winner = "player" if g.PLAYER in w else "ai"
        log("RESULT", "플레이어 승리" if S.winner == "player" else "AI 승리")
    elif g.is_full(S.board):
        S.winner = "draw"
    return S.winner is not None


EVENTS = [("TSUNAMI", 0.30), ("METEOR", 0.25), ("GIANT", 0.25), ("QUAKE", 0.20)]


def trigger_event():
    kind = random.choices([k for k, _ in EVENTS], [w for _, w in EVENTS])[0]
    before = g.copy_board(S.board)
    if kind == "TSUNAMI":
        new, moves, _k = g.tsunami(before)
        lost = sum(m["removed"] for m in moves)
        payload, dur = dict(moves=moves), 5600
        msg = f"해일 발생 — 돌 {len(moves) - lost}개 재배치, {lost}개 유실"
    elif kind == "METEOR":
        new, info = g.meteor(before)
        payload, dur = dict(center=info["center"], destroyed=info["destroyed"]), 4000
        msg = f"운석 충돌 {coord(*info['center'])} — 돌 {len(info['destroyed'])}개 소멸, 분화구 생성"
    elif kind == "GIANT":
        new, moves = g.giant(before)
        payload, dur = dict(moves=moves), 1900 + 1870 * len(moves)
        msg = f"거신병 출현 — 돌 {len(moves)}개의 위치를 바꿈"
    else:
        new, moves, axis = g.quake(before)
        shifted = sum(m["fr"] != m["to"] for m in moves)
        payload, dur = dict(moves=moves, axis=axis), 4300
        msg = f"지진 — {'좌우' if axis == 'H' else '상하'}로 흔들려 돌 {shifted}개 이동"
    S.board = new
    S.last = None
    S.last_event_at = S.moves
    S.events_n += 1
    S.anim = dict(kind=kind, before=before, dur=dur, **payload)
    log(kind, msg)


def end_turn(who):
    """턴 종료: 이벤트 판정(양쪽 동일 규칙) → 이벤트 후 승리 재검사 → 턴 넘김."""
    if S.winner:
        return
    if (S.moves >= 5 and S.moves - S.last_event_at >= MIN_GAP
            and random.random() < S.get("event_prob", 30) / 100):
        trigger_event()
        if check_end():
            return
    S.turn = g.opp(who)


def on_cell(r, c):
    if S.turn != g.PLAYER or S.winner or S.anim or S.board[r][c] != g.EMPTY:
        return
    place(g.PLAYER, r, c)
    if check_end():
        return
    end_turn(g.PLAYER)


def apply_ai(d):
    S.ai_say = d.get("comment", "")
    S.llm_err = d.get("llm_err", "")
    if d["action"] == "none":
        S.winner = "draw"
        return
    r, c = d["cells"][0]
    place(g.AI, r, c)
    if check_end():
        return
    end_turn(g.AI)


# ---------------------------------------------------------------- 애니메이션 HTML (div 돌 + 로봇 팔은 SVG)
def _grid_svg():
    lines = []
    for i in range(g.N):
        p = PAD + i * CS
        lines.append(f'<line x1="{PAD}" y1="{p}" x2="{BW - PAD}" y2="{p}"/>')
        lines.append(f'<line x1="{p}" y1="{PAD}" x2="{p}" y2="{BW - PAD}"/>')
    dots = "".join(f'<circle cx="{PAD + c * CS}" cy="{PAD + r * CS}" r="4"/>'
                   for r, c in [(3, 3), (3, 11), (11, 3), (11, 11), (7, 7)])
    return (f'<svg class="grid" width="{BW}" height="{BW}"><g stroke="#5a3d1a" stroke-width="1">{"".join(lines)}</g>'
            f'<g fill="#5a3d1a">{dots}</g></svg>')


def _stone(r, c, v, extra=""):
    cls = {g.BLACK: "b", g.WHITE: "w", g.CRATER: "cr"}[v]
    return (f'<div class="st {cls}" {extra} style="left:{PAD + c * CS - HALF}px;top:{PAD + r * CS - HALF}px"></div>')


_CSS = """
html,body{margin:0;background:transparent;font-family:sans-serif;overflow:hidden}
#wrap{width:%BW%px;transform-origin:top left}
#status{font:600 13px monospace;letter-spacing:.12em;color:#555;height:24px}
#board{position:relative;width:%BW%px;height:%BW%px;background:#e3b869;border-radius:6px;overflow:hidden;box-shadow:0 2px 10px rgba(0,0,0,.35)}
#board .grid{position:absolute;left:0;top:0}
.st{position:absolute;width:%ST%px;height:%ST%px;border-radius:50%;transition:transform 1.3s cubic-bezier(.2,.8,.25,1),opacity .8s}
.b{background:radial-gradient(circle at 35% 30%,#777,#0d0d0d 65%);box-shadow:1px 2px 3px rgba(0,0,0,.35)}
.w{background:radial-gradient(circle at 35% 30%,#fff,#cfcfcf 70%);border:1px solid #999;box-sizing:border-box;box-shadow:1px 2px 3px rgba(0,0,0,.35)}
.cr{background:radial-gradient(circle,#1a1008 0 20%,#d4561c 23% 36%,#7a4a2a 39% 58%,rgba(70,45,25,.4) 61% 70%,transparent 73%);transform:scale(1.3);box-shadow:none}
@keyframes sm{0%,100%{transform:translate(0,0)}25%{transform:translate(-1px,1px)}75%{transform:translate(1px,-1px)}}
@keyframes bg{0%,100%{transform:translate(0,0) rotate(0)}25%{transform:translate(-7px,4px) rotate(-.6deg)}50%{transform:translate(6px,-5px) rotate(.5deg)}75%{transform:translate(-4px,-6px) rotate(-.4deg)}}
@keyframes sx{0%,100%{transform:translateX(-9px)}50%{transform:translateX(9px)}}
@keyframes sy{0%,100%{transform:translateY(-9px)}50%{transform:translateY(9px)}}
@keyframes blink{50%{opacity:.55}}
.shake-s{animation:sm .12s infinite}
.shake-b{animation:bg .08s infinite}
.shake-x{animation:sx .07s infinite}
.shake-y{animation:sy .07s infinite}
#warn{position:absolute;left:0;right:0;top:%WTOP%px;height:80px;background:rgba(200,0,20,.9);color:#fff;font:800 26px monospace;display:none;align-items:center;justify-content:center;letter-spacing:.06em;animation:blink .5s infinite;z-index:5}
#flash{position:absolute;inset:0;background:#fff;opacity:0;z-index:6;pointer-events:none;transition:opacity .15s}
"""

_TSUNAMI_CSS = """
.ring{position:absolute;left:50%;top:50%;border:4px solid rgba(255,255,255,.85);border-radius:50%;transform:translate(-50%,-50%);opacity:0;z-index:3}
.ring.go{animation:ripple 1.4s ease-out forwards}
@keyframes ripple{from{width:10px;height:10px;opacity:.9}to{width:1100px;height:1100px;opacity:0}}
"""

_METEOR_CSS = """
#met{position:absolute;width:90px;height:90px;z-index:4;transition:transform 1s cubic-bezier(.4,.05,.8,.6);opacity:0}
#met svg{transform:scale(1.35);transform-origin:45px 45px}
.rock{transform-origin:45px 45px;animation:spin .45s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
#zone{position:absolute;border:2px dashed #e53935;background:rgba(229,57,53,.15);opacity:0;z-index:2;animation:blink .6s infinite}
.cr.new{opacity:0;transition:opacity .6s}
.shock{position:absolute;transform:translate(-50%,-50%);border-radius:50%;border:5px solid #ffb347;box-shadow:0 0 18px #ff6a00,inset 0 0 12px #ff6a00;z-index:3;animation:shockw .8s ease-out forwards}
@keyframes shockw{from{width:10px;height:10px;opacity:1}to{width:300px;height:300px;opacity:0}}
.spark{position:absolute;width:8px;height:8px;margin:-4px 0 0 -4px;border-radius:50%;background:radial-gradient(#fff6c8,#ff8a1f);z-index:4;transition:transform .9s ease-out,opacity .9s}
"""

_COMMON_JS = """
const MV=DATA.moves||[],$=id=>document.getElementById(id);
const X=c=>PAD+c*CS,Y=r=>PAD+r*CS;
const board=$('board'),status=$('status'),warn=$('warn'),flash=$('flash');
const setS=t=>status.textContent=t,shake=c=>board.className=c||'';
const show=t=>{warn.textContent=t;warn.style.display='flex'},hide=()=>{warn.style.display='none'};
const stoneAt=(r,c)=>$('s'+r+'_'+c);
function slide(m,delay,trans){
  const e=stoneAt(m.fr[0],m.fr[1]);if(!e)return null;
  if(trans)e.style.transition=trans;
  e.style.transitionDelay=delay;
  e.style.transform='translate('+(m.to[1]-m.fr[1])*CS+'px,'+(m.to[0]-m.fr[0])*CS+'px)';
  return e;
}
function fit(){const s=Math.min(1,window.innerWidth/BW);$('wrap').style.transform='scale('+s+')'}
window.addEventListener('resize',fit);fit();
"""

_TSUNAMI_JS = """
setS('INPUT LOCKED · TREMOR');shake('shake-s');
setTimeout(()=>{show('WARNING — TSUNAMI EVENT');setS('WARNING')},900);
setTimeout(()=>{shake('shake-b');setS('SHOCK')},2000);
setTimeout(()=>{document.querySelectorAll('.ring').forEach((r,i)=>setTimeout(()=>r.classList.add('go'),i*350));setS('WAVE')},3000);
setTimeout(()=>{MV.forEach(m=>{const e=slide(m,(m.dist*0.07)+'s');if(e&&m.removed)e.style.opacity=0});setS('STONES SLIDING')},3200);
setTimeout(()=>{hide();shake('');setS('STABLE · UNLOCKING')},5200);
"""

_METEOR_JS = """
const met=$('met'),zone=$('zone'),crater=$('newcr');
warn.style.top='16px';warn.style.height='54px';warn.style.fontSize='22px';
setS('INPUT LOCKED · INCOMING');
setTimeout(()=>{show('WARNING — METEOR INBOUND');zone.style.opacity=1},300);
setTimeout(()=>{met.style.opacity=1;met.style.transform='translate(0,0)'},1300);
setTimeout(()=>{
  flash.style.opacity=.9;setTimeout(()=>flash.style.opacity=0,150);
  met.style.opacity=0;zone.style.opacity=0;shake('shake-b');setS('IMPACT');
  (DATA.destroyed||[]).forEach(d=>{const e=stoneAt(d.pos[0],d.pos[1]);if(!e)return;
    e.style.transition='transform .6s,opacity .6s';e.style.transform='scale(1.7)';e.style.opacity=0});
  crater.style.opacity=1;
  const px=X(DATA.center[1]),py=Y(DATA.center[0]);
  const sw=document.createElement('div');sw.className='shock';sw.style.left=px+'px';sw.style.top=py+'px';board.appendChild(sw);
  for(let i=0;i<16;i++){
    const sp=document.createElement('div');sp.className='spark';sp.style.left=px+'px';sp.style.top=py+'px';board.appendChild(sp);
    const a=Math.random()*6.283,d=50+Math.random()*90;
    requestAnimationFrame(()=>requestAnimationFrame(()=>{sp.style.transform='translate('+Math.cos(a)*d+'px,'+Math.sin(a)*d+'px) scale(.3)';sp.style.opacity=0}));
  }
},2300);
setTimeout(()=>{hide();shake('');setS('STABLE · UNLOCKING')},3500);
"""

_QUAKE_JS = """
const cls=DATA.axis==='H'?'shake-x':'shake-y';
setS('INPUT LOCKED · TREMOR');shake('shake-s');
setTimeout(()=>{show('WARNING — EARTHQUAKE EVENT');setS('WARNING')},700);
setTimeout(()=>{shake(cls);setS(DATA.axis==='H'?'QUAKE · LEFT-RIGHT':'QUAKE · UP-DOWN')},1500);
setTimeout(()=>{MV.forEach((m,i)=>slide(m,((i*37)%260)+'ms','transform .55s cubic-bezier(.3,1.5,.5,1)'));setS('STONES SHIFTING')},2100);
setTimeout(()=>{hide();shake('');setS('STABLE · UNLOCKING')},3700);
"""

_METEOR_SVG = (
    '<svg width="90" height="90" viewBox="0 0 90 90" style="overflow:visible">'
    '<defs><linearGradient id="tg" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#ffd27a" stop-opacity=".95"/>'
    '<stop offset=".45" stop-color="#ff6a1a" stop-opacity=".6"/><stop offset="1" stop-color="#ff3b00" stop-opacity="0"/></linearGradient>'
    '<radialGradient id="mg" cx=".4" cy=".35" r=".75"><stop offset="0" stop-color="#fff2b0"/>'
    '<stop offset=".45" stop-color="#ff8a1f"/><stop offset="1" stop-color="#7a1f05"/></radialGradient></defs>'
    '<polygon points="32,34 58,60 180,-80" fill="url(#tg)"/>'
    '<polygon points="40,30 60,52 135,-48" fill="#ffe08a" opacity=".45"/>'
    '<g class="rock"><polygon points="45,25 58,29 66,41 63,56 51,65 36,63 26,52 28,37" fill="url(#mg)" stroke="#5a1a05" stroke-width="2"/>'
    '<polyline points="38,40 46,48 44,58" stroke="#ffe08a" stroke-width="2" fill="none"/>'
    '<polyline points="52,36 56,46" stroke="#ffe08a" stroke-width="1.5" fill="none"/></g></svg>')

_HAND_SVG = (
    f'<svg id="handsvg" width="{BW}" height="{BW}" style="position:absolute;left:0;top:0;overflow:visible;z-index:4;pointer-events:none">'
    '<defs><linearGradient id="gm" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#b9c2cb"/>'
    '<stop offset=".5" stop-color="#7c8793"/><stop offset="1" stop-color="#4a535c"/></linearGradient></defs>'
    '<g id="hg" style="transform:translate(-100px,-200px)">'
    '<rect x="-7" y="-900" width="14" height="860" fill="url(#gm)"/>'
    '<rect x="-10" y="-60" width="20" height="14" rx="3" fill="#c0392b"/>'
    '<rect x="-19" y="-48" width="38" height="22" rx="5" fill="url(#gm)" stroke="#333"/>'
    '<g id="fl" style="transform-origin:-13px -32px;transition:transform .15s"><polygon points="-22,-32 -13,-32 -14,6 -20,18 -24,8" fill="url(#gm)" stroke="#333"/></g>'
    '<g id="fr" style="transform-origin:13px -32px;transition:transform .15s"><polygon points="22,-32 13,-32 14,6 20,18 24,8" fill="url(#gm)" stroke="#333"/></g>'
    '</g></svg>')

_GIANT_JS = """
const h=$('hg'),fl=$('fl'),fr=$('fr'),ease='cubic-bezier(.4,0,.2,1)';
const fingers=o=>{fl.style.transform='rotate('+(o?26:0)+'deg)';fr.style.transform='rotate('+(o?-26:0)+'deg)'};
const hstep=(x,y,dur,e,sx,sy)=>{
  h.style.transition='transform '+dur+'ms '+ease;h.style.transform='translate('+x+'px,'+y+'px)';
  if(e){e.style.transition='transform '+dur+'ms '+ease;e.style.transform='translate('+(x-sx)+'px,'+(y-sy)+'px)'}
};
setS('INPUT LOCKED · ROBOT ARM');shake('shake-s');
show('WARNING — GIANT ROBOT EVENT');
h.style.transform='translate('+X(MV[0].fr[1])+'px,-170px)';fingers(true);
setTimeout(()=>{hide();shake('')},1400);
let t=800,lastX=X(MV[0].fr[1]);
MV.forEach(m=>{
  const sx=X(m.fr[1]),sy=Y(m.fr[0]),tx=X(m.to[1]),ty=Y(m.to[0]),e=stoneAt(m.fr[0],m.fr[1]);
  setTimeout(()=>{fingers(true);hstep(sx,sy-44,450)},t);t+=450;
  setTimeout(()=>hstep(sx,sy,180),t);t+=180;
  setTimeout(()=>{fingers(false);if(e)e.style.filter='drop-shadow(0 6px 5px rgba(0,0,0,.4))'},t);t+=150;
  setTimeout(()=>hstep(sx,sy-44,180,e,sx,sy),t);t+=180;
  setTimeout(()=>hstep(tx,ty-44,500,e,sx,sy),t);t+=500;
  setTimeout(()=>hstep(tx,ty,180,e,sx,sy),t);t+=180;
  setTimeout(()=>{fingers(true);if(e)e.style.filter=''},t);t+=230;
  lastX=tx;
});
setTimeout(()=>{fingers(false);hstep(lastX,-170,600);setS('STABLE · UNLOCKING')},t);
"""

_WARN = {"TSUNAMI": "WARNING — TSUNAMI EVENT", "METEOR": "WARNING — METEOR INBOUND",
         "GIANT": "WARNING — GIANT ROBOT EVENT", "QUAKE": "WARNING — EARTHQUAKE EVENT"}


def build_anim(an):
    """이벤트 연출 HTML. 좌표는 실제 게임 데이터(an)와 동일하다."""
    kind, before = an["kind"], an["before"]
    body, css = [], _CSS
    for r in range(g.N):
        for c in range(g.N):
            v = before[r][c]
            if v in (g.BLACK, g.WHITE):
                body.append(_stone(r, c, v, f'id="s{r}_{c}"'))
            elif v == g.CRATER:
                body.append(_stone(r, c, v))
    if kind == "TSUNAMI":
        css += _TSUNAMI_CSS
        body.append("".join('<div class="ring"></div>' for _ in range(3)))
        kind_js = _TSUNAMI_JS
    elif kind == "METEOR":
        css += _METEOR_CSS
        cr, cc = an["center"]
        body.append(_stone(cr, cc, g.CRATER, 'id="newcr"').replace('class="st cr"', 'class="st cr new"'))
        body.append(f'<div id="zone" style="left:{PAD + cc * CS - 3 * CS // 2}px;top:{PAD + cr * CS - 3 * CS // 2}px;width:{3 * CS}px;height:{3 * CS}px"></div>')
        body.append(f'<div id="met" style="left:{PAD + cc * CS - 45}px;top:{PAD + cr * CS - 45}px;transform:translate(270px,-270px)">{_METEOR_SVG}</div>')
        kind_js = _METEOR_JS
    elif kind == "GIANT":
        body.append(_HAND_SVG)
        kind_js = _GIANT_JS
    else:
        kind_js = _QUAKE_JS
    data = {k: an[k] for k in ("moves", "center", "destroyed", "axis") if k in an}
    css = css.replace("%BW%", str(BW)).replace("%ST%", str(ST)).replace("%WTOP%", str(BW // 2 - 40))
    html = (f'<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>'
            f'<div id="wrap"><div id="status"></div><div id="board">{_grid_svg()}{"".join(body)}'
            f'<div id="warn">{_WARN[kind]}</div><div id="flash"></div></div></div>'
            f'<script>const DATA={json.dumps(data)},CS={CS},PAD={PAD},BW={BW};{_COMMON_JS}{kind_js}</script></body></html>')
    return html


# ---------------------------------------------------------------- 보드(버튼 그리드) 스타일 — 영역 폭에 맞춰 커짐(최대 540px)
def board_css():
    base = """
.st-key-board{width:100%;max-width:540px;container-type:inline-size;gap:0!important}
.st-key-board [data-testid="stVerticalBlock"]{gap:0!important}
.st-key-board [data-testid="stHorizontalBlock"]{gap:0!important;flex-wrap:nowrap!important;width:100cqw}
.st-key-board [data-testid="stColumn"],.st-key-board [data-testid="column"]{flex:0 0 calc(100cqw/15)!important;width:calc(100cqw/15)!important;min-width:0!important;padding:0!important}
.st-key-board [data-testid="stColumn"]>div,.st-key-board [data-testid="column"]>div{gap:0!important}
.st-key-board [class*="st-key-c_"]{background:#e3b869;border:.5px solid #b98a45;width:calc(100cqw/15);height:calc(100cqw/15);box-sizing:border-box}
.st-key-board [class*="st-key-c_"] [data-testid="stButton"]{width:100%;height:100%}
.st-key-board [class*="st-key-c_"] button{width:100%;height:100%;min-height:0;padding:0;border:none;background:transparent;border-radius:50%;line-height:1}
.st-key-board button *{color:inherit!important;font-size:10px;line-height:1;margin:0}
.st-key-board button{color:rgba(90,61,26,.4)!important}
.st-key-board button:disabled{opacity:1!important;cursor:default}
.st-key-board button:hover:not(:disabled){background:rgba(0,0,0,.14)!important}
"""
    rules = []
    for r in range(g.N):
        for c in range(g.N):
            v = S.board[r][c]
            if v == g.EMPTY:
                continue
            bg = {g.BLACK: "radial-gradient(circle at 35% 30%,#777,#0d0d0d 65%)",
                  g.WHITE: "radial-gradient(circle at 35% 30%,#fff,#cfcfcf 70%)",
                  g.CRATER: "radial-gradient(circle,#1a1008 0 20%,#d4561c 23% 36%,#7a4a2a 39% 58%,rgba(70,45,25,.4) 61% 70%,transparent 73%)"}[v]
            ring = "box-shadow:0 0 0 2px #e53935!important;" if S.last == (r, c) else ""
            rules.append(f".st-key-c_{r}_{c} button{{background:{bg}!important;color:transparent!important;"
                         f"transform:scale({1.15 if v == g.CRATER else .86});{ring}}}")
    return "<style>" + base + "".join(rules) + "</style>"


# ---------------------------------------------------------------- 메인 화면
phase2 = S.moves >= 5
st.markdown(
    "<div style='padding:10px 16px;border-radius:6px;font-family:monospace;letter-spacing:.08em;"
    + ("background:#2b0f14;color:#ff6b6b'>PHASE 02 · ARCADE — 돌발 이벤트 활성"
       if phase2 else "background:#f1ece1;color:#6b5a3e'>PHASE 01 · CLASSIC — 평범한 오목")
    + "</div>", unsafe_allow_html=True)

left, right = st.columns([5, 3], gap="large")
anim_dur = 0

with left:
    if S.anim:
        anim_dur = S.anim["dur"]
        html = build_anim(S.anim)
        if hasattr(st, "iframe"):          # components.v1.html 은 폐기 예정 → 신규 API 우선
            st.iframe(html, height=BW + 44)
        else:
            components.html(html, height=BW + 44)
    else:
        st.markdown(board_css(), unsafe_allow_html=True)
        locked = S.turn != g.PLAYER or S.winner is not None
        with st.container(key="board"):
            for r in range(g.N):
                cols = st.columns(g.N, gap="small")
                for c in range(g.N):
                    v = S.board[r][c]
                    cols[c].button({g.EMPTY: "·", g.BLACK: "●", g.WHITE: "○", g.CRATER: "✹"}[v],
                                   key=f"c_{r}_{c}", on_click=on_cell, args=(r, c),
                                   disabled=locked or v != g.EMPTY)

with right:
    who = "종료" if S.winner else ("나 ●" if S.turn == g.PLAYER else "AI ○")
    m1, m2, m3 = st.columns(3)
    m1.metric("현재 턴", who)
    m2.metric("착수 횟수", S.moves)
    m3.metric("이벤트", S.events_n)

    if S.winner == "player":
        st.success("플레이어 승리!")
    elif S.winner == "ai":
        st.error("AI 승리")
    elif S.winner == "draw":
        st.info("무승부")
    if S.winner:
        st.button("새 게임", on_click=init_state, key="new_game_main", type="primary")
    if S.ai_say:
        st.markdown(f"**AI:** {S.ai_say}")

    with st.expander("설정", expanded=False):
        groq_key = st.text_input("Groq API Key (BYOK)", type="password", key="groq_key",
                                 help="브라우저 세션에만 보관되며 저장·로그되지 않습니다.")
        model = st.text_input("모델", value=g.DEFAULT_MODEL, key="groq_model")
        st.slider("이벤트 발생 확률 (%)", 0, 60, 30, 5, key="event_prob")
        if groq_key:
            st.caption("AI: Groq 연동 중 (강제수는 직접 계산)")
            if S.llm_err:
                st.warning(f"Groq 호출 실패 → 기본 AI로 대체: {S.llm_err}")
        else:
            st.caption("AI: 기본 휴리스틱 (키 입력 시 Groq가 후보 수 중 선택)")
        st.button("새 게임", on_click=init_state, key="new_game_side")

    st.subheader("기록")
    for tag, msg in reversed(S.log):
        st.text(f"[{tag}] {msg}")

# ---------------------------------------------------------------- 진행 (렌더 이후)
if S.anim:                                   # 애니메이션 동안 입력 잠금 → 종료 후 재개
    time.sleep((anim_dur + 700) / 1000 * ANIM_SCALE)
    S.anim = None
    st.rerun()
elif S.turn == g.AI and not S.winner:
    with st.spinner("AI가 생각 중..."):
        decision = g.ai_decide(g.copy_board(S.board), api_key=groq_key.strip() if groq_key else "",
                               model=model or g.DEFAULT_MODEL)
        apply_ai(decision)
    st.rerun()
