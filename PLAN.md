# Plan FPL-helper

In dit plan staat wat de FPL-helper moet kunnen en in welke volgorde we hem bouwen. Eerst staat het doel. Daarna komen de databronnen, de techniek en de fases. Als laatste staan de keuzes die al gemaakt zijn en de punten die nog open staan.

## 1. Doel

Pepijn speelt Fantasy Premier League (FPL) vooral om te winnen in zijn mini-league. Elke gameweek moet hij kiezen welke transfer hij doet, wie zijn captain wordt en wie er op de bank zit. Op dit moment zoekt hij die informatie bij elkaar op de FPL-site en op losse websites.

De FPL-helper haalt elke dag de data uit FPL op en rekent per speler de verwachte punten uit. Die vergelijkt hij met het team van Pepijn en met de teams van zijn rivalen in de mini-league. Zo staat het advies voor een gameweek op een plek.

De tool is alleen voor eigen gebruik. Pepijn gebruikt hem vooral op zijn laptop. Op zijn telefoon wil hij snel het advies voor de gameweek kunnen bekijken.

## 2. Databronnen

FPL heeft een openbare API zonder login. Die is niet officieel gedocumenteerd, maar wordt al jaren door veel tools gebruikt. Dat betekent dat FPL hem zonder aankondiging kan aanpassen. Om daar snel op te kunnen reageren staat alle code die de API aanroept in een bestand.

De tabel hieronder laat zien welke endpoints de tool gebruikt en waarvoor.

| Endpoint | Wat erin staat | Nodig voor |
|---|---|---|
| `/api/bootstrap-static/` | Alle spelers, teams, prijzen, vorm, xG, xA, ICT en gameweeks | Spelersoverzicht, puntenmodel |
| `/api/fixtures/` | Alle wedstrijden met de moeilijkheidsgraad (FDR) | Fixture-tabel, puntenmodel |
| `/api/element-summary/{speler_id}/` | Historie en komende wedstrijden per speler | Puntenmodel |
| `/api/entry/{team_id}/` | Team, budget, bank en gebruikte chips | Eigen team, rivalen |
| `/api/entry/{team_id}/history/` | Punten en chips per gameweek | Mini-league |
| `/api/entry/{team_id}/transfers/` | Alle transfers van een team | Mini-league |
| `/api/entry/{team_id}/event/{gw}/picks/` | Opstelling en captain in een gameweek | Eigen team, rivalen |
| `/api/leagues-classic/{league_id}/standings/` | Stand en team-ID's van een mini-league | Mini-league |
| `/api/event/{gw}/live/` | Live punten tijdens een gameweek | Live stand |

Het team-ID staat in de URL als je op de FPL-site naar "Points" gaat. Het league-ID staat in de URL van de mini-league onder "Leagues".

Om het puntenmodel te testen gebruikt de tool de historische data uit de GitHub-repository `vaastav/Fantasy-Premier-League`. Daar staan alle vorige seizoenen per gameweek in.

Een belangrijk aandachtspunt is dat de spelregels per seizoen veranderen. In 2025/26 kwamen er punten voor defensieve acties bij en kreeg je elke chip twee keer, een keer per seizoenshelft. Voordat we aan het puntenmodel beginnen, controleren we de regels van het huidige seizoen op de FPL-site.

## 3. Techniek

Om zo snel mogelijk iets bruikbaars te hebben is er gekozen voor Python met Streamlit. Claude schrijft het grootste deel van de code en Python is daar de eenvoudigste taal voor. Het model, de optimalisatie en de interface staan zo in een taal.

De tabel hieronder laat zien welke onderdelen de tool gebruikt.

| Onderdeel | Keuze | Waarvoor |
|---|---|---|
| Taal | Python 3.12 | Alles |
| Projectbeheer | uv | Python-versie en packages installeren |
| Data ophalen | httpx | Aanroepen van de FPL-API |
| Data bewerken | pandas | Tabellen, filters, berekeningen |
| Opslag | SQLite | Cache van de opgehaalde data |
| Optimalisatie | PuLP | Beste transfers en beste selectie |
| Interface | Streamlit | Pagina's in de browser, ook op de telefoon |
| Tests | pytest | Puntenmodel en optimalisatie testen |

De FPL-API laat geen verzoeken toe die rechtstreeks uit de browser komen (CORS). Daarom is er altijd een server nodig. Bij Streamlit zit die er al in.

De tool slaat de data op in SQLite. Als de algemene data ouder is dan zes uur, haalt hij die opnieuw op. Voor de data van een team is dat een uur. Zo hoeft hij de API niet bij elke klik aan te roepen. Als FPL niet bereikbaar is, bijvoorbeeld vlak na een deadline, laat de tool de laatst opgeslagen data zien. Ook zit er een knop in om de data direct te verversen, zodat het advies vlak voor de deadline klopt.

