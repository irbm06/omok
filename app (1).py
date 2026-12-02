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
MIN_GAP = 6          # 이벤트 사이 최소 착수 수
CS, PAD, ST = 30, 15, 26   # 애니메이션 보드: 칸 크기 / 여백 / 돌 지름 (클릭 보드와 동일한 450px)
BW = 14 * CS + 2 * PAD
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
    S.mode = None
    S.double_left = 0
    S.uses = {"player": {"remove": 1, "double": 1}, "ai": {"remove": 1, "double": 1}}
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


def trigger_event():
    kind = random.choices(["TSUNAMI", "METEOR"], [0.55, 0.45])[0]
    before = g.copy_board(S.board)
    if kind == "TSUNAMI":
        new, moves, _k = g.tsunami(before)
        lost = sum(m["removed"] for m in moves)
        info = dict(moves=moves)
        msg = f"해일 발생 — 돌 {len(moves) - lost}개 재배치, {lost}개 유실"
    else:
        new, info = g.meteor(before)
        msg = f"운석 충돌 {coord(*info['center'])} — 돌 {len(info['destroyed'])}개 소멸, 분화구 생성"
    S.board = new
    S.last = None
    S.last_event_at = S.moves
    S.events_n += 1
    S.anim = dict(kind=kind, before=before, info=info)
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
    if S.turn != g.PLAYER or S.winner or S.anim:
        return
    b = S.board
    if S.mode == "remove":
        if b[r][c] != g.AI:
            return
        b[r][c] = g.EMPTY
        S.uses["player"]["remove"] -= 1
        S.mode, S.last = None, None
        log("ABILITY", f"제거 능력 — AI 돌 {coord(r, c)} 제거")
        end_turn(g.PLAYER)
        return
    if b[r][c] != g.EMPTY:
        return
    if S.mode == "double":
        if S.double_left == 2:
            S.uses["player"]["double"] -= 1
            log("ABILITY", "이중 착수 발동")
        place(g.PLAYER, r, c)
        S.double_left -= 1
        if check_end() or S.double_left > 0:
            return
        S.mode = None
    else:
        place(g.PLAYER, r, c)
        if check_end():
            return
    end_turn(g.PLAYER)


def apply_ai(d):
    S.ai_say = d.get("comment", "")
    S.llm_err = d.get("llm_err", "")
    act = d["action"]
    if act == "none":
        S.winner = "draw"
        return
    if act == "remove":
        r, c = d["cells"][0]
        S.board[r][c] = g.EMPTY
        S.uses["ai"]["remove"] -= 1
        S.last = None
        log("ABILITY", f"AI 제거 능력 — 내 돌 {coord(r, c)} 제거")
        end_turn(g.AI)
        return
    if act == "double":
        S.uses["ai"]["double"] -= 1
        log("ABILITY", "AI 이중 착수 발동")
    for r, c in d["cells"]:
        place(g.AI, r, c)
        if check_end():
            return
    end_turn(g.AI)


def set_mode(m):
    S.mode = m
    S.double_left = 2 if m == "double" else 0


def cancel_mode():
    S.mode, S.double_left = None, 0


# ---------------------------------------------------------------- 애니메이션 HTML
def _grid_svg():
    lines = []
    for i in range(g.N):
        p = PAD + i * CS
        lines.append(f'<line x1="{PAD}" y1="{p}" x2="{BW - PAD}" y2="{p}"/>')
        lines.append(f'<line x1="{p}" y1="{PAD}" x2="{p}" y2="{BW - PAD}"/>')
    dots = "".join(f'<circle cx="{PAD + c * CS}" cy="{PAD + r * CS}" r="3.5"/>'
                   for r, c in [(3, 3), (3, 11), (11, 3), (11, 11), (7, 7)])
    return (f'<svg width="{BW}" height="{BW}"><g stroke="#5a3d1a" stroke-width="1">{"".join(lines)}</g>'
            f'<g fill="#5a3d1a">{dots}</g></svg>')


def _stone(r, c, who, extra="", style=""):
    cls = {g.BLACK: "b", g.WHITE: "w", g.CRATER: "cr"}[who]
    return (f'<div class="st {cls}" style="left:{PAD + c * CS - ST // 2}px;top:{PAD + r * CS - ST // 2}px;{style}" {extra}></div>')


