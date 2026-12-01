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

## Instellen

Vul je team-ID en het league-ID van je mini-league in `config.toml` in. Daar staat ook waar je ze vindt.

## Testen

```
uv run pytest
```
