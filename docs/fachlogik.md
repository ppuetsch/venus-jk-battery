# Fachlogik: Was der Treiber entscheidet und warum

Stand: 2026-12-24. Der Treiber ist die **erste** Schutzstufe. Die BMS trennen bei Fehlern selbst, aber deutlich
später, und hinter jedem BMS sitzt ein Sicherungsautomat.

Die Herkunft jeder Zahl steht in der Spalte „Grundlage“:

- **gemessen**: an der Anlage ermittelt
- **gerechnet**: aus Messwerten oder Kabeldaten abgeleitet
- **Datenblatt**: Angabe des Zellherstellers
- **festgelegt**: Entscheidung des Betreibers
- **übernommen**: Einstellung des abgelösten Treibers `dbus-serialbattery`, nicht neu hergeleitet
- **gewählt**: vernünftiger Startwert ohne eigene Messung

## Aufbau

| Schicht | Module | Regel |
|---|---|---|
| Protokoll | `leseanfrage`, `telegramm`, `messung`, `packs` | Bytes werden Messwerte. Es wird nur gelesen |
| Fachlogik | `lage`, `stromanteile`, `kennfeld`, `ladekennfeld`, `entladekennfeld`, `stromgrenzen`, `spannung`, `ladestand`, `batterie` | Keine Ein- und Ausgabe. Die Uhrzeit wird übergeben, damit Tests Stunden in Millisekunden abspielen |
| Venus | `dbus_werte`, `venus` | `dbus_werte` übersetzt nur, `venus` spricht mit dem D-Bus |
| Ablauf | `anschluss`, `__main__` | Ein Thread je USB-Adapter, damit ein hängender die übrigen nicht aufhält |

## Ein Pack antwortet nicht

Ein Telegramm zählt ganz oder gar nicht. Fehlt ein Feld oder ist ein Wert unmöglich, gilt das Pack als stumm.
Einzelne alte Werte weiterzuverwenden, würde niemand bemerken.

| Lage | Laden | Entladen | Grundlage |
|---|---|---|---|
| stumm, führt Strom oder ungeklärt | halbes Limit, nach 1 h 0 A | erlaubt | festgelegt |
| stumm und nachweislich stromlos | normal mit den übrigen Packs | normal mit den übrigen | festgelegt |
| alle stumm | sofort 0 A | letzte Grenze, nach 5 min 0 A | festgelegt |

- **Stumm nach 5 s** (gewählt): fünf verpasste Abfragen. Eine einzelne Störung ändert nichts, und eine
  veraltete Packspannung verfälscht die Ladespannung nur kurz (siehe unten).
- **Strom oder nicht?** Verglichen wird der Strom am MultiPlus mit der Summe der sichtbaren Packs, nach 60 s und
  geglättet. Ab 3 A Unterschied führt das stumme Pack Strom. Stromlos ist es nur, wenn insgesamt mindestens 25 A
  fließen und der Unterschied trotzdem kleiner bleibt. Gemessen über drei Stunden, von 35 A Entladen bis 15 A Laden:
  Beide Messungen weichen im Mittel weniger als 1 A voneinander ab, bei schnellen Wechseln kurz bis 19 A, geglättet
  bis 2,1 A.
- **Warum 25 A** (gerechnet): Ein Pack trug nie weniger als 30 % des Stroms, bei 25 A also 7,5 A. Selbst wenn die
  Messungen doppelt so weit auseinanderliegen wie bisher gemessen (4,2 A), bleiben 3,3 A und damit mehr als die
  Schwelle von 3 A. Bei 15 A wären es nur 0,3 A, ein großer Lastsprung ließe ein verbundenes Pack stromlos erscheinen.
- **Im Zweifel verbunden** (gewählt): Im Leerlauf ist kein Urteil möglich. Ein defekter Adapter ist
  wahrscheinlicher als ein abgeschaltetes Pack, und die Annahme führt zur kleineren Ladegrenze.
