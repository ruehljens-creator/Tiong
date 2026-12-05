# Tiong – Handbuch

Stand: Entwicklungsfassung 0.1.0. Was noch fehlt, steht am Ende unter „Was diese Fassung noch nicht kann“.

## Wozu Tiong da ist

Tiong ersetzt in Pro Tools die Stimme eines O-Tons durch eine Ersatzstimme, damit die Person, die spricht, nicht erkannt wird. Alles geschieht auf diesem Rechner. Tiong baut keine Verbindung ins Netz auf, und das Betriebssystem verhindert jede solche Verbindung.

Tiong verändert nie den O-Ton selbst. Das Original bleibt in deiner Session, und es verlässt den Session-Ordner nicht.

## Was du brauchst

- Pro Tools 2026.4 oder neuer, mit geöffneter Session.
- Den O-Ton auf einer Mono- oder Stereo-Audiospur.
- Eine markierte Stelle von höchstens 10 Minuten.
- Pro Tools muss gestoppt sein, wenn Tiong das Ergebnis einsetzt. Läuft die Wiedergabe, wartet Tiong. Tiong stoppt die Wiedergabe nie selbst.

## Installieren

Es gibt zwei Fassungen: `Tiong-…-intel.dmg` für Macs mit Intel-Prozessor und `Tiong-…-apple-silicon.dmg` für Macs mit M1 und neuer. Welchen Prozessor dein Mac hat, steht unter Apple-Menü › „Über diesen Mac“.

Besteht dein Download aus zwei Dateien (`….dmg` und `….002.dmgpart`), lege beide in denselben Ordner; macOS setzt sie beim Öffnen der `.dmg`-Datei selbst zusammen.

1. Öffne das DMG und ziehe „Tiong“ auf „Programme“.
2. Öffne Tiong beim ersten Mal mit gedrückter ctrl-Taste: Klick auf Tiong › „Öffnen“ › „Öffnen“. Tiong ist noch nicht von Apple beglaubigt. Erscheint nur „Tiong kann nicht geöffnet werden“, wähle Systemeinstellungen › Datenschutz & Sicherheit › „Dennoch öffnen“.
3. Alles, was Tiong braucht, steckt in der App (rund 3 GB). Die Installation geht ohne Internet, und Tiong lädt nie etwas nach.

Zum Entfernen legst du Tiong in den Papierkorb. Einstellungen und Protokolle liegen unter `~/Library/Application Support/Tiong`, `~/Library/Caches/Tiong` und `~/Library/Logs/Tiong`; diese Ordner kannst du ebenfalls löschen.

## In fünf Schritten

1. Markiere in Pro Tools die Stelle mit dem O-Ton, zum Beispiel durch Klick auf den Clip. Welche Spuren ausgewählt sind, spielt keine Rolle; es zählt nur die markierte Region.
2. Wähle in Tiong eine Ersatzstimme. Mit „Vorhören“ hörst du, wie sie klingt.
3. Wähle den Weg: A wandelt die Stimme um, B spricht den Text neu.
4. Wähle, wohin das Ergebnis kommt: auf eine neue Spur direkt unter dem O-Ton oder auf die Spur des O-Tons.
5. Drücke „Verfremden“. In Weg B prüfst du danach den Text und gibst ihn frei.

Oben im Fenster steht immer, ob Pro Tools verbunden ist und ob die Netzsperre aktiv ist.

## Die zwei Wege

### Weg A: Stimme umwandeln

Die Aufnahme bleibt, wie sie ist, nur die Klangfarbe der Stimme wird ersetzt. Das Ergebnis ist auf das Sample genau so lang wie die markierte Stelle.

- **Schützt:** die Klangfarbe der Stimme.
- **Schützt nicht:** Wortwahl, Dialekt und Akzent, Sprechmelodie und Tempo, Pausen und Atmer.

