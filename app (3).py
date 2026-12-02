"""AI 대전형 아케이드 오목 — Streamlit 앱. 실행: streamlit run app.py"""
import os
import random
import time

import streamlit as st

import board_ui
import game_logic as g

st.set_page_config(page_title="오목", page_icon="⚫", layout="wide")

S = st.session_state
ANIM_SCALE = float(os.environ.get("OMOK_ANIM_SCALE", "1"))  # 테스트용: 0 이면 대기 없음
MIN_GAP = 6                                                  # 이벤트 사이 최소 착수 수
COLS = "ABCDEFGHIJKLMNO"
board_component = board_ui.get_board_component()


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
    S.anim_seq = S.get("anim_seq", 0) + 1
    S.anim = dict(id=S.anim_seq, kind=kind, before=before, dur=dur, **payload)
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
    if not (0 <= r < g.N and 0 <= c < g.N):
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


def on_board_click():
    v = S.get("omok_board")
    if isinstance(v, dict) and "r" in v and "c" in v:
        on_cell(int(v["r"]), int(v["c"]))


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

with left:
    if S.winner:
        hint = "GAME OVER"
    elif S.mode == "remove":
        hint = "REMOVE — 제거할 AI 돌을 클릭"
    elif S.mode == "double":
        hint = f"DOUBLE — {S.double_left}개 더 착수"
    elif S.turn == g.PLAYER:
        hint = "YOUR TURN"
    else:
        hint = "AI THINKING..."
    board_component(
        state=dict(board=S.board, last=list(S.last) if S.last else None, mode=S.mode,
                   can_click=bool(S.turn == g.PLAYER and not S.winner and not S.anim),
                   phase2=phase2, hint=hint, anim=S.anim),
        key="omok_board", default=None, on_change=on_board_click)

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
    time.sleep((S.anim["dur"] + 700) / 1000 * ANIM_SCALE)
    S.anim = None
    st.rerun()
elif S.turn == g.AI and not S.winner:
    with st.spinner("AI가 생각 중..."):
        decision = g.ai_decide(g.copy_board(S.board), S.uses["ai"], S.moves,
                               api_key=groq_key.strip() if groq_key else "", model=model or g.DEFAULT_MODEL)
        apply_ai(decision)
    st.rerun()