_CSS = """
body{margin:0;font-family:sans-serif;background:transparent}
#wrap{width:%BW%px;margin:0 auto}
#status{font:600 13px monospace;letter-spacing:.12em;color:#555;height:24px}
#board{position:relative;width:%BW%px;height:%BW%px;background:#e3b869;border-radius:6px;overflow:hidden;box-shadow:0 2px 10px rgba(0,0,0,.35)}
#board svg{position:absolute;left:0;top:0}
.st{position:absolute;width:%ST%px;height:%ST%px;border-radius:50%;transition:transform 1.3s cubic-bezier(.2,.8,.25,1),opacity .8s}
.b{background:radial-gradient(circle at 35% 30%,#777,#0d0d0d 65%)}
.w{background:radial-gradient(circle at 35% 30%,#fff,#cfcfcf 70%);border:1px solid #999;box-sizing:border-box}
.cr{background:radial-gradient(circle,#2a1c0e 35%,#6b4a24 68%,transparent 72%)}
@keyframes sm{0%,100%{transform:translate(0,0)}25%{transform:translate(-1px,1px)}75%{transform:translate(1px,-1px)}}
@keyframes bg{0%,100%{transform:translate(0,0) rotate(0)}25%{transform:translate(-7px,4px) rotate(-.6deg)}50%{transform:translate(6px,-5px) rotate(.5deg)}75%{transform:translate(-4px,-6px) rotate(-.4deg)}}
@keyframes blink{50%{opacity:.55}}
.shake-s{animation:sm .12s infinite}
.shake-b{animation:bg .08s infinite}
#warn{position:absolute;left:0;right:0;top:190px;height:70px;background:rgba(200,0,20,.9);color:#fff;font:800 21px monospace;display:none;align-items:center;justify-content:center;letter-spacing:.06em;animation:blink .5s infinite;z-index:5}
"""

_TSUNAMI = """
.ring{position:absolute;left:50%;top:50%;border:4px solid rgba(255,255,255,.85);border-radius:50%;transform:translate(-50%,-50%);opacity:0;z-index:3}
.ring.go{animation:ripple 1.4s ease-out forwards}
@keyframes ripple{from{width:10px;height:10px;opacity:.9}to{width:1000px;height:1000px;opacity:0}}
"""

_TSUNAMI_JS = """
const st=[...document.querySelectorAll('.st[data-dx]')],board=document.getElementById('board'),
 status=document.getElementById('status'),warn=document.getElementById('warn'),rings=[...document.querySelectorAll('.ring')];
const setS=t=>status.textContent=t;
setS('INPUT LOCKED · TREMOR');board.className='shake-s';
setTimeout(()=>{warn.style.display='flex';setS('WARNING')},900);
setTimeout(()=>{board.className='shake-b';setS('SHOCK')},2000);
setTimeout(()=>{rings.forEach((r,i)=>setTimeout(()=>r.classList.add('go'),i*350));setS('WAVE')},3000);
setTimeout(()=>{st.forEach(el=>{el.style.transitionDelay=(el.dataset.d*0.07)+'s';
 el.style.transform='translate('+el.dataset.dx+'px,'+el.dataset.dy+'px)';
 if(el.dataset.rm==='1')el.style.opacity=0;});setS('STONES SLIDING')},3200);
setTimeout(()=>{warn.style.display='none';board.className='';setS('STABLE · UNLOCKING')},5200);
"""

_METEOR = """
#met{position:absolute;width:34px;height:34px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#ffe9a8,#ff7a1a 55%,#8a1a00);box-shadow:-30px -30px 40px 8px rgba(255,120,30,.55);z-index:4;transition:transform .8s cubic-bezier(.6,0,1,.8);opacity:0}
#zone{position:absolute;border:2px dashed #e53935;background:rgba(229,57,53,.15);opacity:0;z-index:2;animation:blink .6s infinite}
#flash{position:absolute;inset:0;background:#fff;opacity:0;z-index:6;pointer-events:none;transition:opacity .15s}
.burn{transform:scale(1.7);opacity:0!important;transition:transform .6s,opacity .6s}
.cr.new{opacity:0;transition:opacity .6s}
"""