- **Ersatzwerte**: Für das stumme Pack gilt das ungünstigste sichtbare Pack, gerechnet mit dem eigenen
  Datenblatt. Die Packs stehen zusammen und hängen parallel.

**Beispiel vom 24.12.2026:** Zwei Datenstecker waren zwei Stunden lang abgezogen, die Packs selbst liefen weiter. Der
abgelöste Treiber meldete nach 30 Minuten zwei seiner drei Batterien ab, darunter die für Venus maßgebliche. Venus
sperrte daraufhin Laden und Entladen, bis die Stecker wieder saßen. Der neue Treiber entlädt in diesem Fall weiter mit
höchstens 150 A und lädt noch eine Stunde lang mit halbem Limit.

## Stromgrenze je Pack

| Fall | Grenze | Grundlage |
|---|---|---|
| Normal | 135 A | Die BMS schalten bei 150 A ab, beim Laden nach 30 s, beim Entladen nach 300 s. 10 % Abstand, festgelegt |
| Ein Pack mit eigenem Anschluss an die Sammelschiene ist abgeschaltet | 100 A | gerechnet und festgelegt, siehe unten |
| Zwei Packs sind stumm | 100 A | gewählt, siehe unten |
| Das mittlere Pack ist abgeschaltet | 135 A | gerechnet: über die Verbinder fließen dann nur 33 A |
| Alle zusammen | 300 A | übernommen |

### Warum 100 A, wenn ein Pack an der Sammelschiene ausfällt

Drei Packs liegen parallel. Zwei haben ein eigenes Kabel zur Sammelschiene, das dritte hängt in der Mitte und ist
nur über kurze Packverbinder (4 AWG, etwa 21 mm²) mit den Klemmen der beiden anderen verbunden:

```text
                 Sammelschiene
           50 mm² |         | 25 mm²
   Plus:   Pack 2 +--- + ---+ Pack 1
                  Pack 3 (4 AWG)
   Minus:  Pack 2 +--- - ---+ Pack 1
           25 mm² |         | 50 mm²
```

Pack 1 ist Alt LF304, Pack 2 Neu MB31, Pack 3 Neu LF304. Die Zuordnung ist aus Spannungsmessungen erschlossen, am Kabel
aber nicht nachgesehen.

- „Abgeschaltet“ heißt: Das Pack trennt **innen**, durch sein BMS oder seinen Automaten. Seine Klemmen und Kabel
  bleiben Teil des Netzes.
- Im Normalbetrieb speist jedes Pack in seine eigenen Klemmen. Die Verbinder tragen dann nur einen Teil des Stroms
  des mittleren Packs.
- Fällt Pack 1 oder 2 weg, muss sich der Strom neu verteilen. Er bevorzugt das 50-mm²-Kabel, und das sitzt auf
  einer Seite an den Klemmen des abgeschalteten Packs. Der Strom des mittleren Packs läuft dort fast ganz über
  einen Verbinder, dazu kommt ein Teil des Nachbarpacks.

Gerechnet aus Kabellängen, Querschnitten und 0,2 mΩ Übergangswiderstand je Kabel:

| Zustand | Strom je Pack | 50 mm² | 25 mm² | 4 AWG |
|---|---|---|---|---|
| alle Packs, 300 A | 100 A | 188 A | 114 A | 88 A |
| Pack 1 oder 2 aus | 135 A | 192 A | 125 A | **145 A** |
| Pack 1 oder 2 aus | 100 A | 142 A | 93 A | **107 A** |
| Pack 3 aus | 135 A | 168 A | 102 A | 33 A |

**Kein Automat schützt diese Verbinder.** Die Automaten sitzen in den Packs, also hinter den Klemmen, und lösen
erst über 200 A aus. Der Verbinder könnte mit 145 A dauerhaft überlastet sein, ohne dass etwas abschaltet. Deshalb
begrenzt der Treiber.

