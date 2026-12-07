"""A window per player that explains how his xP came about, step by step."""

import pandas as pd
import streamlit as st

from fpl import ui
from fpl.explain import PARTS, Explanation, explain
from fpl.fixtures import upcoming_events
from fpl.model import DEFCON_THRESHOLD, SAVES_PER_POINT, Scoring, Settings, availability

HORIZON = 5
PCT = st.column_config.NumberColumn(format="%.0f%%")
PCT_BAR = st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100)
POSITION_NAME = {"GKP": "keeper", "DEF": "verdediger", "MID": "middenvelder", "FWD": "spits"}


def _explanation(player_id: int) -> Explanation | None:
    boot, fix = ui.general()
    events = upcoming_events(boot.data, HORIZON)
    if not events:
        return None
    lives, _ = st.session_state["lives"]
    history, model = ui.season_fit(boot.data, fix.data, lives, ui.data_version(boot, fix), events[0])
    predicted = ui.matches_for(boot, fix, HORIZON)
    return explain(model, history, predicted, availability(boot.data, events), boot.data, player_id)


def _num(value: float, digits: int = 2) -> str:
    """A number with a decimal comma, as in Dutch."""
    return f"{value:.{digits}f}".replace(".", ",")


def _pct(value: float) -> str:
    return f"{value:.0%}"


def _overview(ex: Explanation, scoring: Scoring) -> None:
    st.markdown(
        "De xP is de optelsom van negen onderdelen. Voor elke wedstrijd rekent het model uit hoeveel punten "
        "hij gemiddeld met elk onderdeel haalt. In de andere tabbladen zie je hoe elk onderdeel tot stand komt."
    )
    m = ex.matches
    if m.empty:
        st.info("Hij heeft geen wedstrijden in de komende gameweeks.")
        return
    used = [p for p in PARTS if m[p].abs().sum() > 0.005]
    table = m[["gw", "opponent", *used, "xp"]].rename(columns={"gw": "GW", "opponent": "Tegenstander", **PARTS, "xp": "xP"})
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%.2f") for c in [*map(PARTS.get, used), "xP"]})

    chart = m.assign(label=[f"GW{g} {o}" for g, o in zip(m["gw"], m["opponent"])]).set_index("label")[used]
    st.bar_chart(chart.rename(columns=PARTS), horizontal=True, height=60 + 40 * len(chart))

    totals = m[used].sum()
    share = (totals.clip(lower=0) / totals.clip(lower=0).sum()).sort_values(ascending=False)
    top = [f"{PARTS[p].lower()} {_pct(v)}" for p, v in share.head(3).items() if v > 0]
    if top:
        st.caption(f"Over deze {len(m)} wedstrijden komt zijn xP het meest uit: {', '.join(top)}.")
    else:
        st.caption("Hij heeft 0 xP, omdat het model niet verwacht dat hij speelt. Zie het tabblad Minuten.")

    with st.expander("Hoeveel punten levert elk onderdeel op voor deze positie?"):
        pos = ex.position
        lines = [
            f"- **Minuten:** {scoring.short_play} punt als hij speelt, {scoring.long_play} punten bij 60 minuten of meer.",
            f"- **Goal:** {scoring.goals[pos]} punten. **Assist:** {scoring.assists} punten.",
        ]
        if scoring.clean_sheets[pos]:
            lines.append(f"- **De nul:** {scoring.clean_sheets[pos]} punten, alleen bij 60 minuten of meer.")
        if scoring.goals_conceded[pos]:
            lines.append(f"- **Tegengoals:** {scoring.goals_conceded[pos]} punt per twee tegengoals.")
        if pos == "GKP":
            lines.append(f"- **Reddingen:** {scoring.saves} punt per {SAVES_PER_POINT} reddingen.")
        if scoring.defcon[pos]:
            lines.append(f"- **Defensieve acties:** {scoring.defcon[pos]} punten bij {DEFCON_THRESHOLD[pos]} acties in een wedstrijd.")
        lines.append(f"- **Bonus:** 1 tot 3 punten. **Gele kaart:** {scoring.yellow} punt.")
        st.markdown("\n".join(lines))