Het team-ID en het league-ID staan in een configuratiebestand. Zo hoeft Pepijn ze niet elke keer in te vullen.

De mapstructuur ziet er zo uit:

```
fpl-helper/
├── data/              # SQLite-database met de opgehaalde data
├── fpl/
│   ├── api.py         # ophalen uit de FPL-API
│   ├── store.py       # opslaan en lezen uit SQLite
│   ├── config.py      # team-ID en league-ID uit config.toml
│   ├── players.py     # spelerstabel
│   ├── fixtures.py    # fixtures en FDR per team
│   ├── team.py        # eigen team, verkoopprijzen, vrije transfers en chips
│   ├── ui.py          # gedeelde Streamlit-code
│   ├── model.py       # verwachte punten per speler (fase 2)
│   ├── transfers.py   # transferadvies (fase 3)
│   ├── lineup.py      # captain en opstelling (fase 4)
│   ├── league.py      # mini-league en rivalen (fase 5)
│   ├── cards.py       # kans op een schorsing door gele kaarten
│   ├── explain.py     # de getallen achter de xP van een speler
│   ├── player_view.py # venster met de uitleg van de xP per speler
│   ├── pitch.py       # je team op een veld, klikbaar per speler
│   ├── saves.py       # opgeslagen teams: opslaan in een Gist en punten tellen
│   └── backtest.py    # model testen op vorige seizoenen (fase 2)
├── app_pages/         # Streamlit-pagina's
├── tests/
├── streamlit_app.py   # startpunt met de navigatie
└── config.toml        # team-ID en league-ID
```
## 4. Fases

De volgorde van de fases volgt wat Pepijn het eerst wil gebruiken. Dat is het spelersoverzicht, dan het transferadvies en dan de captain. Het transferadvies heeft verwachte punten nodig. Daarom komt het puntenmodel tussen het spelersoverzicht en het transferadvies.

Elke fase levert iets op dat Pepijn direct kan gebruiken. Per fase staat wanneer die af is.

### Fase 1: Spelersoverzicht en eigen team

Eerst zetten we het project op en schrijven we de code die de data ophaalt en opslaat. Daarna komen er drie pagina's.

- **Spelers**: deze pagina toont een tabel met alle spelers. Je filtert op positie, team, prijs en minuten. De kolommen zijn onder andere prijs, punten, vorm, xG, xA en xGI per 90 minuten, punten per miljoen en eigendom.
- **Fixtures**: deze pagina toont per team de komende vijf gameweeks, gekleurd op moeilijkheid.
- **Mijn team**: deze pagina toont je huidige selectie met budget, vrije transfers en de fixtures van je spelers.

Deze fase is af als Pepijn zijn eigen team ziet en in de spelerstabel op prijs en positie kan zoeken naar een vervanger.

### Fase 2: Puntenmodel

Het puntenmodel rekent voor elke speler de verwachte punten per gameweek uit. Het eerste model blijft eenvoudig:

1. Eerst schat het model de kans dat een speler start en hoeveel minuten hij speelt. Dat doet het op basis van zijn minuten in de laatste gameweeks en zijn blessurestatus.
2. Daarna rekent het de verwachte punten uit voor goals, assists, de nul, defensieve acties, speelminuten en bonus. Het gebruikt daarvoor de xG en xA per 90 minuten en de puntentelling van zijn positie.
3. Dan corrigeert het die punten voor de sterkte van de tegenstander en voor thuis of uit.
4. Als laatste telt het de punten op voor elke wedstrijd in een gameweek. Zo telt een double gameweek dubbel en een blank gameweek als nul.

Voordat we op het model gaan bouwen, testen we het op vorige seizoenen. We vergelijken de voorspelde punten met de werkelijke punten.

Deze fase is af als het model over een heel vorig seizoen beter voorspelt dan alleen de gemiddelde punten van een speler. De spelerstabel krijgt dan een kolom met de verwachte punten voor de komende gameweeks.

**Resultaat.** Het model is getest op het hele seizoen 2025/26, van GW5 tot en met GW38. Voor elke gameweek kreeg het model alleen de gameweeks daarvoor te zien, zoals tijdens het seizoen zelf. De voorspelling is vergeleken met de werkelijke punten en met de baseline (de gemiddelde punten per wedstrijd van een speler tot dan toe).

De tabel hieronder laat de uitkomst zien. Bij MAE en RMSE is lager beter, bij Spearman en Top 20 is hoger beter. Top 20 is het gemiddelde aantal werkelijke punten van de twintig spelers met de hoogste voorspelling per gameweek.

| Vooruit | Methode | MAE | RMSE | Spearman | Top 20 |
|---|---|---|---|---|---|
| 1 gameweek | Model | 0,940 | 1,941 | 0,749 | 4,58 |
| 1 gameweek | Baseline | 1,056 | 2,043 | 0,690 | 4,21 |
| 3 gameweeks | Model | 1,019 | 2,038 | 0,684 | 4,33 |
| 3 gameweeks | Baseline | 1,092 | 2,098 | 0,662 | 3,94 |

