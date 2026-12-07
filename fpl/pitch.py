"""Your team on a pitch: a card per player, and a click opens the explanation of his xP."""

import pandas as pd
import streamlit as st

SHIRT_URL = "https://fantasy.premierleague.com/dist/img/shirts/standard/shirt_{code}{keeper}-110.webp"
ROWS = ["GKP", "DEF", "MID", "FWD"]

_HTML = '<div class="pitch-wrap"><div class="bar"></div><div class="stats"></div><div class="pitch"></div><div class="bench"></div></div>'

_CSS = """
.pitch-wrap { font-family: var(--st-font); max-width: 760px; margin: 0 auto; color: #1d1d1f; }
.bar { background: linear-gradient(90deg, #5fd4f4, #6aa8ff); color: #2b0d61; font-weight: 700; text-align: center;
       padding: 10px; border-radius: 10px 10px 0 0; letter-spacing: .06em; }
.stats { display: grid; grid-template-columns: repeat(var(--n), 1fr); background: #fff; border: 1px solid #e6e6e6;
         border-top: none; }
.stat { text-align: center; padding: 8px 4px; border-right: 1px solid #eee; }
.stat:last-child { border-right: none; }
.stat .label { font-size: 13px; color: #555; }
.stat .value { font-size: 22px; font-weight: 700; color: #1d1d1f; }
.pitch { background: repeating-linear-gradient(180deg, #3fae49 0 44px, #44b74e 44px 88px); padding: 14px 4px 10px;
         border-radius: 0 0 10px 10px; position: relative; }
.pitch::before { content: ""; position: absolute; left: 22%; right: 22%; top: 0; height: 60px;
                 border: 2px solid rgba(255,255,255,.6); border-top: none; }
.row { display: flex; justify-content: center; gap: 6px; margin: 6px 0 14px; position: relative; }
.bench { background: #9fd7a3; border-radius: 10px; margin-top: 8px; padding: 6px 4px 10px; }
.bench .title { text-align: center; font-size: 12px; font-weight: 700; color: #1f5b25; margin-bottom: 2px; }
.bench .row { margin: 4px 0 0; }
.card { width: clamp(62px, 18%, 112px); background: rgba(255,255,255,.18); border-radius: 8px; cursor: pointer;
        position: relative; text-align: center; transition: transform .08s; }
.card:hover { transform: translateY(-2px); background: rgba(255,255,255,.32); }
.card img { width: 58%; margin-top: 6px; display: block; margin-left: auto; margin-right: auto; }
.name { background: #fff; font-weight: 700; font-size: clamp(10px, 2.2vw, 14px); padding: 3px 2px; margin-top: 4px;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis; border-radius: 4px 4px 0 0; }
.fix { background: #ece8f3; color: #37003c; font-size: clamp(9px, 2vw, 12px); padding: 2px; }
.xp { background: #37003c; color: #fff; font-size: clamp(10px, 2.1vw, 13px); font-weight: 700; padding: 2px;
      border-radius: 0 0 6px 6px; }
.badges { position: absolute; top: 3px; left: 3px; display: flex; flex-direction: column; gap: 2px; }
.badge { font-size: 10px; line-height: 16px; min-width: 16px; height: 16px; border-radius: 8px; font-weight: 700;
         color: #fff; padding: 0 3px; }
.cap { position: absolute; top: 3px; right: 3px; background: #000; color: #fff; width: 18px; height: 18px;
       border-radius: 9px; font-size: 11px; line-height: 18px; font-weight: 700; }
.b-injury { background: #e8a400; } .b-out { background: #d1213d; } .b-card { background: #f5c400; color: #000; }
.b-pen { background: #2b6cff; }
.legend { font-size: 11px; color: #555; text-align: center; margin-top: 6px; }
"""

