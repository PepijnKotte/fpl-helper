import pandas as pd

from fpl import team as t


def test_selling_price_keeps_half_of_a_rise_rounded_down():
    assert t.selling_price(50, 53) == 51
    assert t.selling_price(50, 51) == 50
    assert t.selling_price(50, 52) == 51


def test_selling_price_takes_the_full_drop():
    assert t.selling_price(50, 48) == 48
    assert t.selling_price(50, 50) == 50


def test_purchase_price_uses_last_transfer_in_and_skips_free_hit():
    transfers = [
        {"element_in": 1, "element_in_cost": 60, "event": 3, "time": "2026-08-30T10:00:00Z"},
        {"element_in": 1, "element_in_cost": 65, "event": 8, "time": "2026-10-10T10:00:00Z"},
        {"element_in": 2, "element_in_cost": 90, "event": 10, "time": "2026-11-01T10:00:00Z"},
    ]
    prices = t.purchase_prices([1, 2, 3], transfers, freehit_events={10}, start_prices={1: 55, 2: 80, 3: 45})
    assert prices == {1: 65, 2: 80, 3: 45}


def _history(*transfers_per_event):
    return [{"event": i + 1, "event_transfers": n} for i, n in enumerate(transfers_per_event)]


def test_free_transfers_roll_over_up_to_five():
    assert t.free_transfers(_history(0), []) == 1
    assert t.free_transfers(_history(0, 0), []) == 2
    assert t.free_transfers(_history(0, 0, 0, 0, 0, 0, 0, 0), []) == 5


def test_free_transfers_are_used_and_hits_do_not_go_below_zero():
    assert t.free_transfers(_history(0, 0, 1), []) == 2  # 2 saved, 1 used, +1
    assert t.free_transfers(_history(0, 0, 4), []) == 1  # hits taken, back to 1


def test_wildcard_keeps_saved_transfers():
    chips = [{"name": "wildcard", "event": 3}]
    assert t.free_transfers(_history(0, 0, 10), chips) == 3


def test_chip_status_per_half_season():
    chips = [
        {"id": 1, "name": "wildcard", "start_event": 2, "stop_event": 19},
        {"id": 2, "name": "wildcard", "start_event": 20, "stop_event": 38},
        {"id": 3, "name": "bboost", "start_event": 1, "stop_event": 19},
    ]
    status = t.chip_status(chips, [{"name": "wildcard", "event": 5}], next_event=13)
    assert [(s.label, s.status, s.available) for s in status] == [
        ("Bench Boost", "Beschikbaar", True),
        ("Wildcard", "Gebruikt in GW5", False),
        ("Wildcard", "Vanaf GW20", False),
    ]


def test_replacement_respects_budget_position_and_club_limit():
    players = pd.DataFrame(
        [
            {"id": 1, "element_type": 3, "team_id": 1, "now_cost": 80, "ep_next": 5.0, "form": 5.0},
            {"id": 2, "element_type": 3, "team_id": 1, "now_cost": 60, "ep_next": 4.0, "form": 4.0},
            {"id": 3, "element_type": 3, "team_id": 1, "now_cost": 60, "ep_next": 4.0, "form": 4.0},
            {"id": 4, "element_type": 3, "team_id": 2, "now_cost": 70, "ep_next": 6.0, "form": 6.0},
            {"id": 5, "element_type": 3, "team_id": 3, "now_cost": 71, "ep_next": 9.0, "form": 9.0},
            {"id": 6, "element_type": 2, "team_id": 4, "now_cost": 40, "ep_next": 9.0, "form": 9.0},
            {"id": 7, "element_type": 3, "team_id": 1, "now_cost": 50, "ep_next": 9.0, "form": 9.0},
            {"id": 8, "element_type": 3, "team_id": 5, "now_cost": 60, "ep_next": 1.0, "form": 1.0},
        ]
    )
    squad = pd.DataFrame(
        [
            {"id": 1, "element_type": 3, "team_id": 1, "sell_cost": 65},
            {"id": 2, "element_type": 3, "team_id": 1, "sell_cost": 60},
            {"id": 3, "element_type": 3, "team_id": 1, "sell_cost": 60},
            {"id": 8, "element_type": 3, "team_id": 5, "sell_cost": 60},
        ]
    )
    # Selling player 8 with 1.0 in the bank gives a budget of exactly 7.0.
    result = t.replacement_candidates(players, squad, out_id=8, bank=10)
    # 4 fits exactly, 5 is 0.1 too expensive, 6 is a defender, 7 is a fourth player of club 1.
    assert result["id"].tolist() == [4]
