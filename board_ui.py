"""Streamlit용 15x15 오목판 UI.

app2.py에서 사용하는 인터페이스:
    board_component = get_board_component()
    board_component(state=..., key=..., default=..., on_change=...)

외부 커스텀 컴포넌트 없이 Streamlit 버튼으로 오목판을 표시합니다.
"""

from __future__ import annotations

from typing import Any, Callable

import streamlit as st


def _stone_label(value: Any) -> str:
    """게임 로직의 돌 값을 화면용 기호로 변환합니다."""
    try:
        import game_logic as g

        if value == g.EMPTY:
            return "·"
        if value == g.PLAYER or value == getattr(g, "BLACK", object()):
            return "●"
        if value == g.AI or value == getattr(g, "WHITE", object()):
            return "○"
    except (ImportError, AttributeError):
        pass

    if value in (None, "", 0, "."):
        return "·"
    if value in ("B", "BLACK", "black", "●", 1):
        return "●"
    if value in ("W", "WHITE", "white", "○", -1, 2):
        return "○"
    return str(value)


def get_board_component() -> Callable[..., None]:
    """app2.py의 board_component 호출과 호환되는 오목판 렌더러."""

    def render_board(
        *,
        state: dict[str, Any],
        key: str = "omok_board",
        default: Any = None,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        board = state.get("board", [])
        can_click = bool(state.get("can_click", False))
        last = state.get("last")
        hint = state.get("hint", "")
        phase2 = bool(state.get("phase2", False))
        size = len(board)

        st.markdown(
            "<div style='display:flex;justify-content:space-between;"
            "align-items:center;margin:0 0 8px 0;'>"
            f"<strong>{hint}</strong>"
            f"<span style='font-size:12px;color:{'#ff7777' if phase2 else '#9a896c'};'>"
            f"{'ARCADE MODE' if phase2 else 'CLASSIC MODE'}</span></div>",
            unsafe_allow_html=True,
        )

        if not board or size == 0:
            st.warning("오목판 데이터가 없습니다.")
            return

        # 버튼형 오목판: 빈칸만 클릭할 수 있고, 착수 시 app2.py의 콜백을 호출합니다.
        for r, row in enumerate(board):
            cols = st.columns(size, gap="small")
            for c, value in enumerate(row):
                label = _stone_label(value)
                is_empty = label == "·"
                is_last = last is not None and list(last) == [r, c]
                if is_last and is_empty:
                    label = "⌖"

                with cols[c]:
                    clicked = st.button(
                        label,
                        key=f"{key}_cell_{r}_{c}",
                        disabled=(not can_click or not is_empty),
                        use_container_width=True,
                        type="primary" if is_last else "secondary",
                    )

                if clicked:
                    st.session_state[key] = {"r": r, "c": c}
                    if on_change is not None:
                        on_change()

        st.caption("● 흑(플레이어)  ·  ○ 백(AI)  ·  · 빈칸")

    return render_board