def _minutes(ex: Explanation, scoring: Scoring) -> None:
    mi = ex.minutes
    st.markdown(
        "Hoeveel hij speelt, bepaalt bijna alles: zonder minuten geen punten. Het model kijkt naar zijn laatste "
        f"{len(ex.recent)} wedstrijden. De laatste wedstrijd telt het zwaarst."
    )
    st.dataframe(ex.recent.assign(Gewicht=ex.recent["Gewicht"] * 100), hide_index=True, width="stretch",
                 column_config={"Minuten": st.column_config.NumberColumn(format="%d"),
                                "Gewicht": PCT_BAR})
    st.markdown(
        f"| | Uit zijn laatste wedstrijden | Correctie | Verwachting |\n|---|---|---|---|\n"
        f"| Minuten | {mi['recent']:.0f} | × {_num(mi['minutes_factor'])} | **{mi['exp_minutes']:.0f}** |\n"
        f"| Kans dat hij speelt | {_pct(mi['p_any_recent'])} | × {_num(mi['p_any_factor'])} | **{_pct(mi['p_any'])}** |\n"
        f"| Kans op 60+ minuten | {_pct(mi['p60_recent'])} | × {_num(mi['p60_factor'])} | **{_pct(mi['p60'])}** |"
    )
    if mi["recent"] == 0 and ex.weighted_minutes > 0:
        st.info(
            "Hij speelde zijn laatste wedstrijden niet. Daarom verwacht het model 0 minuten, ook als hij weer fit "
            "is. Zodra hij weer speelt, stijgt zijn xP vanzelf. Zijn xG, xA en bonus van eerder dit seizoen "
            "bewaart het model wel, zodat je in de andere tabbladen ziet wat hij haalt als hij speelt."
        )
    pts = mi["p_any"] * scoring.short_play + mi["p60"] * (scoring.long_play - scoring.short_play)
    st.markdown(
        f"Punten voor minuten per wedstrijd: {_pct(mi['p_any'])} × {scoring.short_play} + {_pct(mi['p60'])} × "
        f"{scoring.long_play - scoring.short_play} = **{_num(pts)}**. Ook de verwachte goals, assists en bonus "
        f"schalen mee met zijn minuten, dus elke minuut minder raakt alle onderdelen."
    )
    if ex.availability.empty:
        st.success("Geen blessure- of schorsingsnieuws. Hij telt in elke gameweek volledig mee.")
    else:
        st.warning("Door het nieuws telt hij niet in elke gameweek volledig mee:")
        st.dataframe(ex.availability.assign(factor=ex.availability["factor"] * 100)
                     .rename(columns={"gw": "GW", "factor": "Kans dat hij beschikbaar is"}),
                     hide_index=True, column_config={"Kans dat hij beschikbaar is": PCT})
        st.caption(
            "Met een terugkeerdatum in het nieuws telt hij vanaf die datum volledig mee. Bij twijfel (geel) groeit "
            "zijn kans in twee gameweeks naar 100%. Geblesseerd zonder datum: dezelfde kans voor elke gameweek."
        )
    settings = Settings()
    with st.expander("Waarom tellen de laatste wedstrijden zwaarder?"):
        st.markdown(
            f"Een wedstrijd van {_num(settings.minutes_half_life, 0)} wedstrijden geleden telt half zo zwaar als de "
            "laatste. Zo ziet het model snel dat een speler zijn plek kwijt is of juist terug is in de basis. "
            "Het nadeel is dat een keer rust of een vroege wissel zijn verwachting meteen omlaag haalt."
        )
    with st.expander("Waarom wordt het met een factor vermenigvuldigd?"):
        st.markdown(
            "Ook een vaste basisspeler mist soms een wedstrijd zonder dat het in het nieuws staat. Denk aan een "
            "kleine blessure, rust of een vroege wissel. In het seizoen 2025/26 speelden spelers die steeds 90 "
            "minuten maakten, in de wedstrijd daarna gemiddeld 83 minuten. Daarom vermenigvuldigt het model de "
            f"minuten met {_num(settings.minutes_factor)}, de kans op 60+ minuten met {_num(settings.p60_factor)} "
            f"en de kans dat hij speelt met {_num(settings.p_any_factor)}. Met deze correctie klopt de xP van "
            "spelers boven de 4 xP: 4,69 voorspeld tegenover 4,67 echt. Zonder correctie was dat 4,66 tegenover 4,35."
        )