**Maßstab sind 60 °C Leitertemperatur bei 30 °C Luft** (gewählt, der Betreiber will deutlich unter der Kabelgrenze
bleiben). Die Isolierung der Verbinder verträgt 200 °C, aber sie ist nicht das schwächste Glied: Die Kabelschuhe
leiten die Wärme in die Packklemmen und den Sicherungsautomaten dahinter, und ein warmer Automat löst früher aus.

Gerechnet für eine einzelne Leitung in ruhiger Luft (Konvektion und Strahlung, Außendurchmesser 9,5 bis 12 mm):

| Strom im Verbinder | Leiter bei 20 °C Luft | bei 30 °C Luft | bei 40 °C Luft |
|---|---|---|---|
| 88 A (Normalbetrieb mit 300 A) | etwa 40 °C | etwa 50 °C | etwa 60 °C |
| **107 A** | 47 bis 49 °C | **57 bis 59 °C** | 67 bis 69 °C |
| 145 A | 70 bis 73 °C | 80 bis 83 °C | 90 bis 93 °C |

60 °C sind bei 30 °C Luft mit 109 bis 112 A erreicht, 100 A je Pack passen also. Mit denselben Annahmen kommen die
Zuleitungen im Normalbetrieb mit 300 A ebenfalls auf höchstens etwa 60 °C. Schlechte Kontakte an den Kabelschuhen sind
nicht enthalten und nur mit einer Messung unter Last zu finden. Der Preis der Grenze ist klein: Zwei Packs liefern
zusammen immer noch etwa 170 bis 200 A.

Die Regel gilt getrennt für Laden und Entladen, denn ein BMS kann auch nur eine Richtung sperren. Bei einem stummen
Pack greift sie erst, wenn es nachweislich stromlos ist, also nach etwa einer Minute mit mindestens 25 A. So schnell
wird das Kabel nicht heiß, seine Zeitkonstante liegt gerechnet bei etwa 9 Minuten.

**Zwei stumme Packs:** Bekannt ist nur ihr gemeinsamer Strom. Hat eines davon zusätzlich intern abgeschaltet, fällt das
nicht auf, und der Verbinder bekäme 145 A. Deshalb gelten die 100 A dann vorsorglich. `tests/test_kabelstroeme.py`
fährt alle Kombinationen stummer und abgeschalteter Packs an ihre Grenze und rechnet die Kabelströme nach.

## Vom Pack zur ganzen Batterie

Venus kennt nur eine Grenze für alle. Sie ist der Gesamtstrom, bei dem das **erste** Pack seine eigene Grenze
erreicht: `min(Grenze des Packs / Anteil des Packs)`. Durch drei zu teilen wäre falsch, denn der Strom verteilt sich
ungleich:

| Lage (gemessen) | Neu MB31 | Alt LF304 | Neu LF304 |
|---|---|---|---|
| Laden über 80 A | 35 % | 33 % | 33 % |
| Entladen mit 30 bis 80 A | 39 % | 30 % | 31 % |

Beim Laden trägt Neu LF304 von 90 bis 96 % Ladestand etwa 41 % und darüber etwa 47 %.

- Der Treiber misst die Anteile laufend, sobald mindestens 20 A fließen, geglättet über 30 s (gewählt).
- Bis 60 s gemessen sind, gilt der Gleichanteil mit 20 % Zuschlag (gewählt).
- Nach einer Pause unter 20 A zählen neue Werte nur mit der Zeit, die sie gemessen wurden. Anfangs verdrängte der erste
  Wert nach der Pause die ganze Messung. Bei einem Lastsprung ist er schief, weil die Packs nicht gleichzeitig antworten:
  Am 25.12.2026 fiel die Entladegrenze dadurch kurz von 300 auf 248 A.