Het model scoort op alle vier de maten beter dan de baseline, ook drie gameweeks vooruit. Daarmee is fase 2 af. Gemiddeld klopt het model precies: 1,156 punten voorspeld tegenover 1,156 werkelijk. Wel zit het model bij spelers met een voorspelling boven de vier punten gemiddeld 0,3 tot 0,8 punten te hoog.

**Aanpassing bonus (7 december 2026).** De bonus van een speler hangt af van een paar wedstrijden. Een speler die drie keer bonus kreeg, hield die voorsprong in het model te lang vast. Nu schat het model eerst welke bonus spelers met dezelfde xG en xA per 90 minuten krijgen. De bonus van de speler zelf trekt het daar sterk naartoe, met 1800 minuten in plaats van 360. Dat betekent dat een speler pas na ongeveer twintig wedstrijden voor de helft op zijn eigen bonus wordt beoordeeld. In de test daalde de voorspelde bonus bij de tien procent spelers met de hoogste bonus van 0,56 naar 0,47 per wedstrijd, en echt was het 0,46. De Top 20 ging van 4,48 naar 4,57 punten en drie gameweeks vooruit van 4,31 naar 4,37. MAE, RMSE en Spearman bleven gelijk. Het te hoge model bij voorspellingen boven de vier punten verklaart de bonus maar voor een klein deel: het verschil ging van 0,33 naar 0,31 punt.

**Aanpassing minuten (7 december 2026).** Het model voorspelde de minuten gemiddeld goed, maar bij vaste basisspelers te hoog. Spelers die steeds 90 minuten speelden, speelden in de wedstrijd daarna gemiddeld 83 minuten. Ook een vaste basisspeler mist soms een wedstrijd zonder nieuws, door een kleine blessure, rust of een vroege wissel. Nu vermenigvuldigt het model de minuten uit de laatste wedstrijden met 0,94, de kans op 60 minuten met 0,92 en de kans dat hij speelt met 0,95. Die factoren zijn bepaald op GW5 tot en met GW21 van 2025/26 en gecontroleerd op GW22 tot en met GW38. Bij voorspellingen boven de vier punten klopt het model nu: 4,69 voorspeld tegenover 4,67 echt, waar het eerst 4,66 tegenover 4,35 was. De MAE ging van 0,965 naar 0,940 en de Top 20 van 4,57 naar 4,58. Drie gameweeks vooruit ging de Top 20 iets omlaag, van 4,37 naar 4,33. Over alle spelers voorspelt het model nu iets te laag: 1,08 tegenover 1,16 punt, vooral bij invallers.

**Onderzocht en niet meegenomen (7 december 2026).** Het tijdstip van de aftrap, de speeldag, het weer en de rust tussen twee competitiewedstrijden hebben in de data van 2025/26 geen meetbaar effect op de kansen van een ploeg of de minuten van basisspelers. Op vrijdag vielen wel meer goals, maar de xG was gelijk aan wat het model verwachtte, dus dat was afmaken of geluk in tien wedstrijden. Ook onderzoek naar 36.000 wedstrijden vond bijna geen effect van het weer op het aantal goals.

De spelerstabel en Mijn team hebben nu een kolom met de verwachte punten voor de volgende gameweek en een kolom voor de komende vijf gameweeks. De spelerstabel staat standaard op die laatste kolom gesorteerd. De vervangers bij Mijn team staan daar ook op gesorteerd.

Je draait de test opnieuw met `uv run python -m fpl.backtest --season 2025-26`. Met `--ahead 3` test je drie gameweeks vooruit.

### Fase 3: Transferadvies

Het transferadvies zoekt de beste transfers voor je huidige team. Het kijkt drie tot vijf gameweeks vooruit, zodat een speler met goede fixtures meer waard is dan alleen zijn volgende wedstrijd. Het advies houdt rekening met je budget, je vrije transfers, de verkoopprijs van je spelers en de regel van maximaal drie spelers per club.

De pagina laat drie opties zien: een transfer, twee transfers en een extra transfer met een hit van -4. Bij elke optie staat hoeveel punten hij naar verwachting oplevert. Ook staat erbij of het beter is om de transfer te bewaren.

Deze fase is af als Pepijn voor de volgende gameweek een transferadvies krijgt met de verwachte winst in punten.

**Resultaat.** De pagina Transfers geeft nu een advies voor de volgende gameweek. Om de beste transfers te vinden is er gekozen voor een optimalisatie met PuLP. Die kiest uit je huidige selectie en de dertig beste andere spelers per positie de beste vijftien spelers die je met precies een, twee of drie transfers kunt bereiken. Per gameweek kiest hij ook de beste elf en de captain, omdat alleen die punten scoren.

