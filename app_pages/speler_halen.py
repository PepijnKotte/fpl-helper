import pandas as pd
import streamlit as st

from fpl import transfers as tr
from fpl import ui
from fpl.fixtures import upcoming_events

MAX_AHEAD = 8

boot, fix = ui.general()
bootstrap = boot.data

st.title("Speler halen")
st.caption(
    "Zoek een speler en kies vanaf welke gameweek je hem wil hebben. De tool zoekt de transfers waarmee je hem "
    "binnenhaalt en je team in die gameweeks de meeste verwachte punten haalt. Soms is dat een directe wissel, "
    "soms een extra transfer om geld vrij te maken of een betere speler terug te halen."
)

upcoming = upcoming_events(bootstrap, 38)
if not upcoming:
    st.info("Er zijn geen gameweeks meer dit seizoen.")
    st.stop()

c1, c2 = st.columns(2)
start_gw = c1.selectbox("Vanaf gameweek", upcoming[:MAX_AHEAD], format_func=lambda gw: f"GW{gw}")
horizon = c2.slider("Aantal gameweeks meetellen", 1, 8, 5)
gws = [gw for gw in upcoming if start_gw <= gw < start_gw + horizon]
offset = upcoming.index(start_gw)
players = ui.players_for(boot, fix, offset + len(gws))
team = ui.require_team(bootstrap, players)
by_id = players.set_index("id")
names = by_id["name"].to_dict()
squad_ids = set(team.squad["id"])

# Sorted on ownership, not on xP: the xP changes with the gameweeks and a new order would clear the choice.
candidates = players[~players["id"].isin(squad_ids)].sort_values(["selected", "id"], ascending=[False, True])
target = st.selectbox(
    "Speler",
    candidates["id"].tolist(),
    key="bring_in_target",
    index=None,
    placeholder="Typ een naam",
    format_func=lambda pid: f"{names[pid]} ({by_id.at[pid, 'team']}, {by_id.at[pid, 'position']}, "
    f"£{by_id.at[pid, 'price']:.1f}m)",
)

c3, c4 = st.columns(2)
default_ft = team.free_transfers
for _ in range(offset):  # saving a transfer every week until the chosen gameweek
    default_ft = tr.next_free_transfers(default_ft, 0)
free_transfers = c3.number_input(
    f"Vrije transfers in GW{start_gw}",
    min_value=0,
    max_value=tr.MAX_FREE_TRANSFERS,
    value=default_ft,
    help="Voor de volgende gameweek schat de tool dit aantal. Voor een latere gameweek gaat hij ervan uit dat je "
    "tot dan elke week je transfer bewaart. Pas het aan als je meer of minder hebt.",
)
max_hits = c4.number_input(
    "Maximaal aantal hits", min_value=0, max_value=3, value=1,
    help="Hoeveel transfers boven je vrije transfers de tool mag proberen, elk voor -4.",
)
keep = st.multiselect(
    "Niet verkopen", sorted(squad_ids, key=lambda p: names[p]), format_func=names.get, placeholder="Geen",
)

if target is None:
    st.stop()

found = ui.bring_in_for(boot, fix, players, team, free_transfers, gws, target, max_hits, keep)
target_name = names[target]
if not found:
    st.error(
        f"Met {free_transfers + max_hits} transfers krijg je {target_name} niet in je team. Misschien is hij te duur "
        "of heb je al drie spelers van zijn club. Probeer meer hits of minder spelers vast te zetten."
    )
    st.stop()

gw_label = f"GW{gws[0]}" if len(gws) == 1 else f"GW{gws[0]}-{gws[-1]}"
n_gws = len(gws)
best = found[0].option
roll_xp = best.xp - best.gain - best.hit


def describe(option: tr.Option) -> str:
    outs = sorted(option.out_ids, key=lambda p: by_id.at[p, "element_type"])
    ins = sorted(option.in_ids, key=lambda p: by_id.at[p, "element_type"])
    return ", ".join(f"{names[o]} → {names[i]}" for o, i in zip(outs, ins))