Wer die Person gut kennt, kann sie an ihrer Art zu sprechen weiter erkennen. Nimm Weg A, wenn jede Silbe an ihrer Stelle bleiben muss und dieser Schutz reicht.

### Weg B: Transkript neu sprechen

Tiong schreibt mit, was gesagt wird. Du prüfst und änderst den Text. Danach spricht die Ersatzstimme ihn neu.

- **Schützt:** Klangfarbe, Sprechmelodie und Tempo, Pausen und Atmer, Dialekt und Akzent in der Aussprache.
- **Schützt nicht:** Wortwahl und Inhalt, soweit du sie im Transkript nicht änderst.

Vor der Freigabe wählst du die Länge der neuen Fassung. In beiden Fällen spricht Tiong jeden Abschnitt des Transkripts einzeln neu und hält die Pausen des Originals ein.

- **So lang wie die markierte Stelle** (Voreinstellung): Das Ergebnis ist auf das Sample genau so lang wie das Original. Die Ersatzstimme spricht im Tempo der Person im Original, und jeder Satz beginnt dort, wo er im Original beginnt. Von Satz zu Satz ändert sich das Tempo höchstens leicht, damit es natürlich klingt. Ist ein Satz länger als im Original, rückt der nächste etwas nach; die Pausen danach gleichen das wieder aus. Muss das Tempo deutlich verändert werden oder beginnt ein Satz mehr als zwei Sekunden zu spät, sagt Tiong dir das. Kürze dann den Text oder wähle die natürliche Sprechlänge.
- **Natürliche Sprechlänge:** Tiong verändert das Tempo nicht. Das Ergebnis kann deshalb länger oder kürzer sein als die markierte Stelle; Tiong sagt dir, um wie viel.

Löschst du den Text eines Abschnitts, bleibt die Stelle still. Tiong merkt sich deine Wahl.

## Ersatzstimmen und Vorhören

Es gibt 24 Stimmen: „Weiblich 1“ bis „Weiblich 12“ und „Männlich 1“ bis „Männlich 12“. Innerhalb jeder Gruppe sind sie von der höchsten zur tiefsten Stimmlage geordnet, benachbarte Nummern klingen also ähnlich. Alle sind trocken, also ohne Raum und Hall. Jede Stimme ist künstlich, ein Sprachmodell hat sie aus einer Beschreibung erzeugt. Hinter keiner steht die Aufnahme eines bestimmten Menschen. Kinderstimmen gibt es nicht.

Die Stimmen stehen in einer Liste. Klicke in die Liste und gehe mit Pfeil hoch und Pfeil runter durch die Stimmen. Ist „Beim Wechseln vorhören“ eingeschaltet (Voreinstellung), spielt jede Stimme sofort an, sobald du sie auswählst. Wer schnell weiterblättert, hört nur die Stimme, bei der er stehen bleibt.

Mit dem Kästchen „Favorit“ hinter einer Stimme markierst du Stimmen, die du oft brauchst. Favoriten stehen oben in der Liste unter „Favoriten“. Die Markierung bleibt gespeichert, bis du das Häkchen wieder entfernst.

„Vorhören“ (Befehl-P) spielt die Probe der gewählten Stimme noch einmal über die Tonausgabe dieses Rechners. Ein zweiter Druck hält sie an. Vorgehört wird die Ersatzstimme, nicht das fertige Ergebnis.

Tiong prüft vor jedem Auftrag, ob die Ersatzstimme der Stimme im O-Ton gleicht, und bricht dann ab. Bei sehr kurzen Stellen (unter einer Sekunde) kann Tiong das nicht prüfen und sagt es dir.

## Klang der Ersatzstimme (Weg B)

Unter Einstellungen › „Klang der Ersatzstimme (Weg B)“ stellst du zwei Regler ein. Sie gelten für alle neuen Aufträge in Weg B, auf Weg A wirken sie nicht.