Eerst rekent de tool voor elk aantal transfers de verwachte punten uit. Daarna trekt hij de hit eraf. Dan telt hij mee wat je volgende week aan vrije transfers verliest. Een bewaarde transfer is 1,5 punt waard. Als laatste kiest hij de optie met de hoogste score. Als geen transfer genoeg oplevert, is het advies om de transfer te bewaren.

Onder het advies staan alle opties, de verwachte punten per gameweek van de spelers die erin en eruit gaan, en vijf andere transfers om zelf uit te kiezen. Je kunt spelers vastzetten (niet verkopen) en uitsluiten (niet kopen). Ook kun je het aantal vrije transfers aanpassen als de schatting niet klopt.

Het advies is getest met het team dat op 1 december 2026 eerste stond in de algemene ranglijst. Het advies was Calafiori naar Hill en Rayan naar Tavernier, voor 10,9 punten extra over GW14 tot en met GW18. De berekening duurde 2,5 seconden. Daarmee is fase 3 af.

Een belangrijk aandachtspunt is dat het advies uitgaat van transfers die je nu doet en daarna laat staan. Transfers in latere gameweeks plant de tool niet.

### Fase 4: Captain en opstelling

Deze fase kiest de beste elf spelers, de bankvolgorde en de captain en vice-captain. Bij de captain staan de verwachte punten en de kans op een hoge score, zodat Pepijn ziet hoe veilig een keuze is.

Ook komt er een pagina "Deze gameweek" die op een telefoonscherm past. Daarop staan het transferadvies, de captain en de opstelling onder elkaar, zonder brede tabellen.

Deze fase is af als Pepijn op zijn telefoon binnen een minuut ziet wie zijn captain wordt en welke transfer hij doet.

**Resultaat.** De pagina "Deze gameweek" is nu de startpagina van de app. Daarop staan onder elkaar de deadline, het transferadvies, de captain en vice-captain, de opstelling met de bank en wat je in FPL moet aanpassen ten opzichte van de vorige deadline. Er staan geen brede tabellen op, zodat de pagina op een telefoonscherm past.

De opstelling is de elf met de meeste verwachte punten binnen de regels van FPL. De bank begint met de reservekeeper, daarna volgen de veldspelers op verwachte punten. Met een schakelaar zie je de opstelling met of zonder de geadviseerde transfers.

Om te laten zien hoe veilig een captain is, simuleert de tool per speler 20.000 keer zijn punten in de volgende gameweek. Dat houdt in dat de tool per simulatie trekt of de speler speelt, hoeveel goals en assists hij maakt, hoeveel zijn team tegen krijgt en of hij bonus, saves en een gele kaart krijgt. Zo zie je per speler de kans op 10 punten of meer en de kans op 2 punten of minder.

De kansen zijn getest op 2025/26. De kans op 2 punten of minder klopt binnen een paar procent. De kans op 10 punten of meer is bij de meeste spelers te laag: gemiddeld 2,3 procent voorspeld tegenover 4,6 procent werkelijk. Bij de spelers die als captain in aanmerking komen (10 tot 20 procent) klopt hij wel ongeveer.

Het advies is getest met het team van Pepijn voor GW14. Daarmee is fase 4 af, op een ding na: de pagina is nog niet op een telefoon bekeken.

### Fase 5: Mini-league

De tool haalt de stand en de teams van alle rivalen in de mini-league op. Daarmee komen er vier dingen bij:

- **Stand en verschil**: de tool laat de stand zien met het puntenverschil met de nummers boven en onder Pepijn.
- **Eigendom in de league**: per speler staat hoeveel rivalen hem hebben en hoe vaak hij captain is. Dit houdt in dat je ziet welke spelers in jouw league het meeste uitmaken.
- **Differentials**: de tool zoekt spelers die Pepijn heeft en zijn rivalen niet, en andersom. Denk aan een speler die bij alle rivalen in het team staat en bij Pepijn niet. Die speler kost Pepijn punten in de league als hij scoort.
- **Chips van rivalen**: per rivaal staat welke chips hij al gebruikt heeft en welke nog niet.

Het captainadvies uit fase 4 krijgt hier een tweede advies bij, gericht op de league. Als Pepijn voor staat, is een captain die de rivalen ook hebben veilig. Als hij achter staat, kan een andere captain hem punten laten inlopen.

Deze fase is af als Pepijn per gameweek ziet welke spelers hem in zijn mini-league de meeste punten kunnen kosten of opleveren.

**Resultaat.** De pagina Mini-league laat voor de league Keumes (zes teams) de stand zien met het verschil met Pepijn, de bedreigingen, zijn differentials en de chips die elke rivaal nog heeft. Een bedreiging is een speler die rivalen opstellen en Pepijn niet. Hoe hoger zijn verwachte punten en hoe meer rivalen hem hebben, hoe groter het risico.