hit_text = f", met een hit van -{best.hit}" if best.hit else ""
per_gw_before, per_gw_after = roll_xp / n_gws, (best.xp - best.hit) / n_gws
message = (
    f"**{describe(best)}**{hit_text}. Je team haalt dan gemiddeld {per_gw_after:.1f} in plaats van "
    f"{per_gw_before:.1f} punten per gameweek in {gw_label}, de hit al afgetrokken. "
    f"Daarna staat er £{best.bank_after / 10:.1f}m in de bank."
)
cost = found[0].xp_without - best.xp
if cost > 0.05:
    message += (
        f" Met {best.n_transfers} transfers zonder {target_name} haal je {cost:.1f} punten meer in {gw_label}. "
        f"Dat is wat het je kost om voor hem te kiezen."
    )
else:
    message += f" Met {best.n_transfers} transfers is er geen betere keuze dan {target_name}."
if best.gain > 0:
    st.success(message)
else:
    st.warning(message + f" {target_name} halen kost je punten ten opzichte van niets doen.")

st.markdown("#### Alle opties")
st.caption(
    f"Per aantal transfers de beste manier om {target_name} te halen voor {gw_label}. Winst is de verwachte score "
    f"van je beste elf plus de captain ten opzichte van niets doen, min de hit. De score telt ook mee wat je "
    f"verliest aan vrije transfers voor de week erna: een bewaarde transfer is {tr.FT_VALUE} punt waard. "
    f"Zonder hem is wat dezelfde transfers opleveren als je {target_name} niet koopt."
)
rows = [
    {
        "Transfers": o.n_transfers,
        "Wissels": describe(o),
        "xP per GW": (o.xp - o.hit) / n_gws,
        "Hit": -o.hit if o.hit else 0,
        "Winst": o.gain,
        "Score": o.score,
        "Zonder hem": b.xp_without - o.xp,
        "Bank na": o.bank_after / 10,
    }
    for b in sorted(found, key=lambda b: b.option.n_transfers)
    for o in [b.option]
]
st.dataframe(
    pd.DataFrame(rows),
    column_config={
        "Wissels": st.column_config.TextColumn(width="large"),
        "xP per GW": st.column_config.NumberColumn(format="%.1f", help="Gemiddelde verwachte punten per gameweek, na de hit"),
        "Winst": st.column_config.NumberColumn(format="%+.1f", help=f"xP min de xP zonder transfer over {gw_label}, min de hit"),
        "Score": st.column_config.NumberColumn(format="%+.1f", help="Winst plus de waarde van bewaarde vrije transfers"),
        "Zonder hem": st.column_config.NumberColumn(
            format="%+.1f", help=f"Hoeveel meer de beste transfers zonder {target_name} opleveren, met hetzelfde aantal"
        ),
        "Bank na": st.column_config.NumberColumn(format="£%.1fm"),
    },
    hide_index=True,
    width="stretch",
)

st.markdown("#### Verwachte punten van de beste optie")
xp_cols = [f"xp_{gw}" for gw in gws]
compare = by_id.loc[list(best.out_ids) + list(best.in_ids), ["name", "team", "position", "price", *xp_cols, "next_fixtures"]]
compare.insert(0, "Richting", ["Uit"] * len(best.out_ids) + ["In"] * len(best.in_ids))
compare["xp_total"] = compare[xp_cols].sum(axis=1)
st.dataframe(
    compare,
    column_config={
        "Richting": st.column_config.TextColumn("", width="small"),
        **ui.player_columns(n_gws, gws[0]),
        "xp_total": st.column_config.NumberColumn(f"xP {gw_label}", format="%.1f"),
        "next_fixtures": st.column_config.TextColumn(f"Komende {offset + n_gws}", width="large"),
    },
    column_order=["Richting", "name", "team", "position", "price", *xp_cols, "xp_total", "next_fixtures"],
    hide_index=True,
    width="stretch",
)

notes = [
    "De tool gaat ervan uit dat je deze transfers doet en daarna niets meer wisselt in deze gameweeks.",
    "De prijzen zijn die van nu.",
]
if start_gw != upcoming[0]:
    notes.append(
        f"Als je de transfers voor GW{start_gw} doet, telt de tool alleen de punten vanaf GW{start_gw}. "
        f"Wat je tot die tijd met je vrije transfers doet, rekent hij niet door."
    )
st.caption(" ".join(notes))