- Eine Messung gilt höchstens eine Stunde weiter (gewählt), denn die Aufteilung hängt vom Ladestand ab.
- Ändert sich, welche Packs Strom führen, beginnt die Messung neu.
- Stumme Packs zählen als eine Gruppe. Ihr Strom ist der Unterschied zwischen MultiPlus und sichtbaren Packs.
  Zusammen bekommen sie nur die Grenze **eines** Packs, weil womöglich nur noch eines davon Strom führt.

Sperrt ein BMS das Laden, laden die übrigen Packs weiter. Der abgelöste Treiber meldete für das Pack 0 A.

## Lade- und Entladekennfeld

| Zelle | Quelle | Laden | Entladen | Größe |
|---|---|---|---|---|
| LF304 | EVE PBRI-LF304-D06-01, Version E | Tabelle 9 | Tabelle 12 | C-Rate nach Temperatur und Ladestand |
| MB31 | EVE PBRI-MB31-D06-01, Version A | Tabelle 5 | Tabelle 7 | Leistung nach Temperatur, für jeden Ladestand |

Für beide Richtungen gelten dieselben Regeln:

- **20 % Reserve** (festgelegt) für Fehler bei Ladestand, Temperatur und Aufteilung.
- **Geprüft am 25.12.2026:** Alle Tabellen stimmen Wert für Wert mit den Datenblättern überein.
- **Interpoliert** (festgelegt). Vorher galt die strengere Nachbarzeile. Bei 20 °C und über 90 % Ladestand war das
  die 10-°C-Zeile, die Ladegrenze fiel dadurch grundlos von 210 auf 88 A.
- **Spalte „100 %“ fehlt mit Absicht.** Sie verbietet das Laden. Meldet ein BMS zu früh 100 %, käme die Anlage nie
  zur echten Vollladung, die den Ladestand neu abgleicht. Das Ladeende regelt die Ladespannung.
- **Ungünstigster Fühler:** Kälte und Hitze begrenzen beide, deshalb zählt der kleinste Strom aus beiden Fühlern.
- **Abgeschnittene Grade** (gemessen): 18,7 °C kommt als 18 an. Gerechnet wird mit beiden Enden, also 18 und 19 °C.
  Bei angezeigten 0 °C kann die Zelle knapp unter null liegen, MB31 darf dann nicht laden.

**Entladen bei Kälte:** Bis zum 25.12.2026 galt die Kennlinie des abgelösten Treibers. Sie senkte die Grenze unter 10 °C
und sperrte bei 0 °C ganz. Die Datenblätter erlauben bei 0 °C noch 1 C (LF304, ab 20 % Ladestand) und 0,5 P (MB31), das
sind auch mit 20 % Reserve mindestens 120 A je Pack. LF304 darf unter 10 % Ladestand weniger, bei 5 % und 25 °C noch 92 A.
Die Spalte „0 %“ fehlt aus demselben Grund wie beim Laden die Spalte „100 %“: Ein falsch gezählter Ladestand soll die
Batterie nicht sperren. Das Entladeende regelt die Zellspannung.

Neu MB31 darf dadurch auch bei Wärme nur noch etwa 121 statt 135 A abgeben. Bei einem Anteil von 39 % bleiben es für die
ganze Batterie trotzdem 300 A.

## Zellspannung und Temperatur

| Regel | Werte | Grundlage |
|---|---|---|
| Laden nach höchster Zelle | bis 3,45 V voll, bei 3,50 V 5 %, ab 3,55 V 0 A | übernommen |
| Entladen nach niedrigster Zelle | ab 3,13 V voll, bei 3,12 V 6 %, ab 3,00 V abwärts 0 A | übernommen |
| Entladen bei Hitze | bis 40 °C voll, ab 50 °C 0 A, dazwischen linear | übernommen, strenger als das Datenblatt |

Grenzen sinken sofort und steigen mit höchstens 3 A/s, die Ladespannung mit 0,01 V/s (gewählt). Sonst schwingt die
Regelung: Weniger Strom senkt die Zellspannung, das gibt mehr Strom frei, und die Zellspannung steigt wieder.

