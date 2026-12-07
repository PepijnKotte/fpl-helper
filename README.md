# FPL-helper

Een eigen tool voor Fantasy Premier League. De tool laat een spelersoverzicht zien en geeft advies over transfers, de captain en de mini-league.

Het plan, de fases en de gemaakte keuzes staan in [PLAN.md](PLAN.md).

## Installeren

De tool gebruikt [uv](https://docs.astral.sh/uv/). uv installeert zelf de juiste Python-versie en alle packages.

- macOS: `brew install uv`
- Windows: `winget install astral-sh.uv`

Daarna in de map van het project:

```
uv sync
```

## Starten

```
uv run streamlit run streamlit_app.py
```

Open daarna http://localhost:8501 in je browser.

Om de app op je telefoon te openen, moeten je laptop en je telefoon op hetzelfde wifi-netwerk zitten. Open dan de "Network URL" die Streamlit bij het starten laat zien.

## Online

De app staat als private app op Streamlit Community Cloud: https://fpl-apper-xpjjnyu3fxb2svj87akbuh.streamlit.app

Na elke push naar `main` werkt Streamlit de app vanzelf bij. Als de app een tijd niet gebruikt is, valt hij in slaap en duurt de eerste start ongeveer een halve minuut.

## Instellen

Vul je team-ID en het league-ID van je mini-league in `config.toml` in. Daar staat ook waar je ze vindt.

## Testen

```
uv run pytest
```

## Puntenmodel testen

```
uv run python -m fpl.backtest --season 2025-26
```

Dit test het puntenmodel op een eerder seizoen. Met `--ahead 3` voorspelt het model drie gameweeks vooruit. Zie fase 2 in [PLAN.md](PLAN.md) voor de uitleg en de resultaten.