- **Lebendigkeit:** Mehr Lebendigkeit bringt mehr Sprachmelodie, aber auch eher Ausreißer in der Tonhöhe, die künstlich wirken. Weniger klingt gleichmäßiger, aber eher maschinell.
- **Ausdruck:** Wie stark die Stimme betont. Viel Ausdruck kann übertrieben klingen.

Die Mitte (50 Prozent) ist die empfohlene Einstellung. Ändere in kleinen Schritten und höre das Ergebnis gegen. Mit „Auf die Mitte zurücksetzen“ kommst du zur Empfehlung zurück. Die Regler lassen sich auch mit den Pfeiltasten bedienen.

## Transkript prüfen und freigeben (Weg B)

Nach der Erkennung zeigt Tiong den Text in Abschnitten. Vor jedem Abschnitt steht die Stelle in der Session.

- Lies jeden Abschnitt. Die Erkennung macht Fehler, vor allem bei Dialekt und Namen.
- Ändere Formulierungen, an denen man die Person erkennen könnte: Lieblingswörter, Orte, Namen, Berufsbezeichnungen.
- Was im Feld steht, wird gesprochen. Ein leerer Abschnitt wird ausgelassen.
- Mit „Freigeben und neu sprechen“ (Befehl-Umschalt-Eingabe) geht es weiter. Ohne deine Freigabe spricht Tiong nichts.
- Nach der Freigabe lässt sich der Text nicht mehr ändern.

Ein Transkript, an dem 30 Minuten lang niemand arbeitet, verwirft Tiong zum Schutz der Quelle. Der Auftrag endet dann, die Session bleibt unverändert. Unter dem Text steht, wie viel Zeit bleibt. Solange du tippst, beginnt die Frist immer wieder neu. Mit „Frist verlängern“ (Befehl-Umschalt-F) beginnt sie auch ohne Änderung neu. Zwei Minuten vor Ablauf erscheint der Hinweis zusätzlich oben im Fenster.

Solange das Transkript sichtbar ist, bittet Tiong das System, das Fenster aus Bildschirmfotos und Bildschirmfreigaben herauszuhalten. Verlass dich nicht allein darauf: Teile deinen Bildschirm nicht, während ein Transkript offen ist. Text, den du aus dem Transkript kopierst, bleibt auf diesem Rechner und wird aus der Zwischenablage gelöscht, sobald das Transkript geschlossen ist.

Namen und Fachwörter, die falsch gesprochen werden, trägst du in den Einstellungen ins Aussprache-Wörterbuch ein. Trage dort keine Namen ein, die die Quelle verraten: Die Liste bleibt auf diesem Rechner gespeichert.

## Wohin das Ergebnis kommt

- **Auf neuer Spur:** Tiong legt direkt unter dem O-Ton eine Spur an, die wie die Quellspur heißt, mit der Endung „.tiong“. Der O-Ton bleibt hörbar; schalte ihn stumm oder lösche ihn, bevor du sendest. Tiong misst danach in Pro Tools nach, ob das Ergebnis samplegenau sitzt.
- **Auf der Spur des O-Tons:** Das Ergebnis überdeckt die markierte Stelle. Ist es kürzer, füllt Tiong den Rest mit Stille, damit vom Original nichts stehen bleibt. Ist es länger, weicht Tiong auf eine neue Spur aus, damit nichts überschrieben wird. Hier kann Tiong nicht nachmessen; höre die Stelle gegen.

In beiden Fällen liegt das Original weiter in der Clipliste und in den Audiodateien der Session. Wenn die Session das Haus verlässt, musst du es dort selbst entfernen.

Das Einsetzen kannst du in Pro Tools mit „Rückgängig“ zurücknehmen.

## Weiterarbeiten, während Tiong rechnet

Beim Start merkt sich Tiong Spur und Position der markierten Region und holt den Bereich aus Pro Tools. Danach kannst du in Pro Tools weiterarbeiten: andere Clips markieren, schneiden, abspielen. Das Ergebnis kommt immer an die Stelle, die beim Start markiert war. Tiong verändert deine Spurauswahl und deine Markierung nicht.