def _rate_table(rows: dict[str, "object"]) -> pd.DataFrame:
    return pd.DataFrame([
        {"": label, "Eigen": r.own, "Gemiddelde positie": r.prior, "Eigen telt mee voor": r.own_share * 100,
         "Uitkomst": r.result}
        for label, r in rows.items()
    ])


RATE_CONFIG = {
    "Eigen": st.column_config.NumberColumn(format="%.2f"),
    "Gemiddelde positie": st.column_config.NumberColumn(format="%.2f"),
    "Eigen telt mee voor": PCT,
    "Uitkomst": st.column_config.NumberColumn(format="%.2f"),
}


def _attack(ex: Explanation, scoring: Scoring, player: pd.Series) -> None:
    pos = ex.position
    st.markdown(
        "Het model rekent met zijn xG en xA per 90 minuten, niet met zijn echte goals. Echte goals hangen veel "
        "van toeval af. De xG laat zien hoeveel en hoe goede kansen hij krijgt."
    )
    xg, xa = ex.rates["xg"], ex.rates["xa"]
    st.dataframe(_rate_table({"xG per 90": xg, "xA per 90": xa}), hide_index=True, width="stretch",
                 column_config=RATE_CONFIG)
    st.caption(
        f"Hij heeft {ex.weighted_minutes:.0f} gewogen minuten: recente wedstrijden tellen zwaarder dan oude. Daarom telt zijn eigen xG voor {_pct(xg.own_share)} mee en het gemiddelde van een "
        f"{POSITION_NAME[pos]} voor de rest."
    )
    m = ex.matches
    if not m.empty:
        st.markdown("**Per wedstrijd**")
        table = pd.DataFrame({
            "GW": m["gw"], "Tegenstander": m["opponent"],
            "Verdediging tegenstander": m["opp_defence"], "Thuis of uit": m["venue_factor"],
            "Kansen t.o.v. gemiddeld": m["attack_mult"],
            "Verwachte goals": m["exp_goals"], "Verwachte assists": m["exp_assists"],
            "Punten goals": m["pts_goals"], "Punten assists": m["pts_assists"],
        })
        st.dataframe(table, hide_index=True, width="stretch", column_config={
            c: st.column_config.NumberColumn(format="%.2f") for c in table.columns if c not in ("GW", "Tegenstander")
        })
        st.caption(
            f"Verwachte goals = xG per 90 × verwachte minuten ÷ 90 × kansen t.o.v. gemiddeld. Een goal is voor een "
            f"{POSITION_NAME[pos]} {scoring.goals[pos]} punten waard en een assist {scoring.assists} punten."
        )
    if player.get("set_pieces"):
        note = f"Hij neemt volgens FPL: {player['set_pieces']}."
        if player.get("penalty_order") == 1:
            note += (" De penalty's die hij nam, zitten al in zijn xG. Als hij pas sinds kort de eerste nemer is, "
                     "loopt het model achter en zit zijn echte verwachting hoger.")
        st.info(note)

    with st.expander("Hoe sterk is de verdediging van de tegenstander?"):
        st.markdown(
            "Elke ploeg krijgt een cijfer voor aanval en voor verdediging, uit de xG van dit seizoen. Het model "
            "corrigeert daarbij voor de tegenstanders die een ploeg al had. 1,00 is gemiddeld. Een verdediging van "
            "1,20 geeft 20% meer kansen weg dan gemiddeld. "
            f"Thuis krijgt een ploeg {_num(ex.home_factor)} keer zoveel kansen, uit {_num(1 / ex.home_factor)} keer."
        )
        st.dataframe(_team_table(), hide_index=True, width="stretch", column_config={
            "Aanval": st.column_config.NumberColumn(format="%.2f", help="Hoger is gevaarlijker"),
            "Verdediging": st.column_config.NumberColumn(format="%.2f", help="Hoger geeft meer kansen weg"),
        })
    _weights_expander(ex)
    with st.expander("Waarom wordt zijn eigen xG naar het gemiddelde getrokken?"):
        st.markdown(
            f"Na een paar wedstrijden zegt zijn eigen xG nog weinig: een kans meer of minder maakt dan veel uit. "
            f"Daarom doet het model alsof hij al {xg.prior_minutes:.0f} minuten speelde met het gemiddelde van een "
            f"{POSITION_NAME[pos]}. Na {xg.prior_minutes:.0f} eigen minuten telt zijn eigen xG voor de helft. "
            "Hoe meer hij speelt, hoe meer zijn eigen cijfers tellen."
        )


