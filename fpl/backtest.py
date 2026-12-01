"""Test the points model on an earlier season.

For every gameweek the model only sees the gameweeks before it, just like during
the season. The prediction is compared with the real points and with two
references:

- Baseline: the average points per match of a player so far.
- FPL xP: FPL's own expected points, as stored by vaastav.

Run: uv run python -m fpl.backtest --season 2025-26
"""

import argparse

import pandas as pd

from fpl.config import DATA_DIR
from fpl.history import download_season, from_vaastav
from fpl.model import Settings, fit, predict

TOP_N = 20


def run(history: pd.DataFrame, matches: pd.DataFrame, start_gw: int = 5, ahead: int = 1,
        settings: Settings | None = None) -> pd.DataFrame:
    """Predict every gameweek from start_gw, using data up to `ahead` gameweeks before it."""
    results = []
    for target in range(start_gw, int(history["gw"].max()) + 1):
        cutoff = target - ahead + 1
        model = fit(history, cutoff, settings=settings)
        upcoming = matches[matches["gw"] == target]
        xp = predict(model, upcoming)[["player_id", "gw", "xp"]]

        actual = history[history["gw"] == target][["player_id", "gw", "n_fixtures", "position", "total_points"]]
        past = history[history["gw"] < cutoff]
        per_match = (past["total_points"].groupby(past["player_id"]).sum()
                     / past["n_fixtures"].groupby(past["player_id"]).sum())
        frame = actual.merge(xp, on=["player_id", "gw"], how="left")
        frame["xp"] = frame["xp"].fillna(0.0)
        frame["baseline"] = frame["player_id"].map(per_match).fillna(0.0) * frame["n_fixtures"]
        results.append(frame)
    return pd.concat(results, ignore_index=True)


def metrics(frame: pd.DataFrame, column: str) -> dict:
    error = frame[column] - frame["total_points"]
    top = frame.sort_values(column, ascending=False).groupby("gw").head(TOP_N)
    return {
        "MAE": error.abs().mean(),
        "RMSE": (error**2).mean() ** 0.5,
        "Spearman": frame[column].rank().corr(frame["total_points"].rank()),  # Spearman without scipy
        f"Top {TOP_N} punten": top["total_points"].mean(),
    }


def report(frame: pd.DataFrame) -> pd.DataFrame:
    columns = {"Model": "xp", "Baseline": "baseline"}
    if "fpl_xp" in frame:
        columns["FPL xP"] = "fpl_xp"
    return pd.DataFrame({name: metrics(frame.dropna(subset=[col]), col) for name, col in columns.items()}).T


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--season", default="2025-26")
    parser.add_argument("--start-gw", type=int, default=5)
    parser.add_argument("--ahead", type=int, default=1, help="1 is the next gameweek, 3 is three gameweeks ahead")
    args = parser.parse_args()

    folder = download_season(args.season, DATA_DIR / "history")
    history, matches, fpl_xp = from_vaastav(folder)
    frame = run(history, matches, args.start_gw, args.ahead)
    if args.ahead == 1:
        frame = frame.merge(fpl_xp, on=["player_id", "gw"], how="left")

    print(f"Seizoen {args.season}, GW{args.start_gw} tot en met GW{int(frame['gw'].max())}, "
          f"{args.ahead} gameweek(s) vooruit, {len(frame)} voorspellingen")
    print("Lager is beter bij MAE en RMSE. Hoger is beter bij Spearman en Top 20 punten "
          "(gemiddelde echte punten van de twintig hoogst voorspelde spelers per gameweek).\n")
    print(report(frame).round(3).to_string())
    print("\nPer positie (MAE):")
    by_position = {
        pos: {name: (group[col] - group["total_points"]).abs().mean() for name, col in
              (("Model", "xp"), ("Baseline", "baseline"))}
        for pos, group in frame.groupby("position")
    }
    print(pd.DataFrame(by_position).T.round(3).to_string())


if __name__ == "__main__":
    main()