Läuft die Wiedergabe, wenn das Ergebnis fertig ist, wartet Tiong und zeigt „Bitte stoppe die Wiedergabe in Pro Tools“. Sobald du stoppst, setzt Tiong das Ergebnis ein. Bis dahin kannst du den Auftrag abbrechen. Nach 30 Minuten Wiedergabe gibt Tiong auf und verwirft das Ergebnis.

Reicht die markierte Region über mehrere Spuren, nimmt Tiong die, auf der in der Region Ton liegt. Liegt auf mehreren Ton, bittet Tiong dich, den O-Ton nur auf seiner Spur zu markieren.

## Hinweise nach dem Auftrag

- **Leiser als das Original:** Das Original ist oft dichter ausgesteuert als die neue Stimme. Damit nichts übersteuert, senkt Tiong ab und nennt den Wert. Gleiche den Pegel am Clip an.
- **Tempo stark verändert:** nur in Weg B mit „So lang wie die markierte Stelle“. Die Ersatzstimme spricht von Natur aus deutlich schneller oder langsamer als die Person im Original; Tiong hat ihr Tempo angepasst. Das kann hörbar sein. Kürze den Text oder wähle „Natürliche Sprechlänge“.
- **Abschnitt nicht sauber gesprochen:** nur in Weg B. Die Ersatzstimme hat bei einem Abschnitt nicht aufgehört zu sprechen. Tiong versucht es dann von selbst noch zweimal. Klappt es nicht, setzt Tiong nichts ein. Versuche es erneut, nimm eine andere Stimme oder teile den Abschnitt im Transkript anders auf.
- **Satz beginnt später als im Original:** nur in Weg B. Die Sätze davor sind länger als im Original. Kürze dort den Text, wenn es stört.
- **Debugprotokoll:** Unter Hilfe › „Debugprotokoll im Finder zeigen“ findest du ein ausführliches Protokoll der letzten Stunde (Schritte, Zeiten, Längen, Tempo). Es enthält keinen Wortlaut, keine Spur- und Sessionnamen und keinen Ton. Älteres löscht Tiong selbst. Bei einem Fehler kannst du die Datei weitergeben.
- **Mit Stille aufgefüllt** oder **auf neue Spur ausgewichen:** siehe oben.
- **Position nicht nachgemessen:** Höre die Stelle gegen.

## Wenn etwas nicht geht

Jede Meldung sagt, was passiert ist, ob die Session verändert wurde und was du tun kannst. Die häufigsten Fälle:

- **Pro Tools antwortet nicht:** Meist ist in Pro Tools ein Dialogfenster offen. Schließe es und versuche es erneut.
- **Es ist keine Spur oder kein Bereich markiert, oder mehrere Spuren:** Markiere genau eine Audiospur und einen Bereich.
- **Die Wiedergabe läuft beim Start:** Stoppe sie und starte den Auftrag neu. Läuft sie erst, wenn das Ergebnis fertig ist, wartet Tiong (siehe „Weiterarbeiten, während Tiong rechnet“).
- **Die Ersatzstimme klingt wie die Stimme im O-Ton:** Wähle eine andere Stimme. Die Meldung kommt auch, wenn die Stelle schon mit dieser Stimme verfremdet ist. Mache dann zuerst das Einsetzen in Pro Tools rückgängig.
- **Ausgang unbekannt:** Pro Tools hat beim Einsetzen nicht mehr geantwortet. Tiong weiß dann nicht, ob das Ergebnis eingesetzt wurde. Die Meldung nennt die Spur und den Clip, die du prüfen sollst.
- **Verbindungsversuche nach außen blockiert:** Arbeite nicht weiter und melde das der Technik.
- **Netzsperre nicht aktiv:** Tiong startet dann gar nicht.

Fragt macOS, ob Tiong ein anderes Programm steuern darf, antworte mit „Nicht erlauben“. Tiong braucht das nie.