def _team_table() -> pd.DataFrame:
    boot, fix = ui.general()
    events = upcoming_events(boot.data, HORIZON)
    lives, _ = st.session_state["lives"]
    _, model = ui.season_fit(boot.data, fix.data, lives, ui.data_version(boot, fix), events[0])
    short = {t["id"]: t["short_name"] for t in boot.data["teams"]}
    return pd.DataFrame({
        "Ploeg": [short[t] for t in model.defence],
        "Aanval": [model.attack[t] for t in model.defence],
        "Verdediging": list(model.defence.values()),
    }).sort_values("Verdediging")


def _weights_expander(ex: Explanation) -> None:
    with st.expander("Hoe zwaar tellen oude wedstrijden?"):
        st.markdown(
            f"Na {_num(Settings().half_life, 0)} gameweeks telt een wedstrijd half zo zwaar. Zo past het model zich "
            "aan als een speler een andere rol krijgt of een ploeg een nieuwe trainer, zonder dat een enkele "
            "wedstrijd alles bepaalt. Dit geldt voor de xG, xA, bonus, kaarten en de sterkte van de ploegen."
        )
        st.dataframe(ex.weights.assign(**{"Telt mee voor": ex.weights["Telt mee voor"] * 100}), hide_index=True,
                     column_config={"Telt mee voor": PCT_BAR})


def _clean_sheet(ex: Explanation, scoring: Scoring) -> None:
    pos = ex.position
    if not scoring.clean_sheets[pos] and not scoring.goals_conceded[pos]:
        st.info("Een spits krijgt geen punten voor de nul of voor tegengoals.")
        return
    st.markdown(
        "Of zijn ploeg de nul houdt, hangt af van de aanval van de tegenstander en de verdediging van zijn eigen "
        "ploeg. Het model rekent eerst uit hoeveel goals zijn ploeg naar verwachting tegen krijgt."
    )
    m = ex.matches
    if m.empty:
        return
    table = pd.DataFrame({
        "GW": m["gw"], "Tegenstander": m["opponent"], "Aanval tegenstander": m["opp_attack"],
        "Verwachte tegengoals": m["mu"], "Kans op de nul": m["p_clean_sheet"] * 100, "Kans op 60+ min": m["p60"] * 100,
        "Punten de nul": m["pts_clean_sheet"], "Punten tegengoals": m["pts_conceded"],
    })
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        **{c: st.column_config.NumberColumn(format="%.2f") for c in
           ("Aanval tegenstander", "Verwachte tegengoals", "Punten de nul", "Punten tegengoals")},
        "Kans op de nul": PCT,
        "Kans op 60+ min": PCT,
    })
    st.markdown(
        f"Verwachte tegengoals = {_num(ex.avg_xg)} (gemiddelde xG per ploeg per wedstrijd) × aanval tegenstander × "
        "verdediging eigen ploeg, gecorrigeerd voor thuis of uit. De kans op de nul is e tot de macht min de "
        "verwachte tegengoals, zoals bij een Poisson-verdeling. Hij krijgt die punten alleen als hij 60 minuten "
        f"of meer speelt: punten = kans op de nul × kans op 60+ min × {scoring.clean_sheets[pos]}."
    )
    if scoring.goals_conceded[pos]:
        st.caption(f"Per twee tegengoals krijgt een {POSITION_NAME[pos]} {scoring.goals_conceded[pos]} punt.")
    with st.expander("Hoe sterk is de aanval van de tegenstander?"):
        st.markdown("Hoger dan 1,00 betekent dat een ploeg meer kansen creëert dan gemiddeld.")
        st.dataframe(_team_table().sort_values("Aanval", ascending=False), hide_index=True, width="stretch",
                     column_config={"Aanval": st.column_config.NumberColumn(format="%.2f"),
                                    "Verdediging": st.column_config.NumberColumn(format="%.2f")})