Voor het captainadvies in de league simuleert de tool 10.000 keer de volgende gameweek voor Pepijn en al zijn rivalen tegelijk. Per kandidaat-captain rekent hij uit op welke positie Pepijn gemiddeld eindigt en hoe groot de kans is dat hij stijgt of daalt. De rivalen houden daarbij het team en de captain van de laatste deadline. Een verschil in verwachte positie kleiner dan 0,03 is toeval in de simulatie. Dan blijft de captain met de meeste verwachte punten het advies.

Het league-advies staat ook op de pagina Deze gameweek. Als de beste captain voor de league een ander is dan de captain met de meeste verwachte punten, krijgt Pepijn daar een melding. Voor GW14 is Tavernier allebei, met een verwachte positie van 3,2. Daarmee is fase 5 af.

Een belangrijk aandachtspunt is dat de simulatie spelers los van elkaar trekt, ook als ze in dezelfde wedstrijd spelen. In werkelijkheid scoren spelers van hetzelfde team vaker samen. Daardoor is de kans dat een rivaal met een stack (meerdere spelers van een team) uitschiet iets te laag.

### Fase 6: Chips en vooruit plannen

De laatste fase helpt bij de chips. De tool herkent double en blank gameweeks in het programma en laat zien wanneer een bench boost, triple captain of free hit het meeste oplevert. Voor een wildcard of free hit rekent PuLP de beste selectie van vijftien spelers uit binnen het budget.

Deze fase is af als Pepijn voor de rest van het seizoen een voorstel heeft voor wanneer hij welke chip inzet.

**Resultaat.** De pagina Chips rekent voor elke gameweek tot en met GW38 uit wat Triple Captain, Bench Boost en Free Hit opleveren met het huidige team. Daarna kiest een optimalisatie voor elke chip de beste gameweek, met maximaal een chip per gameweek zoals FPL voorschrijft. Voor de Free Hit rekent PuLP per gameweek het beste team uit binnen de verkoopwaarde plus de bank. Voor de wildcard staat erbij hoeveel punten hij oplevert in de eerste vijf gameweeks waarin hij te spelen is, en welke selectie daarbij hoort.

Op 1 december 2026 staan er nog geen double of blank gameweeks in het programma. Daardoor liggen de waarden dicht bij elkaar: een Triple Captain levert per gameweek 5,1 tot 6,8 punten op. Om geen schijnzekerheid te geven, zegt de pagina "wacht" bij een chip die pas later verloopt en waarvan de periode nog geen double of blank heeft. Bij een chip die binnen acht gameweeks verloopt, geeft de pagina wel een voorstel en staat erbij welke gameweeks bijna even goed zijn.

Voor Pepijn is het voorstel nu: Triple Captain van de eerste helft in GW15 op Haaland (6,0 punten), maar elke gameweek tot en met GW19 ligt binnen een half punt. Voor de chips van de tweede helft is het advies om te wachten. Een wildcard in GW20 levert naar verwachting 22,9 punten op over GW20 tot en met GW24, ten opzichte van het huidige team zonder andere transfers. Daarmee is fase 6 af.

Een belangrijk aandachtspunt is dat de waarden uitgaan van het huidige team. Na elke transfer en bij elke nieuwe double of blank verandert het voorstel. De pagina moet daarom elke week opnieuw bekeken worden.

### Uitbreiding: Speler halen (7 december 2026)

Op dit moment zoekt de pagina Transfers de beste transfers voor het hele team. Soms wil Pepijn juist een bepaalde speler hebben, omdat die goede fixtures krijgt of omdat zijn rivalen hem hebben. Dan wil hij weten hoe hij die speler het beste in zijn team krijgt.

De pagina Speler halen zoekt een speler op naam. Je kiest vanaf welke gameweek je hem wil hebben, hoeveel gameweeks meetellen, hoeveel vrije transfers je dan hebt en hoeveel hits de tool mag nemen. De tool gebruikt dezelfde optimalisatie als bij Transfers, met een extra regel: de gekozen speler moet in de nieuwe selectie staan. Zo vindt hij ook een route met meerdere transfers. Denk aan een goedkopere verdediger kopen om geld vrij te maken voor de speler.

Per aantal transfers rekent de tool eerst de beste selectie met de speler uit. Daarna trekt hij de hit eraf. Dan telt hij mee wat je aan vrije transfers voor de week erna verliest, net als bij Transfers. Als laatste rekent hij met hetzelfde aantal transfers de beste selectie zonder de speler uit. Het verschil laat zien wat het kost om voor deze speler te kiezen. Het advies bovenaan noemt de wissels en de gemiddelde verwachte punten per gameweek voor en na de transfers.

