"""Settings from config.toml in the project root."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.toml"
DATA_DIR = ROOT / "data"


@dataclass(frozen=True)
class Config:
    team_id: int = 0
    league_id: int = 0


def load_config(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    with path.open("rb") as f:
        section = tomllib.load(f).get("fpl", {})
    return Config(
        team_id=int(section.get("team_id", 0) or 0),
        league_id=int(section.get("league_id", 0) or 0),
    )