def _bonus(ex: Explanation) -> None:
    b = ex.rates["bonus"]
    st.markdown(
        "Bonuspunten hangen sterk van een paar wedstrijden af. Daarom kijkt het model vooral naar welke bonus "
        "spelers met zijn xG en xA gemiddeld krijgen, en minder naar zijn eigen bonus."
    )
    table = pd.DataFrame([{"": "Bonus per 90", "Eigen": b.own, "Verwacht bij zijn xG en xA": b.prior,
                           "Eigen telt mee voor": b.own_share * 100, "Uitkomst": b.result}])
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        **RATE_CONFIG, "Verwacht bij zijn xG en xA": st.column_config.NumberColumn(format="%.2f")})
    if not ex.matches.empty:
        st.markdown(f"Per wedstrijd: {_num(b.result)} × verwachte minuten ÷ 90 = "
                    f"**{_num(ex.matches['pts_bonus'].iloc[0])}** bonuspunten.")
    with st.expander("Waarom telt zijn eigen bonus zo weinig mee?"):
        st.markdown(
            f"Het model doet alsof hij al {b.prior_minutes:.0f} minuten (twintig wedstrijden) speelde met de bonus "
            "die bij zijn xG en xA past. Pas daarna telt zijn eigen bonus voor de helft. In een test op het seizoen "
            "2025/26 voorspelde het oude model voor de 10% spelers met de meeste bonus 0,56 per wedstrijd, terwijl "
            "het echt 0,46 was. Met deze aanpak is dat 0,47."
        )


def _defcon(ex: Explanation, scoring: Scoring) -> None:
    pos, d = ex.position, ex.defcon
    if not d["threshold"]:
        st.info("Een keeper krijgt geen punten voor defensieve acties.")
        return
    st.markdown(
        f"Een {POSITION_NAME[pos]} krijgt {scoring.defcon[pos]} punten als hij in een wedstrijd "
        f"{d['threshold']} defensieve acties haalt, zoals tackles, onderscheppingen en blokken."
    )
    own = d["hits"] / d["matches"] if d["matches"] else 0.0
    st.markdown(
        f"| | Waarde |\n|---|---|\n"
        f"| Wedstrijden van 60+ minuten (gewogen) | {_num(d['matches'], 1)} |\n"
        f"| Daarvan met {d['threshold']}+ acties | {_num(d['hits'], 1)} ({_pct(own)}) |\n"
        f"| Gemiddelde van een {POSITION_NAME[pos]} | {_pct(d['prior'])} |\n"
        f"| Uitkomst | **{_pct(d['rate'])}** per wedstrijd |"
    )
    st.markdown(
        f"Het model telt {d['prior_matches']:.0f} wedstrijden met het gemiddelde van zijn positie bij zijn eigen "
        f"wedstrijden. Punten per wedstrijd = {_pct(d['rate'])} × kans op 60+ min × {scoring.defcon[pos]}."
    )
    st.caption("Alleen wedstrijden van 60 minuten of meer tellen mee, omdat hij de drempel in een korte invalbeurt bijna nooit haalt.")