De pagina is getest met het team van Pepijn voor GW15 tot en met GW19. Voor Palmer is het advies vier transfers: Virgil naar Elvedi, Rogers naar Palmer, Dewsbury-Hall naar Rudoni en Walle Egeli naar Barry. Het team gaat dan van 51,7 naar 53,3 verwachte punten per gameweek. Met vier transfers zonder Palmer haalt hij 6,3 punten meer over die vijf gameweeks. De berekening duurt ongeveer vijf seconden.

Een belangrijk aandachtspunt is dat de tool bij een latere gameweek alleen de punten vanaf die gameweek telt. Wat je tot dan met je transfers doet en hoe de prijzen veranderen, rekent hij niet door. Het aantal vrije transfers vult hij in alsof je tot dan elke week je transfer bewaart.

### Uitbreiding: Opgeslagen teams (7 december 2026)

Als Pepijn veel transfers kan doen of een wildcard speelt, twijfelt hij vaak tussen een paar teams. Achteraf weet hij niet of een ander team beter was geweest. Daarom kan hij nu een team bouwen en opslaan, en later zien hoeveel punten het had gehaald.

Op de pagina Opgeslagen teams begint het bouwen met het huidige team van Pepijn. Met een knop zet de tool het beste wildcardteam voor de komende vijf gameweeks klaar, met dezelfde optimalisatie als op de pagina Chips. Daarna past hij per positie spelers aan. De pagina controleert het budget, dubbele spelers en de regel van maximaal drie spelers per club. De tool stelt de basiself en de captain voor op de xP van de volgende gameweek, en die kan hij aanpassen.

Om een eerlijke vergelijking te maken is er gekozen om een opgeslagen team nooit te wisselen. Het houdt elke gameweek dezelfde opstelling, captain en vice-captain. Wel krijgt het de automatische wissels van FPL. Eerst vervangt de reservekeeper de keeper als die niet speelde. Daarna vervangt elke bankspeler die wel speelde, in de volgorde van de bank, de eerste basisspeler zonder minuten, zolang de opstelling geldig blijft. Als laatste krijgt de vice-captain de dubbele punten als de captain niet speelde. Alleen gameweeks die klaar zijn tellen mee.

Het overzicht laat per opgeslagen team de punten sinds het opslaan zien, naast de punten van het echte team van Pepijn in dezelfde gameweeks. Die echte punten zijn zijn punten in FPL, met zijn chips en min zijn hits. Per team staan ook de punten per gameweek, het verschil, een grafiek en de punten per speler.

De telling is getest met het echte team van Pepijn in GW7 tot en met GW14. Daarvoor zijn de automatische wissels van FPL eerst teruggedraaid. De tool rekende elke gameweek precies dezelfde punten uit als FPL, ook in GW8 en GW13, waar FPL een speler automatisch wisselde.

De teams staan in een JSON-bestand in een private Gist op het GitHub-account van Pepijn. Dat is nodig omdat Streamlit Community Cloud de bestanden van de app wist bij elke herstart. Zonder token in de secrets bewaart de tool de teams lokaal in `data/saved_teams.json`. Hoe je het token instelt staat in de README.

Een belangrijk aandachtspunt is dat een team dat lang geleden is opgeslagen, steeds minder zegt. Het echte team wisselt elke week en kiest elke week een nieuwe captain, het opgeslagen team niet. Een vergelijking over twee tot vijf gameweeks, zoals na een wildcard, zegt daarom het meest.

## 5. Keuzes

De tabel hieronder laat zien welke keuzes er al gemaakt zijn en door wie.

