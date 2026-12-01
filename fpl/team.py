"""Your own FPL team: squad, selling prices, free transfers and chips.

The public API only shows a team as it was at the last deadline. Transfers made
after that become visible after the next deadline.
"""

from dataclasses import dataclass

import pandas as pd

CHIP_LABELS = {
    "wildcard": "Wildcard",
    "freehit": "Free Hit",
    "bboost": "Bench Boost",
    "3xc": "Triple Captain",
}
MAX_FREE_TRANSFERS = 5
MAX_PER_CLUB = 3


def selling_price(purchase: int, now: int) -> int:
    """FPL selling price in tenths: you keep half of a price rise, rounded down, and all of a drop."""
    if now <= purchase:
        return now
    return purchase + (now - purchase) // 2


def purchase_prices(
    squad_ids: list[int],
    transfers: list[dict],
    freehit_events: set[int],
    start_prices: dict[int, int],
) -> dict[int, int]:
    """Purchase price per squad player, in tenths.

    The last transfer in of a player counts. Transfers in a Free Hit gameweek are
    skipped because the squad reverts afterwards. A player who never came in by
    transfer has been in the squad from the start and costs his start price.
    """
    latest: dict[int, tuple[str, int]] = {}
    for t in transfers:
        if t["event"] in freehit_events:
            continue
        element = t["element_in"]
        if element not in latest or t["time"] > latest[element][0]:
            latest[element] = (t["time"], t["element_in_cost"])
    return {pid: latest[pid][1] if pid in latest else start_prices[pid] for pid in squad_ids}


def free_transfers(history_rows: list[dict], chips_used: list[dict], max_ft: int = MAX_FREE_TRANSFERS) -> int:
    """Estimate the free transfers for the gameweek after the last row in the history.

    You get one free transfer after your first gameweek and one more every
    gameweek, up to max_ft. A Wildcard or Free Hit keeps your saved transfers.
    Extra transfers that FPL hands out once (like the top-up in 2025/26) are not
    in the public data, so this is an estimate.
    """
    rows = sorted(history_rows, key=lambda r: r["event"])
    if not rows:
        return 1
    keep_events = {c["event"] for c in chips_used if c["name"] in ("wildcard", "freehit")}
    ft = 1
    for row in rows[1:]:
        after = ft if row["event"] in keep_events else max(ft - row["event_transfers"], 0)
        ft = min(after + 1, max_ft)
    return ft


@dataclass(frozen=True)
class ChipStatus:
    label: str
    window: str
    status: str
    available: bool


def chip_status(chips: list[dict], chips_used: list[dict], next_event: int | None) -> list[ChipStatus]:
    result = []
    for chip in sorted(chips, key=lambda c: (c["start_event"], c["id"])):
        start, stop = chip["start_event"], chip["stop_event"]
        used = next((u for u in chips_used if u["name"] == chip["name"] and start <= u["event"] <= stop), None)
        if used:
            status, available = f"Gebruikt in GW{used['event']}", False
        elif next_event is None or next_event > stop:
            status, available = "Verlopen", False
        elif next_event < start:
            status, available = f"Vanaf GW{start}", False
        else:
            status, available = "Beschikbaar", True
        label = CHIP_LABELS.get(chip["name"], chip["name"])
        result.append(ChipStatus(label, f"GW{start}-{stop}", status, available))
    return result


def squad_frame(picks: list[dict], players: pd.DataFrame, purchase: dict[int, int]) -> pd.DataFrame:
    """Your fifteen players in pick order, with purchase and selling price."""
    by_id = players.set_index("id")
    rows = []
    for pick in sorted(picks, key=lambda p: p["position"]):
        pid = pick["element"]
        player = by_id.loc[pid]
        role = "C" if pick["is_captain"] else "VC" if pick["is_vice_captain"] else ""
        rows.append(
            {
                "id": pid,
                "slot": pick["position"],
                "bench": pick["position"] > 11,
                "role": role,
                "purchase_price": purchase[pid] / 10,
                "sell_cost": (sell := selling_price(purchase[pid], int(player["now_cost"]))),
                "sell_price": sell / 10,
                **player.to_dict(),
            }
        )
    return pd.DataFrame(rows)


def replacement_candidates(players: pd.DataFrame, squad: pd.DataFrame, out_id: int, bank: int) -> pd.DataFrame:
    """Players who can replace out_id: same position, affordable and within the club limit.

    Prices are compared in tenths (FPL's own unit) to avoid rounding errors.
    """
    out = squad.set_index("id").loc[out_id]
    budget = bank + int(out["sell_cost"])
    remaining = squad[squad["id"] != out_id]
    club_count = remaining["team_id"].value_counts()
    full_clubs = set(club_count[club_count >= MAX_PER_CLUB].index)

    candidates = players[
        (players["element_type"] == out["element_type"])
        & (players["now_cost"] <= budget)
        & (~players["id"].isin(squad["id"]))
        & (~players["team_id"].isin(full_clubs))
    ]
    order = ["xp_total", "form"] if "xp_total" in candidates else ["ep_next", "form"]
    return candidates.sort_values(order, ascending=False)


@dataclass(frozen=True)
class MyTeam:
    entry: dict
    history: dict
    squad: pd.DataFrame
    bank: int  # tenths
    free_transfers: int
    current: int
    freehit_played: bool


def build_my_team(entry: dict, history: dict, transfers: list[dict], picks: dict, base: dict,
                  players: pd.DataFrame, current: int) -> MyTeam:
    """Combine the raw FPL responses into one object. base are the picks the squad goes back to."""
    freehit_events = {c["event"] for c in history["chips"] if c["name"] == "freehit"}
    squad_ids = [p["element"] for p in base["picks"]]
    start_prices = players.set_index("id").eval("now_cost - cost_change_start").to_dict()
    purchase = purchase_prices(squad_ids, transfers, freehit_events, start_prices)
    return MyTeam(
        entry=entry,
        history=history,
        squad=squad_frame(base["picks"], players, purchase),
        bank=base["entry_history"]["bank"],
        free_transfers=free_transfers(history["current"], history["chips"]),
        current=current,
        freehit_played=picks.get("active_chip") == "freehit",
    )