_METEOR_JS = """
const board=document.getElementById('board'),status=document.getElementById('status'),warn=document.getElementById('warn'),
 met=document.getElementById('met'),zone=document.getElementById('zone'),flash=document.getElementById('flash');
const setS=t=>status.textContent=t;
warn.style.top='14px';warn.style.height='46px';warn.style.fontSize='18px';
setS('INPUT LOCKED · INCOMING');
setTimeout(()=>{warn.style.display='flex';zone.style.opacity=1},300);
setTimeout(()=>{met.style.opacity=1;met.style.transform='translate(0,0)'},1500);
setTimeout(()=>{flash.style.opacity=.9;setTimeout(()=>flash.style.opacity=0,150);met.style.opacity=0;zone.style.opacity=0;
 board.className='shake-b';setS('IMPACT');
 document.querySelectorAll('[data-burn]').forEach(e=>e.classList.add('burn'));
 const cr=document.querySelector('.cr.new');if(cr)cr.style.opacity=1;},2300);
setTimeout(()=>{board.className='';warn.style.display='none';setS('STABLE · UNLOCKING')},3400);
"""


def build_anim(kind, before, info):
    """이벤트 연출 HTML과 지속 시간(ms). 좌표는 실제 게임 데이터(info)와 동일."""
    body, css, js, warn_txt, dur = [], _CSS, "", "", 0
    for r in range(g.N):          # 이전 분화구는 정적으로 표시
        for c in range(g.N):
            if before[r][c] == g.CRATER:
                body.append(_stone(r, c, g.CRATER))
    if kind == "TSUNAMI":
        css += _TSUNAMI
        for m in info["moves"]:
            (r, c), (tr, tc) = m["fr"], m["to"]
            body.append(_stone(r, c, m["who"], extra=(
                f'data-dx="{(tc - c) * CS}" data-dy="{(tr - r) * CS}" data-d="{m["dist"]}" '
                f'data-rm="{1 if m["removed"] else 0}"')))
        body.append("".join('<div class="ring"></div>' for _ in range(3)))
        js, warn_txt, dur = _TSUNAMI_JS, "WARNING — TSUNAMI EVENT", 5600
    else:
        css += _METEOR
        cr, cc = info["center"]
        burned = {tuple(d["pos"]) for d in info["destroyed"]}
        for r in range(g.N):
            for c in range(g.N):
                if before[r][c] in (g.BLACK, g.WHITE):
                    body.append(_stone(r, c, before[r][c], extra='data-burn="1"' if (r, c) in burned else ""))
        body.append(_stone(cr, cc, g.CRATER).replace('class="st cr"', 'class="st cr new"'))
        body.append(f'<div id="zone" style="left:{PAD + (cc - 1) * CS - CS // 2}px;top:{PAD + (cr - 1) * CS - CS // 2}px;width:{3 * CS}px;height:{3 * CS}px"></div>')
        body.append(f'<div id="met" style="left:{PAD + cc * CS - 17}px;top:{PAD + cr * CS - 17}px;transform:translate(320px,-320px)"></div>')
        js, warn_txt, dur = _METEOR_JS, "WARNING — METEOR INBOUND", 4000
    html = (f'<!doctype html><html><head><meta charset="utf-8"><style>{css.replace("%BW%", str(BW)).replace("%ST%", str(ST))}</style></head><body>'
            f'<div id="wrap"><div id="status"></div><div id="board">{_grid_svg()}{"".join(body)}'
            f'<div id="warn">{warn_txt}</div><div id="flash"></div></div></div><script>{js}</script></body></html>')
    return html, dur


