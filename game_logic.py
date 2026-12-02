"""오목 게임 로직 (UI 비의존). Streamlit 없이 단독 테스트 가능."""
import json
import math
import random

N = 15
EMPTY, BLACK, WHITE, CRATER = 0, 1, 2, 3
PLAYER, AI = BLACK, WHITE
DIRS = [(0, 1), (1, 0), (1, 1), (1, -1)]
CENTER = N // 2
DEFAULT_MODEL = "llama-3.3-70b-versatile"


# ---------------------------------------------------------------- 기본
def new_board():
    return [[EMPTY] * N for _ in range(N)]


def inb(r, c):
    return 0 <= r < N and 0 <= c < N


def opp(who):
    return WHITE if who == BLACK else BLACK


def copy_board(b):
    return [row[:] for row in b]


def stones(b, who=None):
    return [(r, c) for r in range(N) for c in range(N)
            if (b[r][c] == who if who else b[r][c] in (BLACK, WHITE))]


def is_full(b):
    return all(b[r][c] != EMPTY for r in range(N) for c in range(N))


def find_winner(b):
    """5목 이상을 가진 색의 집합을 반환 (이벤트 후 양쪽 동시 5목 가능)."""
    found = set()
    for r in range(N):
        for c in range(N):
            w = b[r][c]
            if w not in (BLACK, WHITE):
                continue
            for dr, dc in DIRS:
                pr, pc = r - dr, c - dc
                if inb(pr, pc) and b[pr][pc] == w:
                    continue
                n, rr, cc = 0, r, c
                while inb(rr, cc) and b[rr][cc] == w:
                    n += 1
                    rr += dr
                    cc += dc
                if n >= 5:
                    found.add(w)
    return found


# ---------------------------------------------------------------- 이벤트
def _rnd(x):
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def _nearest_free(b, r, c):
    for d in range(1, N):
        for rr in range(r - d, r + d + 1):
            for cc in range(c - d, c + d + 1):
                if max(abs(rr - r), abs(cc - c)) == d and inb(rr, cc) and b[rr][cc] == EMPTY:
                    return rr, cc
    return None


def tsunami(b, rng=random, k=None):
    """중앙에서 바깥으로 돌을 k칸 밀어낸다.
    - 바깥쪽 돌부터 처리해 겹침 방지, 목적지가 막혀 있으면 안쪽으로 한 칸씩 되돌아가며 빈칸 탐색
    - 목적지가 보드 밖이면 제거
    반환: (새 보드, 이동 목록, k). 이동 목록의 to 는 애니메이션과 실제 좌표가 동일.
    """
    k = k or rng.choice([2, 3])
    new = copy_board(b)
    order = stones(b)
    for r, c in order:
        new[r][c] = EMPTY
    order.sort(key=lambda p: -max(abs(p[0] - CENTER), abs(p[1] - CENTER)))
    moves = []
    for r, c in order:
        who = b[r][c]
        dr, dc = r - CENTER, c - CENTER
        m = max(abs(dr), abs(dc))
        if m == 0:
            new[r][c] = who
            moves.append(dict(fr=(r, c), to=(r, c), who=who, removed=False, dist=0))
            continue
        tr, tc = r + _rnd(dr * k / m), c + _rnd(dc * k / m)
        if not inb(tr, tc):
            moves.append(dict(fr=(r, c), to=(tr, tc), who=who, removed=True, dist=m))
            continue
        dest = None
        for t in range(k, -1, -1):
            rr, cc = r + _rnd(dr * t / m), c + _rnd(dc * t / m)
            if inb(rr, cc) and new[rr][cc] == EMPTY:
                dest = (rr, cc)
                break
        if dest is None:
            dest = _nearest_free(new, r, c)
        new[dest[0]][dest[1]] = who
        moves.append(dict(fr=(r, c), to=dest, who=who, removed=False, dist=m))
    return new, moves, k


def meteor(b, rng=random):
    """돌 근처에 운석 낙하: 3x3 범위의 돌 제거 + 중심에 분화구(착수 불가칸)."""
    pool = stones(b)
    r0, c0 = rng.choice(pool) if pool else (CENTER, CENTER)
    cr = min(max(r0 + rng.randint(-1, 1), 1), N - 2)
    cc = min(max(c0 + rng.randint(-1, 1), 1), N - 2)
    new = copy_board(b)
    destroyed = []
    for r in range(cr - 1, cr + 2):
        for c in range(cc - 1, cc + 2):
            if new[r][c] in (BLACK, WHITE):
                destroyed.append(dict(pos=(r, c), who=new[r][c]))
                new[r][c] = EMPTY
    new[cr][cc] = CRATER
    return new, dict(center=(cr, cc), destroyed=destroyed)


def giant(b, rng=random, n=None):
    """거신병: 로봇 손이 돌 n개를 집어 빈칸 아무 곳에나 옮겨 놓는다. 겹침 없음."""
    pool = stones(b)
    empties = [(r, c) for r in range(N) for c in range(N) if b[r][c] == EMPTY]
    n = min(n or rng.randint(3, 5), len(pool), len(empties))
    picked = rng.sample(pool, n)
    dests = rng.sample(empties, n)
    new = copy_board(b)
    for r, c in picked:
        new[r][c] = EMPTY
    moves = []
    for (r, c), (tr, tc) in zip(picked, dests):
        new[tr][tc] = b[r][c]
        moves.append(dict(fr=(r, c), to=(tr, tc), who=b[r][c]))
    return new, moves


