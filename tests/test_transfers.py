import pandas as pd
import pytest

from fpl import transfers as tr

GWS = [14, 15]
TYPES = {"GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}


def _player(pid, position, team_id, cost, xp):
    return {"id": pid, "name": f"P{pid}", "position": position, "element_type": TYPES[position],
            "team_id": team_id, "now_cost": cost, **{f"xp_{gw}": xp for gw in GWS}}


def _setup(extra=()):
    """A squad of fifteen players from different clubs, all costing 5.0 and scoring 2 xP per gameweek."""
    squad_rows, pid = [], 1
    for position, count in tr.SQUAD_COUNTS.items():
        for _ in range(count):
            squad_rows.append(_player(pid, position, pid, 50, 2.0))
            pid += 1
    players = pd.DataFrame(squad_rows + list(extra))
    squad = pd.DataFrame({"id": [r["id"] for r in squad_rows], "sell_cost": 50})
    return players, squad


def test_no_transfer_keeps_the_squad():
    players, squad = _setup()
    option = tr.solve(players, squad, bank=0, gws=GWS, n=0)
    assert option.in_ids == () and option.out_ids == ()
    # Eleven starters at 2 xP plus a captain at 2 xP, for two gameweeks.
    assert option.xp == pytest.approx((11 * 2 + 2) * 2)


def test_buys_the_affordable_upgrade_and_not_the_expensive_one():
    star = _player(100, "MID", 16, 50, 10.0)
    too_expensive = _player(101, "FWD", 17, 200, 20.0)
    players, squad = _setup([star, too_expensive])
    option = tr.solve(players, squad, bank=0, gws=GWS, n=1)
    assert option.in_ids == (100,)
    assert players.set_index("id").at[option.out_ids[0], "position"] == "MID"
    assert option.bank_after == 0


def test_respects_the_club_limit():
    players, squad = _setup([_player(100, "MID", 16, 50, 10.0)])
    # Three squad midfielders (ids 8, 9, 10) already play for club 16.
    players.loc[players["id"].isin([8, 9, 10]), "team_id"] = 16
    option = tr.solve(players, squad, bank=0, gws=GWS, n=1)
    assert option.in_ids == (100,)
    assert set(option.out_ids) <= {8, 9, 10}


def test_no_option_when_the_club_limit_blocks_every_swap():
    players, squad = _setup([_player(100, "MID", 16, 50, 10.0)])
    # Three defenders play for club 16, so buying the midfielder means selling a defender: not possible.
    players.loc[players["id"].isin([3, 4, 5]), "team_id"] = 16
    option = tr.solve(players, squad, bank=0, gws=GWS, n=1, exclude_in=set(players["id"]) - {100})
    assert option is None


def test_keep_and_exclude():
    players, squad = _setup([_player(100, "MID", 16, 50, 10.0), _player(102, "MID", 18, 50, 9.0)])
    option = tr.solve(players, squad, bank=0, gws=GWS, n=1, exclude_in={100})
    assert option.in_ids == (102,)
    # With all five midfielders kept, neither new midfielder can come in.
    mids = {8, 9, 10, 11, 12}
    assert tr.solve(players, squad, bank=0, gws=GWS, n=1, keep=mids) is None


def test_advise_applies_hit_and_value_of_saving():
    players, squad = _setup([_player(100, "MID", 16, 50, 10.0), _player(102, "MID", 18, 50, 2.5)])
    options = {o.n_transfers: o for o in tr.advise(players, squad, bank=0, free_transfers=1, gws=GWS)}
    assert options[2].hit == tr.HIT
    assert options[1].hit == 0
    # The second transfer only adds 0.5 xP per gameweek, not worth a -4 hit.
    assert options[1].score > options[2].score
    # With one free transfer, using it costs nothing extra next week (you get one back).
    assert options[1].score == pytest.approx(options[1].gain - tr.FT_VALUE)


def test_advise_saves_when_gain_is_small():
    players, squad = _setup([_player(100, "MID", 16, 50, 2.3)])
    best = tr.advise(players, squad, bank=0, free_transfers=1, gws=GWS)[0]
    assert best.n_transfers == 0


def test_next_free_transfers():
    assert tr.next_free_transfers(1, 0) == 2
    assert tr.next_free_transfers(5, 0) == 5
    assert tr.next_free_transfers(2, 3) == 1


def test_must_in_brings_in_a_player_who_is_not_the_best_buy():
    players, squad = _setup([_player(100, "MID", 16, 50, 10.0), _player(101, "FWD", 17, 50, 3.0)])
    option = tr.solve(players, squad, bank=0, gws=GWS, n=1, must_in={101})
    assert option.in_ids == (101,)
    assert players.set_index("id").at[option.out_ids[0], "position"] == "FWD"


def test_bring_in_funds_an_expensive_player_with_a_second_transfer():
    # The target costs 7.0 and the bank is empty: selling a 5.0 player is not enough,
    # so he only comes in when a second transfer frees up 2.0 by buying a cheap player.
    target = _player(100, "FWD", 16, 70, 8.0)
    cheap = _player(101, "DEF", 17, 30, 2.0)
    players, squad = _setup([target, cheap])
    options = [b.option for b in tr.bring_in(players, squad, bank=0, free_transfers=2, gws=GWS, target=100)]
    assert [o.n_transfers for o in options] == [2]
    assert set(options[0].in_ids) == {100, 101}
    assert options[0].hit == 0


def test_bring_in_counts_the_hit():
    players, squad = _setup([_player(100, "MID", 16, 50, 10.0), _player(101, "FWD", 17, 50, 3.0)])
    found = {b.option.n_transfers: b for b in tr.bring_in(players, squad, bank=0, free_transfers=1, gws=GWS, target=101)}
    assert found[1].option.hit == 0
    assert found[2].option.hit == tr.HIT
    assert set(found[2].option.in_ids) == {100, 101}
    # 101 replaces a 2 xP starter and becomes captain: +1 as starter and +1 as captain, for two gameweeks.
    assert found[1].option.gain == pytest.approx(4.0)
    # With one transfer, buying 100 (10 xP) instead of 101 (3 xP) gives 7 xP more per gameweek as captain.
    assert found[1].xp_without - found[1].option.xp == pytest.approx(2 * (8 + 8) - 4.0)