_JS = """
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  const root = parentElement.querySelector(".pitch-wrap");
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  root.querySelector(".bar").textContent = data.title;
  const stats = root.querySelector(".stats");
  stats.style.setProperty("--n", data.stats.length);
  stats.innerHTML = data.stats.map((s) =>
    `<div class="stat"><div class="label">${esc(s.label)}</div><div class="value">${esc(s.value)}</div></div>`).join("");

  const card = (p) => {
    const badges = (p.badges || []).map((b) => `<span class="badge b-${b.kind}" title="${esc(b.title)}">${esc(b.text)}</span>`).join("");
    const cap = p.captain ? `<span class="cap">${esc(p.captain)}</span>` : "";
    return `<div class="card" data-id="${p.id}" title="Klik voor de uitleg van zijn xP">
      <div class="badges">${badges}</div>${cap}
      <img src="${esc(p.shirt)}" alt="" onerror="this.style.visibility='hidden'">
      <div class="name">${esc(p.name)}</div><div class="fix">${esc(p.fixture)}</div><div class="xp">${esc(p.xp)}</div></div>`;
  };
  root.querySelector(".pitch").innerHTML = data.rows.map((r) => `<div class="row">${r.map(card).join("")}</div>`).join("");
  root.querySelector(".bench").innerHTML = data.bench.length
    ? `<div class="title">BANK</div><div class="row">${data.bench.map(card).join("")}</div>` +
      `<div class="legend">${esc(data.legend)}</div>`
    : "";

  const onClick = (e) => {
    const el = e.target.closest(".card");
    if (el) setTriggerValue("player", Number(el.dataset.id));
  };
  root.addEventListener("click", onClick);
  return () => root.removeEventListener("click", onClick);
}
"""

_component = st.components.v2.component("fpl_pitch", html=_HTML, css=_CSS, js=_JS)


def _badges(p: pd.Series) -> list[dict]:
    badges = []
    chance = p.get("chance")
    if p["status"] != "Beschikbaar":
        kind = "out" if (pd.isna(chance) or chance == 0) else "injury"
        text = "!" if kind == "out" else f"{int(chance)}"
        badges.append({"kind": kind, "text": text, "title": f"{p['status']}. {p['news']}".strip()})
    if p.get("cards_needed") == 1:
        badges.append({"kind": "card", "text": str(int(p["yellow_cards"])), "title": "Nog een gele kaart en hij is een wedstrijd geschorst"})
    if p.get("penalty_order") == 1:
        badges.append({"kind": "pen", "text": "P", "title": "Eerste penaltynemer"})
    return badges


def _card(p: pd.Series, codes: dict[int, int], xp_column: str, captain: int | None, vice: int | None) -> dict:
    keeper = "_1" if p["position"] == "GKP" else ""
    return {
        "id": int(p["id"]),
        "name": p["name"],
        "fixture": (p["next_fixtures"] or "-").split(", ")[0],
        "xp": f"{p[xp_column]:.1f}",
        "shirt": SHIRT_URL.format(code=codes.get(int(p["team_id"]), 0), keeper=keeper),
        "captain": "C" if p["id"] == captain else "V" if p["id"] == vice else "",
        "badges": _badges(p),
    }


def pitch(bootstrap: dict, players: pd.DataFrame, starters: list[int], bench: list[int], captain: int | None,
          vice: int | None, title: str, stats: list[tuple[str, str]], key: str, xp_column: str = "xp_next") -> int | None:
    """Draw the team and return the id of the player that was clicked, or None."""
    codes = {t["id"]: t["code"] for t in bootstrap["teams"]}
    by_id = players.set_index("id", drop=False)
    rows = [
        [_card(by_id.loc[i], codes, xp_column, captain, vice) for i in starters if by_id.at[i, "position"] == pos]
        for pos in ROWS
    ]
    data = {
        "title": title,
        "stats": [{"label": label, "value": value} for label, value in stats],
        "rows": rows,
        "bench": [_card(by_id.loc[i], codes, xp_column, captain, vice) for i in bench],
        "legend": "Klik op een speler voor de uitleg van zijn xP. Rood of oranje: blessure of twijfel. "
                  "Geel 4: nog een gele kaart tot een schorsing. P: eerste penaltynemer.",
    }
    result = _component(data=data, key=key, on_player_change=lambda: None)
    return result.player