def quake(b, rng=random):
    """지진: 판이 좌우(H) 또는 상하(V)로 흔들려 돌이 그 축을 따라 1~2칸씩 흩어진다.
    보드 밖으로는 나가지 않고, 막히면 가능한 칸까지만 이동한다."""
    axis = rng.choice(["H", "V"])
    new = copy_board(b)
    order = stones(b)
    for r, c in order:
        new[r][c] = EMPTY
    rng.shuffle(order)
    moves = []
    for r, c in order:
        who = b[r][c]
        sgn = rng.choice([-1, 1])
        steps = rng.randint(1, 2)
        dest = None
        for t in range(steps, -1, -1):
            rr, cc = (r, c + sgn * t) if axis == "H" else (r + sgn * t, c)
            if inb(rr, cc) and new[rr][cc] == EMPTY:
                dest = (rr, cc)
                break
        if dest is None:
            dest = _nearest_free(new, r, c)
        new[dest[0]][dest[1]] = who
        moves.append(dict(fr=(r, c), to=dest, who=who))
    return new, moves, axis


# ---------------------------------------------------------------- AI
def _pattern(cnt, open_ends):
    if cnt >= 5:
        return 100000
    table = {4: (0, 1000, 10000), 3: (0, 100, 1000), 2: (0, 10, 100), 1: (0, 1, 10)}
    return table[cnt][open_ends]


def cell_score(b, r, c, who):
    """(r,c)에 who가 둔다고 가정했을 때의 패턴 점수."""
    total = 0
    for dr, dc in DIRS:
        cnt, ends = 1, 0
        for s in (1, -1):
            rr, cc = r + dr * s, c + dc * s
            while inb(rr, cc) and b[rr][cc] == who:
                cnt += 1
                rr += dr * s
                cc += dc * s
            if inb(rr, cc) and b[rr][cc] == EMPTY:
                ends += 1
        total += _pattern(cnt, ends)
    return total


def makes_five(b, r, c, who):
    for dr, dc in DIRS:
        cnt = 1
        for s in (1, -1):
            rr, cc = r + dr * s, c + dc * s
            while inb(rr, cc) and b[rr][cc] == who:
                cnt += 1
                rr += dr * s
                cc += dc * s
        if cnt >= 5:
            return True
    return False


def candidates(b):
    near = set()
    for r, c in stones(b):
        for rr in range(r - 2, r + 3):
            for cc in range(c - 2, c + 3):
                if inb(rr, cc) and b[rr][cc] == EMPTY:
                    near.add((rr, cc))
    if not near:
        near.add((CENTER, CENTER))
    return near


def rank_cells(b, me):
    you = opp(me)
    out = []
    for r, c in candidates(b):
        a, d = cell_score(b, r, c, me), cell_score(b, r, c, you)
        center_bonus = (N - max(abs(r - CENTER), abs(c - CENTER))) * 0.5
        out.append((a * 1.05 + d + center_bonus, a, d, r, c))
    out.sort(reverse=True)
    return out


_LINES = ["…", "여기가 급소지.", "흥미로운 수네.", "이 판은 내가 가져간다.", "그쪽은 막아야 할걸?"]


def llm_pick(api_key, model, board, ranked, timeout=8):
    """Groq에게 후보 중 한 수를 고르게 한다. 실패하면 (None, '', 오류메시지)."""
    try:
        import requests
        sym = {EMPTY: ".", BLACK: "X", WHITE: "O", CRATER: "#"}
        rows = "\n".join("".join(sym[v] for v in row) for row in board)
        cand_txt = "\n".join(f"{i}: row={r}, col={c}, score={int(t)}"
                             for i, (t, _a, _d, r, c) in enumerate(ranked))
        prompt = (
            "너는 오목 AI(O, 백)다. X는 상대, #는 운석 분화구(착수 불가)다.\n"
            f"보드(15x15):\n{rows}\n\n후보 수:\n{cand_txt}\n\n"
            '후보 중 가장 좋은 수의 번호를 골라 JSON으로만 답해: {"index": 번호, "comment": "한국어 한마디(20자 이내)"}'
        )
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=dict(model=model, temperature=0.4, max_tokens=100,
                      response_format={"type": "json_object"},
                      messages=[{"role": "user", "content": prompt}]),
            timeout=timeout,
        )
        resp.raise_for_status()
        data = json.loads(resp.json()["choices"][0]["message"]["content"])
        idx = int(data["index"])
        if not 0 <= idx < len(ranked):
            return None, "", "범위를 벗어난 후보 번호"
        return idx, str(data.get("comment", ""))[:40], ""
    except Exception as e:  # 네트워크·키·파싱 오류 모두 휴리스틱으로 대체
        return None, "", f"{type(e).__name__}: {str(e)[:80]}"


def ai_decide(board, api_key="", model=DEFAULT_MODEL, rng=random):
    """AI의 한 턴 결정. 승리 > 필수 방어 > 공격·방어 균형 점수 순. 키가 있으면 상위 후보 중 Groq가 선택."""
    me = WHITE
    ranked = rank_cells(board, me)
    if not ranked:
        return dict(action="none")
    best = ranked[0]
    if makes_five(board, best[3], best[4], me):
        return dict(action="place", cells=[(best[3], best[4])], comment="끝이야.", llm_err="")

    choice, comment, err = best, rng.choice(_LINES), ""
    if api_key and best[0] < 10000:  # 강제수(승리·필수 방어)는 LLM에 맡기지 않는다
        top = [x for x in ranked[:5] if x[0] >= best[0] * 0.4]
        idx, said, err = llm_pick(api_key, model, board, top)
        if idx is not None:
            choice, comment = top[idx], said or comment
    return dict(action="place", cells=[(choice[3], choice[4])], comment=comment, llm_err=err)