Einzelheiten für die Technik stehen im Protokoll im Ordner „Library/Logs/Tiong“ in deinem Benutzerordner. Dort stehen keine Inhalte aus dem O-Ton.

## Tastatur

- Verfremden: Befehl-Eingabe
- Abbrechen: Befehl-Punkt
- Freigeben und neu sprechen: Befehl-Umschalt-Eingabe
- Vorhören und Anhalten: Befehl-P
- Weg A und Weg B: Befehl-1 und Befehl-2
- Schrift größer, kleiner, normal: Befehl-Plus, Befehl-Minus, Befehl-0
- Frist verlängern: Befehl-Umschalt-F
- Einstellungen: Befehl-Komma

Die Befehle für den Auftrag stehen in der Menüleiste unter „Auftrag“, die Schriftgröße unter „Darstellung“. Dieses Handbuch und die Lizenzen findest du unter „Hilfe“ und im Fenster über „Einstellungen“. Wohin das Ergebnis kommt und die Farbdarstellung wählst du im Fenster.

Damit du mit der Tabulatortaste alle Bedienelemente erreichst, schalte in den Systemeinstellungen unter „Tastatur“ die „Tastaturnavigation“ ein. In den Textfeldern des Transkripts bringt dich die Tabulatortaste zum nächsten Abschnitt.

## Darstellung und Bedienungshilfen

In den Einstellungen wählst du die Darstellung:

- **Wie das System:** folgt den macOS-Einstellungen.
- **Standard.**
- **Für Rot-Grün-Sehschwäche:** Zustände unterscheiden sich durch Blau und Orange, dazu immer durch Form und Text.
- **Hoher Kontrast.**

Kein Zustand ist nur an der Farbe zu erkennen. Die Schriftgröße stellst du in den Einstellungen oder mit Befehl-Plus und Befehl-Minus ein. VoiceOver sagt Zustandswechsel, Fehler und Warnungen an.

## Bedienung durch andere Programme (MCP-Server)

Über den MCP-Server kann ein anderes Programm Tiong bedienen, zum Beispiel ein Sprachassistent. Er ist nach der Installation aus.

Wenn du ihn einschaltest, warnt Tiong: Was Tiong dem anderen Programm mitteilt, kann den Rechner verlassen, wenn dieses Programm nicht vollständig lokal arbeitet. Solange der MCP-Server an ist, steht das oben im Fenster.

Es gibt zwei Stufen:

- **Steuerung:** Das Programm kann Aufträge starten, abbrechen und den Fortschritt lesen. Es bekommt keinen Wortlaut und keine Namen von Session, Spuren und Clips. Das Transkript gibst du im Tiong-Fenster frei.
- **Inhalte:** Zusätzlich kann das Programm das Transkript lesen, ändern und freigeben und sieht die Namen. Schalte das nur ein, wenn der Assistent nachweislich vollständig auf diesem Rechner läuft. Jede Herausgabe wird protokolliert.

Den Schalter kann nur ein Mensch in Tiong umlegen, nie das andere Programm.

## Datenschutz in Kürze

- Keine Verbindung nach außen, vom Betriebssystem erzwungen.
- Der O-Ton liegt während der Verarbeitung nur im Arbeitsspeicher. Die Datei, die Pro Tools dafür kurz in den Session-Ordner schreibt, löscht Tiong sofort nach dem Einlesen.
- Das Transkript liegt nur im Arbeitsspeicher und wird nach dem Auftrag verworfen.
- Beim Beenden löscht Tiong seine Zwischenordner und Zugangsschlüssel.
- In den Protokollen stehen keine Inhalte und keine Namen aus der Session. Ausnahme: Lehnt Pro Tools einen Befehl ab, steht der Wortlaut dieser Ablehnung im Protokoll, und der kann einen Spurnamen enthalten.

## Technische Beschreibung

### Aufbau