| Keuze | Wie besliste | Bron | Afgewezen alternatief |
|---|---|---|---|
| Python met Streamlit | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 1 december 2026 | Laravel met Vue: het puntenmodel en de optimalisatie kosten in PHP meer werk, en Claude schrijft het grootste deel van de code |
| Volgorde: spelersoverzicht, transferadvies, captain | Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Captain eerst: Pepijn wil eerst zijn transfers kunnen kiezen |
| Puntenmodel voor het transferadvies | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 1 december 2026 | Transferadvies op vorm en fixtures: zonder verwachte punten is een hit van -4 niet af te wegen |
| Eerst laptop, daarna een pagina voor de telefoon | Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Een aparte app: de Streamlit-pagina werkt al in de browser van de telefoon |
| Mini-league als eigen fase | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 1 december 2026 | Geen mini-league: Pepijn speelt vooral voor zijn mini-league |
| Private repository PepijnKotte/fpl-helper op GitHub | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 1 december 2026 | Publieke repository: niet nodig voor eigen gebruik. Alleen lokaal: de Mac van Zonneplan gaat terug en Pepijn wil verder op zijn Windows-laptop |
| Data na zes uur opnieuw ophalen, teamdata na een uur | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Een keer per dag: prijzen en blessurenieuws veranderen op de dag van de deadline |
| Vrije transfers schatten uit de transfers per gameweek | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Inloggen bij FPL: dan staat het exacte aantal in de data, maar dan moet de tool je wachtwoord bewaren |
| Pagina's in app_pages/ met st.navigation | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 en de documentatie van Streamlit | De oude map pages/: Streamlit raadt st.navigation aan omdat je dan de volgorde en de namen van de pagina's zelf bepaalt |
| Teamsterkte uit xG van dit seizoen, gecorrigeerd voor tegenstander en thuis of uit | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | De FDR of de sterkte-cijfers van FPL: die zijn grof (vijf niveaus) en FPL past ze zelden aan |
| Recente wedstrijden tellen zwaarder: na acht gameweeks telt een wedstrijd half | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Alle wedstrijden even zwaar: dan reageert het model te traag op een nieuwe trainer of een andere rol |
| Model getest op 2025/26, niet op oudere seizoenen | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Ook 2024/25: toen bestonden de punten voor defensieve acties nog niet, dus dat seizoen zegt minder over de huidige regels |
| Blessurenieuws telt mee via de kans op spelen en de terugkeerdatum uit het nieuws | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Alleen de kans voor de volgende gameweek: dan krijgt een speler die drie weken weg is na een week weer volle punten |
| Transferadvies met een optimalisatie (PuLP met CBC) over selectie, opstelling en captain | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Elke transfer los doorrekenen: bij twee of drie transfers zijn er te veel combinaties |
| Een bewaarde vrije transfer is 1,5 punt waard | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Geen waarde voor bewaren: dan raadt de tool elke week een transfer aan, ook als die bijna niets oplevert |
| Transfers nu doen en vasthouden, geen planning van latere transfers | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Meerdere weken vooruit plannen: kost meer rekentijd en hoort meer bij de chips in fase 6 |
| Team-ID in de zijbalk, gedeeld door Mijn team en Transfers | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Een invulveld per pagina: dan moet je het ID op elke pagina opnieuw invullen |
| Captain op de hoogste verwachte punten, met de kans op 10+ en op 2 of minder uit een simulatie | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Alleen de verwachte punten: dan zie je niet of een keuze veilig is of een gok |
| "Deze gameweek" als startpagina | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Spelers als startpagina: op de telefoon wil Pepijn eerst het advies zien |
| Captain voor de league op verwachte positie na de gameweek, met een marge van 0,03 voor toeval | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Alleen eigendom bij rivalen (veilig als je voor staat, gok als je achter staat): dat zegt niet hoeveel een keuze oplevert |
| Rivalen houden het team van de laatste deadline | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Transfers van rivalen voorspellen: dat is giswerk, en na de deadline is hun team zichtbaar |
| Chips plannen met het huidige team, een chip per gameweek, wildcard apart | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Ook toekomstige transfers meenemen: dat vraagt een planning over het hele seizoen die veel onzekerder is dan het voorstel zelf |
| "Wacht" bij chips zonder bekende doubles of blanks die pas na acht gameweeks verlopen | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 1 december 2026 | Altijd de hoogste gameweek voorstellen: dat geeft schijnzekerheid bij verschillen van een paar tienden |
| App online op Streamlit Community Cloud als private app | Pepijn Kotte, op advies van Claude | Claude Code-sessie, 1 december 2026 | Alleen lokaal via wifi: dan moet de laptop aan staan. Een betaalde host: kost geld en meer instellingen voor een app voor eigen gebruik |
| Minuten van basisspelers corrigeren met vaste factoren (0,94, 0,92 en 0,95) | Pepijn Kotte besloot de minuten te verbeteren, op voorstel van Claude. Claude koos de variant op basis van de backtest | Claude Code-sessie, 7 december 2026 | Een rechte lijn die ook invallers omhoog zet: iets betere RMSE, maar een lagere Top 20 en lastiger uit te leggen |
| Aftrap, speeldag en weer niet in het model | Pepijn Kotte, op advies van Claude | Claude Code-sessie, 7 december 2026 | Wel meenemen: in de data van 2025/26 en in onderzoek geen meetbaar effect, en het weer vraagt een extra koppeling |
| Odds van bookmakers voorlopig niet gebruiken | Pepijn Kotte | Claude Code-sessie, 7 december 2026 | Odds als bron voor de sterkte van ploegen: waarschijnlijk de beste voorspeller, maar vraagt een account bij een externe dienst |
| Spelhervattingen alleen tonen, niet in het model | Pepijn Kotte, op advies van Claude | Claude Code-sessie, 7 december 2026 | De penaltynemer extra xG geven: zijn penalty's zitten al in zijn xG, alleen bij een nieuwe nemer loopt het model achter |
| Uitleg van de xP per speler in een venster met tabbladen per onderdeel, te openen vanuit het veld en de tabellen | Pepijn Kotte vroeg om de uitleg, Claude koos de vorm, nog te bevestigen | Claude Code-sessie, 7 december 2026 | Een aparte pagina per speler: dan verlies je de plek in je team of de tabel |
| Veldweergave van je team met de shirts van FPL, als eigen Streamlit-component | Pepijn Kotte vroeg om een veld zoals op FPL-sites, Claude koos de techniek, nog te bevestigen | Claude Code-sessie, 7 december 2026 | Knoppen van Streamlit in kolommen: dan lijkt het niet op een veld en werkt het slecht op de telefoon |
| Kans op een schorsing door gele kaarten tonen als waarschuwing, zonder aftrek in de xP | Pepijn Kotte | Claude Code-sessie, 7 december 2026 | De schorsing als aftrek in de xP verwerken: een bankspeler vangt de meeste punten op, dus de aftrek is klein en dan valt het risico niet op |
| Bonus schatten uit de xG en xA van een speler, met 1800 minuten naar die schatting | Pepijn Kotte besloot de bonus aan te passen, op voorstel van Claude. Claude koos de variant op basis van de backtest | Claude Code-sessie, 7 december 2026 | Alleen meer minuten naar het positiegemiddelde: werkt bijna even goed, maar dan krijgt een spits met veel kansen te weinig bonus. De bonus helemaal uit xG en xA: in de test iets slechter dan een mengvorm met de eigen bonus |
| Speler halen als eigen pagina, met de optimalisatie van Transfers en de speler als vaste regel | Pepijn Kotte vroeg om de functie, Claude koos de vorm, nog te bevestigen | Claude Code-sessie, 7 december 2026 | Een blok op de pagina Transfers: die pagina is al lang en de instellingen (speler, gameweek, hits) zijn anders |
| Bij elke optie tonen wat dezelfde transfers zonder de speler opleveren | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 7 december 2026 | Alleen de winst ten opzichte van niets doen: dan lijkt een speler goed omdat de andere transfers in de optie veel opleveren |
| Bij een latere gameweek alleen de punten vanaf die gameweek tellen, met vrije transfers alsof je elke week bewaart | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 7 december 2026 | De transfers tot die gameweek plannen: dat vraagt een planning over meerdere weken, en die zit bewust niet in de tool |
| Opgeslagen teams in een private GitHub Gist, lokaal in een JSON-bestand als er geen token is | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 7 december 2026 | Een gratis Postgres-database (Supabase of Neon): vraagt een account bij een externe dienst. Alleen lokaal: online verdwijnen de teams bij elke herstart |
| Een opgeslagen team houdt dezelfde opstelling en captain, met de automatische wissels van FPL | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 7 december 2026 | Elke gameweek de beste elf achteraf: dan is het opgeslagen team altijd te gunstig, omdat het echte team vooraf moet kiezen |
| Bouwen vanuit het eigen team, met een knop voor het beste wildcardteam | Pepijn Kotte, op voorstel van Claude | Claude Code-sessie, 7 december 2026 | Alleen wisselen vanuit het eigen team: geen goed startpunt bij een wildcard. Een leeg team: vijftien spelers kiezen kost te veel tijd |
| Eigen punten met chips en min hits, het opgeslagen team zonder hits | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 7 december 2026 | Ook hits aftrekken bij het opgeslagen team: bij een wildcard kosten de transfers niets, en de tool weet niet of hij als wildcard bedoeld is |
| De Gist wordt gevonden op de bestandsnaam en bij het eerste opslaan aangemaakt | Claude, nog te bevestigen door Pepijn Kotte | Claude Code-sessie, 7 december 2026 | Het ID van de Gist verplicht in de secrets: een extra stap bij het instellen |

