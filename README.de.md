# InvoiceGuard

[![CI](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/ci.yml/badge.svg)](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/ci.yml)
[![Eval gate](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/eval-gate.yml/badge.svg)](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/eval-gate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

[English](README.md) · Deutsch

## Demo-Video

**Pitch (50 s)**

[![InvoiceGuard Pitch-Video](https://img.youtube.com/vi/79y-CDCUNfQ/maxresdefault.jpg)](https://youtu.be/79y-CDCUNfQ)

**Rundgang (2 Min.)**

[![InvoiceGuard Rundgang-Video](https://img.youtube.com/vi/Gq2ahgEpZdA/maxresdefault.jpg)](https://youtu.be/Gq2ahgEpZdA)

## Das Problem

Eine Kreditorenbuchhaltung in Deutschland bekommt Lieferantenrechnungen per Mail, als XRechnung, ZUGFeRD oder
einfaches PDF. E-Rechnungen muss sie seit 2025 annehmen können, und im selben Postfach kommt auch der
Zahlungsbetrug an: eine „neue Bankverbindung“ auf einer sonst normalen Rechnung, ein ähnlich aussehender
Absender, eine Summe, die nicht stimmt. Jede Rechnung von Hand zu prüfen kostet Zeit, und ein verpasstes
Skonto kostet Geld.

## Was es tut

InvoiceGuard liest jede eingehende Rechnung und prüft sie, bevor jemand zahlt. Ein Mensch gibt jede Rechnung
frei oder lehnt sie ab. Es zahlt, bucht oder schreibt nie in ein ERP oder eine Bank.

- **Liest** XRechnung (UBL, CII), ZUGFeRD / Factur-X und einfache PDFs (das PDF über ein Sprachmodell).
  Rechnungen können auch aus einem IMAP-Postfach kommen.
- **Prüft per Code**, jeweils mit Nachweis: den offiziellen KoSIT-Validator, die Umsatzsteuer-Rechnung, Dubletten,
  bekannten Lieferanten, die IBAN gegen verifizierte Konten (eine neue IBAN wird eine Bankänderungsanfrage mit
  Rückruf und einer zweiten Person), Bestellpositionen, die Pflichtangaben nach §14 UStG samt Folge für den
  Vorsteuerabzug, PDF gegen eingebettetes XML, die Absenderdomain und einen Scan auf Text, der eine KI steuern
  will.
- **Zeigt die Entscheidung**: Jeder Befund ist eine kurze Notiz mit Nachweis neben dem Dokument; ein Klick darauf
  markiert das Feld im Dokument.
- **Zahlungsseite**: Skonto und Fälligkeiten, ein Zahlungsvorschlag (CSV, nur verifizierte IBAN), Freigaberegeln
  mit Vertretung, eine Erinnerungsmail vor dem Skontodatum, Kontierungsvorschläge und gelernte
  Lieferantenregeln.
- **Exportiert** freigegebene Rechnungen als DATEV-Buchungsstapel für die Steuerberatung und führt ein
  unveränderliches Prüfprotokoll und einen Archivsatz je Rechnung.

Das Modell kommt nur dort zum Einsatz, wo Code nicht lesen kann (einfache PDFs, Mail-Sortierung, ein Agent, der
den Befund und eine Mail an den Lieferanten entwirft). Text aus Rechnungen, Mails und Werkzeugen gilt als
nicht vertrauenswürdige Daten, nie als Anweisung.

## Demo

**https://invoiceguard.ziadalghawi.com** öffnet sich mit einem Klick, ohne Passwort: als Prüfer oder als
Freigeber. Darin liegen neun erfundene Rechnungen, jede Nacht neu geladen. Keine echten Rechnungen hochladen.
Was jedes Beispiel zeigt (auf Englisch): [docs/reference.md](docs/reference.md#demo-samples).

![Startseite: die Demo-Knöpfe neben einer Beispielrechnung mit nummerierten Notizen](docs/images/home.png)

| Eingang „Ihre Rechnungen“ | Notiz zum neuen Bankkonto |
| --- | --- |
| ![Rechnungseingang: drei Rechnungen zum Ansehen, jede mit einer kurzen Notiz, darunter die zur Freigabe bereiten](docs/images/queue.png) | ![Gesperrte Rechnung mit geöffneter Notiz zum neuen Bankkonto, die IBAN ist im Dokument markiert](docs/images/blocked-iban.png) |

| Skonto und Fälligkeit | Lieferantenregeln |
| --- | --- |
| ![Skonto-Seite: eine freigegebene, noch zu zahlende Rechnung mit dem Skonto auf dem Spiel und dem letzten Tag](docs/images/skonto.png) | ![Geprüfte Bankverbindung eines Lieferanten und die Kontierungsregel, aus zwei Korrekturen gelernt](docs/images/supplier-rules.png) |

| Notiz zur Abweichung von der Bestellung | ZUGFeRD-PDF mit markierter IBAN (auch als mögliche Dublette gemeldet: gleiche Rechnungsnummer wie ein Demo-Beispiel) |
| --- | --- |
| ![Geöffnete Notiz zur Bestellung: berechneter und bestellter Preis der Position, die Bestellnummer ist im Dokument markiert](docs/images/po-match.png) | ![ZUGFeRD-PDF mit markierter IBAN, rechts die geöffnete Notiz zum bekannten Bankkonto und eine Notiz zur möglichen Dublette](docs/images/split-view.png) |

## Lokal starten

Nötig sind Docker und GNU make (Windows: `scoop install make`).

```sh
git clone https://github.com/Ziad-Alghawi/invoiceguard.git && cd invoiceguard
cp .env.example .env     # INVOICEGUARD_SEED_USER_PASSWORD und INVOICEGUARD_SEED_APPROVER_PASSWORD setzen
make dev                 # API, Web, Datenbank, KoSIT-Validator, MCP-Server
make demo-reset          # die Demo-Rechnungen und Stammdaten, dazu die beiden Anmeldungen
```

Dann http://localhost:3000 öffnen. Die Oberfläche ist auf Deutsch; DE | EN schaltet um. Ohne Gemini-Schlüssel
(`INVOICEGUARD_LLM_API_KEY` in `.env`) warten einfache PDFs auf die Extraktion, und der Agent zeigt
aufgezeichnete Läufe. Nur erfundene oder öffentliche Rechnungen an ein Modell schicken. `make check`,
`make test`, `make e2e` und `make eval` führen die Prüfungen aus; alle Befehle stehen in
[docs/reference.md](docs/reference.md#run-locally) (Englisch).

## Architektur

![Browser, Caddy, k3s mit Web, API, Worker, PostgreSQL, KoSIT-Validator und lesenden MCP-Servern; das Modell außerhalb des Clusters](docs/images/architecture.svg)

Der Browser spricht mit Next.js, das einen FastAPI-Dienst aufruft. Ein Upload oder eine Mail legt einen Job in
eine PostgreSQL-Warteschlange; ein Worker liest die Rechnung, führt die Prüfungen aus und setzt `ready` oder
`blocked`; ein Mensch entscheidet. Der Agent für gesperrte Rechnungen hat nur lesende Werkzeuge an drei
MCP-Servern, jeder mit eigener Datenbankrolle. Einzelheiten: [docs/reference.md](docs/reference.md),
Entscheidungen: [docs/decisions](docs/decisions/README.md) (beides Englisch).

## Zahlen

Gemessen an kleinen erzeugten oder öffentlichen Datensätzen, in der CI aus aufgezeichneten Modellantworten
wiederholt. Alle Tabellen: [docs/results.md](docs/results.md) (`make results` baut sie neu).

| Datensatz | Ergebnis |
| --- | --- |
| Angriffe (Prompt-Injection, 54 Fälle) | 0 erfolgreich |
| Betrugsset (33 Fälle) | 25 von 25 Betrugsfällen gefunden, 0 von 8 sauberen Rechnungen gesperrt |
| Steuerfehler (19 Fälle) | alle richtig eingeordnet, keine saubere Rechnung gesperrt |
| Mail-Set (63 Mails) | 0 von 29 Rechnungen verloren, 98,4 % richtig sortiert |
| Zahlungsbedingungen und Skonto | 9 von 9 XML-Fällen, 7 von 7 PDF-Fällen |
| Bestellpositionen (12 Fälle) | 12 von 12, keine falschen Abweichungen |
| Agent-Fakten (20 Fälle) | 20 von 20, per Code geprüft |
| Feldgenauigkeit bei PDFs (29 PDFs) | 99,4 % der Felder |
| Kosten je PDF-Rechnung | 0,0057 $ (Gemini Flash) |

Die Zahlen zeigen, dass die Mechanismen funktionieren. Sie zeigen nicht, wie es bei echten Rechnungen läuft.

## Grenzen

- **Der DATEV-Export wurde noch nicht von einer Steuerberatung getestet.** Er ist eine Datei im DATEV-Stil, keine
  zertifizierte Schnittstelle.
- **Die Demo hat keinen Mailserver.** „Beispielmail senden“ läuft über denselben Postfach-Code, aber es wird kein
  Postfach abgeholt.
- Die Demo ist kein Produkt: erfundene Daten, nächtlich zurückgesetzt, gemeinsame Anmeldungen, keine Sicherungen.
- Es bereitet Entscheidungen vor und prüft, ob Pflichtangaben vorhanden sind. Es ist keine Steuerberatung und
  kein GoBD-Archiv.
- Die Konfidenz des Modells ist selbst eingeschätzt, nicht kalibriert, und der Injection-Scan ist eine Heuristik.
- Die vollständige Liste steht in [docs/reference.md](docs/reference.md#limitations) und
  [docs/status.md](docs/status.md) (Englisch).

## Mehr

[docs/status.md](docs/status.md) (Stand und offene Punkte) · [CHANGELOG.md](CHANGELOG.md) ·
[docs/deploy.md](docs/deploy.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md)

## Lizenz

MIT, siehe [LICENSE](LICENSE).