Tiong besteht aus vier Teilen, die alle auf diesem Rechner laufen:

1. **Die App** (dieses Fenster, in Swift geschrieben). Sie enthält keine Fachlogik. Sie startet den Dienst und spricht mit ihm über eine lokale Schnittstelle.
2. **Der Dienst** (Python). Er steuert Pro Tools, führt die Aufträge und bietet die Schnittstelle an (HTTP, nur auf 127.0.0.1).
3. **Der Rechenprozess** (Python mit ONNX Runtime). Hier laufen Stimmumwandlung und Sprachsynthese mit dem Modell Chatterbox Multilingual. Er ist vom Dienst getrennt, damit der Dienst immer antwortet und ein Abbruch sofort wirkt. Nach 10 Minuten ohne Auftrag endet er und gibt seinen Speicher frei (bis 2 GB).
4. **Die Spracherkennung** (whisper.cpp mit dem Modell Whisper large-v3-turbo) als eigener Prozess, nur während Weg B. Das Audio geht über eine Pipe hinein, der Text über eine Pipe heraus; es entsteht keine Datei.

Die App beendet den Dienst, wenn sie endet. Der Dienst beendet sich auch selbst, wenn die App verschwindet.

### Netzsperre

App und Dienst starten sich selbst in einer Sandbox von macOS neu (`sandbox-exec`), die der Kernel durchsetzt. Erlaubt sind nur Verbindungen zum eigenen Rechner. Alle Kindprozesse erben die Sperre; sie gilt damit auch für jede Bibliothek, egal in welcher Sprache sie geschrieben ist.

- Gesperrt sind alle Netzverbindungen nach außen, auch Namensauflösung.
- Gesperrt ist das Schreiben in Ordner, die ein Cloud-Dienst abgleicht (iCloud Drive, CloudStorage, Dropbox, OneDrive, Google Drive, Nextcloud, ownCloud, Box), und der Zugang zu den Übertragungsdiensten des Systems.
- Beim Start probiert Tiong aus, ob die Sperre wirkt: Ein Verbindungsversuch zu einer reservierten Testadresse muss scheitern. Sonst startet Tiong nicht.
- Zusätzlich meldet eine zweite Ebene im Python-Code jeden Verbindungsversuch nach außen im Protokoll und im Fenster. Versuche aus anderem Code blockiert der Kernel ebenfalls, Tiong kann sie aber nicht zählen.

Nicht sperren lässt sich auf diesem Weg das Fernsteuern anderer Programme über Apple Events. Dort fragt macOS den Menschen; siehe „Wenn etwas nicht geht“.

Für die Technik: Die Sperre verhindert nicht, dass ein fehlerhafter Bestandteil den Port der lokalen Schnittstelle zusätzlich im Hausnetz öffnet. Schalte deshalb auf dem Rechner die Firewall von macOS ein.

### Schnittstelle

Alles, was die App kann, geht über die lokale Schnittstelle unter `/v1`. Sie lauscht nur auf 127.0.0.1, auf einem bei jedem Start neu gewählten Port, und verlangt einen Zugangsschlüssel, der bei jedem Start neu erzeugt wird. Port und Schlüssel stehen in Dateien, die nur dein Benutzer lesen kann, und werden beim Beenden gelöscht. Anfragen aus Webseiten weist der Dienst ab.

Die App und der MCP-Server haben verschiedene Schlüssel. Der Schlüssel des MCP-Servers darf nur, was unter „Bedienung durch andere Programme“ steht.

Fehler haben immer dieselbe Form: ein Kennwort, eine Schwere, ein deutscher Satz und die Angabe, ob die Session verändert wurde.

### Ablauf eines Auftrags