# ---------------------------------------------------------------- 보드(버튼 그리드) 스타일
def board_css():
    base = """
.st-key-board{width:450px;max-width:100%;gap:0!important;overflow-x:auto}
.st-key-board [data-testid="stVerticalBlock"]{gap:0!important}
.st-key-board [data-testid="stHorizontalBlock"]{gap:0!important;flex-wrap:nowrap!important;width:450px}
.st-key-board [data-testid="stColumn"],.st-key-board [data-testid="column"]{flex:0 0 30px!important;width:30px!important;min-width:0!important;padding:0!important}
.st-key-board [data-testid="stColumn"]>div,.st-key-board [data-testid="column"]>div{gap:0!important}
.st-key-board [class*="st-key-c_"]{background:#e3b869;border:.5px solid #b98a45;width:30px;height:30px;box-sizing:border-box}
.st-key-board [class*="st-key-c_"] [data-testid="stButton"]{width:30px;height:30px}
.st-key-board [class*="st-key-c_"] button{width:30px;height:30px;min-height:0;padding:0;border:none;background:transparent;border-radius:50%;line-height:1}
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
                  g.CRATER: "radial-gradient(circle,#2a1c0e 35%,#6b4a24 70%)"}[v]
            ring = "box-shadow:0 0 0 2px #e53935!important;" if S.last == (r, c) else ""
            rules.append(f".st-key-c_{r}_{c} button{{background:{bg}!important;color:transparent!important;"
                         f"transform:scale(.86);{ring}}}")
    return "<style>" + base + "".join(rules) + "</style>"


# ---------------------------------------------------------------- 사이드바
with st.sidebar:
    st.header("설정")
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
    st.divider()
    st.button("새 게임", on_click=init_state, use_container_width=True, key="new_game_side")

# ---------------------------------------------------------------- 메인 화면
phase2 = S.moves >= 5
st.markdown(
    "<div style='padding:10px 16px;border-radius:6px;font-family:monospace;letter-spacing:.08em;"
    + ("background:#2b0f14;color:#ff6b6b'>PHASE 02 · ARCADE — 돌발 이벤트 / 특수 능력 활성"
       if phase2 else "background:#f1ece1;color:#6b5a3e'>PHASE 01 · CLASSIC — 평범한 오목")
    + "</div>", unsafe_allow_html=True)

left, right = st.columns([3, 2], gap="large")
anim_dur = 0

with left:
    if S.anim:
        html, anim_dur = build_anim(S.anim["kind"], S.anim["before"], S.anim["info"])
        if hasattr(st, "iframe"):          # components.v1.html 은 폐기 예정 → 신규 API 우선
            st.iframe(html, height=BW + 40)
        else:
            components.html(html, height=BW + 40)
    else:
        st.markdown(board_css(), unsafe_allow_html=True)
        locked = S.turn != g.PLAYER or S.winner is not None
        with st.container(key="board"):
            for r in range(g.N):
                cols = st.columns(g.N, gap="small")
                for c in range(g.N):
                    v = S.board[r][c]
                    disabled = locked or (v != g.AI if S.mode == "remove" else v != g.EMPTY)
                    cols[c].button({g.EMPTY: "·", g.BLACK: "●", g.WHITE: "○", g.CRATER: "✹"}[v],
                                   key=f"c_{r}_{c}", on_click=on_cell, args=(r, c), disabled=disabled)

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

    st.subheader("특수 능력")
    up = S.uses["player"]
    free = phase2 and S.turn == g.PLAYER and not S.winner and S.mode is None and not S.anim
    a, b = st.columns(2)
    a.button(f"제거 ({up['remove']})", disabled=not (free and up["remove"] > 0),
             on_click=set_mode, args=("remove",), use_container_width=True, key="ab_remove")
    b.button(f"이중 착수 ({up['double']})", disabled=not (free and up["double"] > 0),
             on_click=set_mode, args=("double",), use_container_width=True, key="ab_double")
    if not phase2:
        st.caption("5수 이후 사용 가능")
    elif S.mode == "remove":
        st.warning("제거할 AI 돌을 클릭하세요 (턴 소모)")
        st.button("취소", on_click=cancel_mode, key="cancel_mode")
    elif S.mode == "double":
        st.warning(f"이번 턴에 {S.double_left}개 더 놓을 수 있습니다")
        if S.double_left == 2:
            st.button("취소", on_click=cancel_mode, key="cancel_mode")
    else:
        st.caption(f"AI 남은 능력 — 제거 {S.uses['ai']['remove']} · 이중 착수 {S.uses['ai']['double']}")

    if S.ai_say:
        st.markdown(f"**AI:** {S.ai_say}")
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
        decision = g.ai_decide(g.copy_board(S.board), S.uses["ai"], S.moves,
                               api_key=groq_key.strip() if groq_key else "", model=model or g.DEFAULT_MODEL)
        apply_ai(decision)
    st.rerun()