def _cards_saves(ex: Explanation, scoring: Scoring, player: pd.Series) -> None:
    y = ex.rates["yellow"]
    st.markdown(
        f"Gele kaarten per 90 minuten: eigen {_num(y.own)}, gemiddelde positie {_num(y.prior)}, uitkomst "
        f"**{_num(y.result)}**. Per wedstrijd kost dat {_num(-ex.matches['pts_cards'].iloc[0]) if not ex.matches.empty else '0'} punt. "
        "Rode kaarten neemt het model niet mee: die zijn zo zeldzaam dat ze minder dan 0,03 punt per wedstrijd schelen."
    )
    cards = int(player.get("yellow_cards") or 0)
    if pd.notna(player.get("ban_risk")):
        st.warning(
            f"Hij staat op {cards} gele kaarten. De kans dat hij een schorsing oploopt, is {_pct(player['ban_risk'])}. "
            "Die kans zit niet in de xP: als hij geschorst is, vangt je bank het meeste op."
        )
    else:
        st.caption(f"Hij staat op {cards} gele kaarten.")
    if ex.position == "GKP":
        s = ex.rates["saves"]
        st.markdown(
            f"**Reddingen.** Reddingen per 90: eigen {_num(s.own)}, gemiddelde keeper {_num(s.prior)}, uitkomst "
            f"**{_num(s.result)}**. Tegen een sterke aanval krijgt hij meer schoten en dus meer reddingen. Per "
            f"{SAVES_PER_POINT} reddingen krijgt hij {scoring.saves} punt."
        )
        if not ex.matches.empty:
            st.dataframe(pd.DataFrame({"GW": ex.matches["gw"], "Tegenstander": ex.matches["opponent"],
                                       "Punten reddingen": ex.matches["pts_saves"]}),
                         hide_index=True, column_config={"Punten reddingen": st.column_config.NumberColumn(format="%.2f")})


@st.dialog("Hoe komt deze xP tot stand?", width="large")
def show_player(player_id: int) -> None:
    boot, fix = ui.general()
    players = ui.players_for(boot, fix, HORIZON).set_index("id")
    if player_id not in players.index:
        st.error("Deze speler staat niet in de data.")
        return
    p = players.loc[player_id]
    scoring = Scoring.from_bootstrap(boot.data)

    st.markdown(f"### {p['full_name']}")
    st.caption(f"{p['team']} · {POSITION_NAME[p['position']]} · £{p['price']:.1f}m · {p['next_fixtures']}")
    if p["status"] != "Beschikbaar" or p["news"]:
        st.warning(f"{p['status']}. {p['news']}".strip())
    gws = upcoming_events(boot.data, HORIZON)
    c1, c2, c3 = st.columns(3)
    c1.metric(f"xP GW{gws[0]}" if gws else "xP", _num(p["xp_next"], 1))
    c2.metric(f"xP {HORIZON} GW", _num(p["xp_total"], 1))

    ex = _explanation(player_id)
    if ex is None:
        st.info("Het model heeft nog geen wedstrijden van hem gezien, dus zijn xP is 0.")
        return
    c3.metric("Verwachte minuten", f"{ex.minutes['exp_minutes']:.0f}")

    tabs = st.tabs(["Overzicht", "Minuten", "Goals en assists", "De nul", "Bonus", "Def. acties",
                    "Reddingen en kaarten" if ex.position == "GKP" else "Kaarten"])
    with tabs[0]:
        _overview(ex, scoring)
    with tabs[1]:
        _minutes(ex, scoring)
    with tabs[2]:
        _attack(ex, scoring, p)
    with tabs[3]:
        _clean_sheet(ex, scoring)
    with tabs[4]:
        _bonus(ex)
    with tabs[5]:
        _defcon(ex, scoring)
    with tabs[6]:
        _cards_saves(ex, scoring, p)


def player_table(frame: pd.DataFrame, key: str, column_order: list[str], column_config: dict, **kwargs) -> None:
    """A player table with a button per row that opens the explanation of his xP."""
    data = frame.reset_index(drop=True).assign(explain=":material/info: Uitleg")
    config = {**column_config, "explain": st.column_config.ButtonColumn(
        "", type="tertiary", key=key, help="Hoe komt zijn xP tot stand?")}
    st.dataframe(data, column_order=["explain", *column_order], column_config=config, hide_index=True,
                 width="stretch", **kwargs)
    click = st.session_state.get(key)
    if click:
        show_player(int(data.at[click.row, "id"]))