1. **Lesen:** Session, Format, markierte Spur und Bereich (PTSL: `GetSessionName`, `GetSessionPath`, `GetSessionSampleRate`, `GetSessionBitDepth`, `GetTrackList`, `GetEditSelection`).
2. **Export:** Pro Tools schreibt die markierte Stelle als Datei in den versteckten Ordner `.tiong-temp` im Session-Ordner (`BounceTrack`). Die Session selbst ändert sich dabei nicht. Tiong liest die Datei ein und löscht sie sofort.
3. **Rechnen:** Weg A wandelt in Abschnitten von höchstens 10 Sekunden um, geschnitten an Pausen. Weg B erkennt den Text, wartet auf deine Freigabe und spricht dann satzweise. Vor der Synthese schreibt Tiong Zahlen, Datumsangaben und Abkürzungen aus.
4. **Ergebnis prüfen:** Leere, fehlerhafte oder viel zu leise Ergebnisse werden nie eingesetzt. Kurze Blenden an Anfang und Ende, Pegelschutz bei −1 dBFS.
5. **Einsetzen:** Vorher prüft Tiong, ob Spur und Markierung noch dieselben sind und der Transport steht. Dann Import in die Clipliste (`ImportAudioToClipList`), bei Bedarf neue Spur (`CreateNewTracks`), Platzieren am ersten Sample der Markierung (`SpotClipsByID`). Im Shuffle-Modus stellt Tiong für diesen Schritt auf Slip und danach zurück. Dieser Schritt lässt sich nicht abbrechen.
6. **Nachmessen:** Bei neuer Spur liest Tiong die Stelle aus Pro Tools zurück und vergleicht sie mit dem Ergebnis.
7. **Aufräumen:** Zwischenordner und Transkript werden gelöscht, auch bei Fehler und Abbruch.

Es läuft immer nur ein Auftrag. Jeder Befehl an Pro Tools hat ein Zeitlimit, jede Rechnung auch.

### Formate

Sessions mit 44,1 bis 192 kHz und 16 Bit, 24 Bit oder 32 Bit Float, Mono und Stereo. Die Modelle rechnen intern mit 24 kHz (Erkennung: 16 kHz); das Ergebnis wird auf die Abtastrate der Session umgerechnet und enthält deshalb oberhalb von 12 kHz nichts.

### Dateien und Ordner

- `Library/Application Support/Tiong`: Modelle, Ersatzstimmen, Einstellungen und während des Betriebs die Zugangsschlüssel.
- `Library/Logs/Tiong`: Protokoll des Dienstes (`backend.log`) und das Protokoll der MCP-Schaltvorgänge und Herausgaben (`audit.log`).
- `Library/Caches/Tiong`: Ausweich-Zwischenordner, falls der Session-Ordner nicht beschreibbar ist.
- Im Session-Ordner: `.tiong-temp`, nur während eines Auftrags.

Alle Dateien, die Tiong anlegt, sind nur für deinen Benutzer lesbar. Speicherabbilder nach einem Absturz sind abgeschaltet.

### Bestandteile

Welche Software in Tiong steckt und unter welchen Lizenzen, steht im Bereich „Lizenzen“.

## Was diese Fassung noch nicht kann

- Tiong ist nicht von Apple beglaubigt; beim ersten Öffnen ist ctrl-Klick › „Öffnen“ nötig.
- Auf Apple Silicon rechnen Stimmumwandlung und Sprachsynthese auf dem Prozessor, nicht auf dem Grafikchip; nur die Spracherkennung nutzt ihn. Ein Test mit Pro Tools auf Apple Silicon steht noch aus.
- Der MCP-Server lässt sich schalten, das Programm dazu fehlt aber noch.
- Das fertige Ergebnis lässt sich vor dem Einsetzen nicht vorhören.
- Die Ersatzstimmen sind brauchbar, aber nicht herausragend. Bei Weg B klingt der Sprechrhythmus stellenweise maschinell, und die Sprachsynthese verändert vereinzelt Wörter. Kinderstimmen gibt es nicht.
- Die Prüfung „Ersatzstimme gleicht dem O-Ton“ ist bei Telefonklang, starkem Rauschen und sehr kurzen Stellen unsicher.