## Ladespannung

Höchstens 55,2 V, das sind 3,45 V je Zelle (festgelegt). Das stimmt aber nur im Mittel. Liegt die höchste Zelle vor
dem Mittel ihres Packs, sinkt die Ladespannung so weit, dass diese Zelle bei 3,45 V endet. Beispiel: 5 mV Vorsprung
ergeben 55,12 V. Unter 53,2 V geht es nicht, das ist die bisherige Erhaltungsspannung.

## Gemeldete Spannung

Mit DVCC und Shared Voltage Sense gleicht Venus den Leitungsverlust mit dieser Spannung aus. Ist sie zu **niedrig**,
hebt Venus die Ladespannung an. Gefährlich ist also ein eingefrorener, zu kleiner Wert. Daraus folgen die Regeln
(festgelegt):

1. Antworten alle drei Packs, gilt das Pack mit der höchsten Spannung.
2. Fehlt eines, gilt die Spannung des MultiPlus, aber nie weniger als das höchste sichtbare Pack. Beim Laden zeigt
   der MultiPlus immer mehr an als die Packs (gemessen bis 0,41 V bei 135 A), beim Entladen weniger.
3. Dasselbe gilt ab 0,6 V Unterschied, denn so viel erklärt kein Leitungsverlust.

## Ladestand

Mittel nach Kapazität. Ein stummes Pack bekommt die mittlere Änderung der sichtbaren Packs, damit der Wert beim
Verstummen nicht springt. Nachweislich getrennte Packs zählen nicht mit, auch nicht bei der Kapazität.

## Absturz

Unerwartete Fehler beenden den ganzen Prozess, und der Dienstverwalter von Venus startet ihn neu. Weiterlaufen wäre
schlimmer: Die Batterie bliebe mit eingefrorenen Werten auf dem Bus. Der Treiber meldet sich erst an, wenn ein Pack
geantwortet hat.

Hängt der Treiber, ohne abzustürzen, beendet ihn der Kernel nach 15 s (`signal.alarm`, gewählt).

Der Treiber fragt keine Geräte im Netzwerk. Der abgelöste holte in jeder Abfrage zwei Werte von Home Assistant, ohne
Zeitlimit. Am 24.12.2026 standen beim Wechsel einer IPv6-Adresse zweimal alle drei Abfragen, 11 s und 20 s lang,
sehr wahrscheinlich aus diesem Grund.
Wer Vorgaben aus Home Assistant braucht, setzt sie direkt in Venus.

## Welche Ausfälle getestet sind

| Ausfall | Test |
|---|---|
| Ein oder zwei Packs verstummen und kommen zurück | `tests/integration`, `tests/test_batterie.py` |
| USB-Adapter abgezogen und wieder angesteckt, Adapter vertauscht | `tests/integration` |
| Antwort abgeschnitten, verfälscht, Rauschen, zu spät | `tests/integration`, `tests/test_telegramm.py` |
| MultiPlus-Dienst verschwindet | `tests/integration` |
| Treiber beendet und neu gestartet, D-Bus beendet oder hängt | `tests/integration` |
| Jede Kombination stummer und abgeschalteter Packs an der Stromgrenze | `tests/test_kabelstroeme.py` |

`tests/integration` startet dafür den echten Treiber an simulierten Anschlüssen und einem eigenen D-Bus, auch in GitHub
Actions. Nicht abgedeckt sind echte USB-Adapter und das Verhalten von Venus selbst.

## Noch offen

- **Rückkopplung bei Shared Voltage Sense:** Zeigt der MultiPlus nach dem Einschalten die gemeldete Spannung statt
  seiner eigenen, bestätigte sich Regel 2 selbst. Das muss vor dem Einschalten von DVCC geklärt sein.
- **Verhalten von Venus mit DVCC**, wenn der Treiber ganz verschwindet.