## 6. Open punten

- Het model zit bij spelers met een hoge voorspelling iets te hoog. Als dat bij het transferadvies in fase 3 tot verkeerde keuzes leidt, passen we de voorspelling aan voor die spelers.
- In de test scoort de xP van FPL zelf veel lager dan het model. Het is niet zeker dat de xP-kolom in de data van vaastav de voorspelling van voor de deadline is. Die vergelijking telt daarom niet mee als bewijs.
- De kans op 10 punten of meer is bij de meeste spelers te laag. Als dat de captainkeuze in de mini-league (fase 5) beïnvloedt, maken we de verdeling van goals breder.
- Alle zes de fases zijn af. Pepijn bevestigt of wijzigt de keuzes die nog als "nog te bevestigen" in de tabel staan.
- De waarschuwing voor gele kaarten kent alleen de regel van vijf gele kaarten in de eerste 19 wedstrijden van een club. De regel voor tien gele kaarten is nog niet gecontroleerd in het handboek van de Premier League. Als die bekend is, komt hij in `BAN_RULES` in `fpl/cards.py`.
- De app staat online op https://fpl-apper-xpjjnyu3fxb2svj87akbuh.streamlit.app als private app. Na elke push naar main werkt Streamlit hem bij. Als FPL de servers van Streamlit gaat blokkeren, zoeken we een andere host.
