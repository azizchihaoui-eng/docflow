# DocFlow – KI-gestützte Dokumentenverarbeitung für KMU

DocFlow liest eingehende Geschäftsdokumente (PDF, Scans, Word, Excel), extrahiert die
gewünschten Daten mit einem LLM, **prüft sie deterministisch im Code** und lässt einen Menschen
freigeben, bevor etwas an Buchhaltung, ERP oder einen Workflow (Webhook) weitergeht.

> Demo-Projekt von Aziz Arrahmen Chihaoui für die Bewerbung als *Software Engineer – AI & Business
> Solutions* bei der hiko systems GmbH. Backend in Python/FastAPI, die Architektur ist bewusst
> sprachneutral gehalten und ließe sich nach Go portieren.

![Übersicht](docs/screenshots/uebersicht.png)

## Was es kann

| | |
|---|---|
| **Beliebige Dokumenttypen** | Rechnung, Vertrag, Ausschreibung, Angebot, Bestellung, Kundenanfrage – und eigene Typen. Ein Typ ist ein **Schema als Daten**: ein neuer Anwendungsfall ist Konfiguration, kein Code. |
| **Schema-Assistent** | „Was wollen Sie aus Ihren Dokumenten wissen?“ in normalem Deutsch beschreiben (optional mit Beispieldatei) – die KI entwirft das Schema, ein Mensch prüft und speichert es. |
| **Automatische Typerkennung** | Die KI ordnet jedes Dokument einem Schema zu (mit Begründung und Sicherheit); unsicher → Prüfung. |
| **Lange Dokumente & Scans** | Alle Seiten werden gelesen (mit Seitenangabe pro Feld, „S. 23“ springt im PDF dorthin). Gescannte Seiten liest ein Vision-Modell (OCR). |
| **Rechnungsprüfung mit Agent** | Ein LLM-Agent ruft Prüfwerkzeuge auf (Stammdaten, Duplikate, Beträge, IBAN-Prüfsumme, Vertragsabgleich); **Guardrails im Code** fangen ab, was das Modell vergisst – z. B. eine geänderte IBAN (klassischer Rechnungsbetrug). |
| **Dokumentübergreifend** | Eine Rechnung mit Vertragsnummer wird gegen den Vertrag geprüft („495 € statt vereinbarter 450 €/Monat“). |
| **Prüfregeln** | Eigene Regeln pro Dokumenttyp in der Oberfläche, z. B. „Laufzeit > 24 Monate“ oder „Angebotsfrist in < 14 Tagen“. |
| **Fragen an das Dokument** | Antworten nur aus dem Dokument, mit Seite und wörtlichem Zitat – **der Code prüft, dass das Zitat wirklich im Dokument steht** (Halluzinationsschutz). |
| **Mensch entscheidet** | Prüfseite mit Original und Feldern, Korrektur, Freigabe. Danach CSV-Export je Typ und optional Webhook (n8n, Power Automate, ERP). |
| **Qualität messbar** | Testsatz mit bekannten richtigen Werten, im Code bewertet – pro Modell und „Denk“-Stufe vergleichbar. |
| **Kosten im Griff** | Jeder KI-Aufruf mit Tokens (inkl. „Denken“), Dauer und Kosten protokolliert; Tages- und Monatslimit als harte Kostenbremse. |
| **Sicherheit** | Login mit Rollen, Audit-Log mit Namen, Datenverarbeitung nur in der EU (siehe unten). |

## Demo in 10 Minuten

Die Beispieldateien liegen in [`samples/`](samples) (erzeugt mit `samples/generate_samples.py`).

1. **Upload** (Dokumente → „Automatisch erkennen“): `01`–`04` hochladen.
   - `01` ist korrekt → **Bereit**
   - `02` Rechenfehler (Netto + USt ≠ Brutto) → **Prüfen**
   - `03` **gültige IBAN, aber nicht die aus den Stammdaten** → Betrugswarnung
   - `04` unbekannter Lieferant → **Prüfen**
   - `01` ein zweites Mal → **Duplikat**
2. **Prüfseite** von `03` öffnen: Verlauf (Audit-Log) zeigt jeden Werkzeugaufruf des Agenten und die Guardrails.
3. **Vertrag + Rechnung:** `06` (Wartungsvertrag) und danach `11` hochladen → „Betrag passt nicht zum Vertrag“, beide Dokumente sind verknüpft.
4. **Langes Dokument:** `09` (29 Seiten) → Kündigungsfrist von Seite 23, Vertragsstrafe von Seite 16; „S. 23“ anklicken. Dann fragen: *„Wie lange ist die Kündigungsfrist?“*
5. **Scan, Word, Excel:** `10` (gescannte Rechnung, OCR), `12` (Angebot als .docx), `13` (Bestellung als .xlsx mit zwei Tabellenblättern).
6. **Eigener Anwendungsfall:** „Neues Schema beschreiben“, z. B. *„Aus IT-Rahmenverträgen brauchen wir Dienstleister, Pauschale, Laufzeit, Kündigungsfrist, Vertragsstrafen, Haftungsgrenzen“* mit `09` als Beispiel → Vorschlag prüfen, speichern, hochladen.
7. **Qualität** und **KI-Kosten** zeigen, wie gut und wie teuer das Ganze ist.

| Prüfen (Word) | Prüfen (Excel) |
|---|---|
| ![Prüfseite Word](docs/screenshots/pruefen-word.png) | ![Prüfseite Excel](docs/screenshots/pruefen-excel.png) |

## Architektur

```mermaid
flowchart LR
    B[Browser] -->|UI| FE[Next.js 15<br/>TypeScript, Tailwind]
    B -->|REST + Session-Cookie| API[FastAPI]
    API --> DB[(PostgreSQL<br/>Dokumente, Audit-Log,<br/>Schemas, Regeln, Kosten)]
    API -->|Job| W[Worker-Pool<br/>2 Threads]
    W -->|Text, Typ, Extraktion,<br/>Agent, OCR| LLM[Gemini 3.8 Flash<br/>Vertex AI, EU]
    W --> DB
    API -->|nach Freigabe| OUT[CSV-Export<br/>Webhook / ERP]
```

```mermaid
flowchart TD
    U[Upload: PDF / Scan / Word / Excel] --> T[Text aller Seiten<br/>Scan → OCR mit Vision-Modell]
    T --> K{Typ vorgegeben?}
    K -->|nein| C[KI erkennt Typ<br/>unsicher → Prüfen]
    K -->|ja| X
    C --> X[Extraktion mit dem Schema des Typs<br/>Pydantic-Validierung, 1 Retry mit Fehlermeldung]
    X --> R{Rechnung?}
    R -->|ja| A[Agent mit Werkzeugen<br/>+ Guardrails im Code<br/>+ Vertragsabgleich]
    R -->|nein| G[Pflichtfelder, Sicherheit]
    A --> P[Eigene Prüfregeln]
    G --> P
    P --> S{Befunde?}
    S -->|nein| OK[Bereit]
    S -->|ja| NR[Prüfen mit Begründungen]
    OK --> H[Mensch prüft, korrigiert, gibt frei]
    NR --> H
    H --> E[CSV je Typ + Webhook]
```

Jeder Schritt landet im **Audit-Log** (`events`) – als Zeitleiste auf der Prüfseite sichtbar.

## Schnellstart

Voraussetzung: Docker (mit Docker Compose).

```bash
cp .env.example .env
# .env öffnen: ADMIN_PASSWORD setzen und einen KI-Zugang eintragen
#   (OpenAI-Key, Gemini-API-Key oder Vertex AI – siehe Kommentare in .env.example)
docker compose up --build
```

- Oberfläche: http://localhost:3000 – mit `ADMIN_EMAIL` / `ADMIN_PASSWORD` aus der `.env` anmelden
- API-Dokumentation: http://localhost:8000/docs

Alle Ports sind nur lokal erreichbar (`127.0.0.1`). Ohne Benutzer in der Datenbank und ohne
`ADMIN_PASSWORD` (mind. 10 Zeichen) legt der Server keinen Admin an und schreibt eine Warnung ins Log.

**Tests** (ohne KI-Zugang, mit einem simulierten LLM):

```bash
cd backend
pip install -r requirements.txt
DATABASE_URL=sqlite:///./test.db pytest -q
# PowerShell: $env:DATABASE_URL="sqlite:///./test.db"; pytest -q
```

43 Tests, unter anderem: der Agent „vergisst“ die Duplikatsprüfung – die Guardrail findet das
Duplikat trotzdem; Halluzinationsschutz bei Zitaten; Kostenbremse; Login-Sperre nach Fehlversuchen;
Rollenrechte; CSRF. Die Tests laufen auch gegen eine frische PostgreSQL-Datenbank.

## Designentscheidungen

- **KI-Ausgaben werden nie ungeprüft verwendet.** Jede Antwort wird gegen ein Pydantic-Schema
  validiert – auch bei selbst angelegten Typen, deren Modell zur Laufzeit aus den Felddefinitionen
  gebaut wird. Bei Fehlern bekommt das Modell die Fehlermeldung zurück (ein Retry).
- **Das LLM plant, der Code entscheidet.** Der Agent wählt seine Prüfwerkzeuge, deren Ergebnisse
  sind deterministisch; kritische Prüfungen (Beträge, Duplikate, IBAN, Stammdaten) laufen als
  Guardrails immer – auch wenn das Modell sie vergisst.
- **Tief, wo es zählt.** Rechnungen (Geld verlässt das Unternehmen) bekommen den Agenten; andere
  Typen schemabasierte Extraktion, Pflichtfeldprüfung und Regeln.
- **Human in the loop.** Nichts geht ohne Freigabe raus; Sammelfreigabe nur für Dokumente ohne Befund.
- **Nie still Daten verlieren.** Zu lange Dokumente werden an einer Seitengrenze gekürzt *und*
  markiert; Zitate werden gegen den Text geprüft; unsichere Typerkennung geht in die Prüfung.
- **Qualität wird gemessen, nicht behauptet.** Ein Testsatz (`samples/eval/cases.json`) mit bekannten
  Werten läuft durch die echte Verarbeitung, bewertet im Code (Felder, Typ, Status, Befunde, Seiten).
- **Kosten sind sichtbar und begrenzt.** Jeder Aufruf mit Tokens und Preis; Tages- und Monatslimit
  im Code, weil Cloud-Budgets nur warnen.
- **Robust gegen den Anbieter.** Rate-Limits werden abgewartet, hängende Anfragen nach einem zur
  Anfragegröße passenden Timeout abgebrochen und wiederholt; Anbieter per Umgebungsvariable wechselbar.
- **Einfacher Betrieb.** Alles in Docker, Konfiguration nur über Umgebungsvariablen, Hintergrundjobs
  mit begrenzter Parallelität, unfertige Jobs werden nach einem Neustart fortgesetzt.

## Sicherheit und Datenschutz

- **Datenverarbeitung nur in der EU:** Gemini über Vertex AI in der EU-Multiregion (`VERTEX_LOCATION=eu`).
- **Login und Rollen:** serverseitige Sessions (HttpOnly-, SameSite-Cookie; in der DB nur der Hash
  des Tokens), Passwörter als scrypt-Hash, Sperre nach 5 Fehlversuchen. *Administrator*: Benutzer,
  Schemas, Regeln, Stammdaten, Löschen. *Sachbearbeiter*: hochladen, prüfen, korrigieren, freigeben.
- **Nachvollziehbarkeit (GoBD):** Jede menschliche Aktion steht mit Namen im Audit-Log
  („Freigegeben von …“).
- **Härtung:** CSRF-Schutz über die Origin-Prüfung, Security-Header (nosniff, Frame-Schutz,
  kein Caching sensibler Antworten), Ports nur lokal, Geheimnisse nur in `.env` / außerhalb des Repos.

## Gemessene Ergebnisse (Oktober 2026)

Testsatz mit 12 Dokumenten (Rechnungen inkl. Betrug, Duplikat und Scan, Verträge, Ausschreibung,
Anfrage, 29-seitiger Rahmenvertrag):

| Modell | Denken | Felder richtig | Ø Kosten / Dokument | Ø Zeit |
|---|---|---|---|---|
| Gemini 3.8 Flash | Standard ¹ | 100 % | 1,8 ct | 47 s |
| Gemini 3.8 Flash | wenig (Standard der App) | 100 % | 0,7 ct | 32 s |
| Gemini 3.5 Flash-Lite | – | 100 % | 0,4 ct | 8 s |

¹ gemessen auf den ersten 10 Fällen (vor Scan und Vertragsabgleich).

Ehrliche Einordnung: Wenn alle Modelle 100 % erreichen, ist der Testsatz zu leicht, um sie zu
unterscheiden. Der nächste Schritt wären schwierigere, echte Kundendokumente (schlechte Scans,
Tabellen, Handschrift). Kosten sind Schätzungen aus den konfigurierten Tokenpreisen.

| Qualität | KI-Kosten |
|---|---|
| ![Qualität](docs/screenshots/qualitaet.png) | ![KI-Kosten](docs/screenshots/kosten.png) |

## Projektstruktur

```
backend/app/
  main.py        API, Security-Middleware      pipeline.py   Verarbeitung: Typ → Extraktion → Prüfung
  files.py       PDF/Word/Excel → Text          llm.py        LLM-Client (OpenAI, Gemini, Vertex AI)
  doctypes.py    Schemas als Daten              agent.py      Rechnungs-Agent + Guardrails
  rules.py       Prüfregeln                     crossref.py   Rechnung ↔ Vertrag
  evals.py       Qualitätsmessung               usage.py      Kostenprotokoll + Kostenbremse
  auth.py        Login, Sessions, Rollen        automation.py CSV-Export + Webhook
frontend/        Next.js-Oberfläche (deutsch)
samples/         Beispieldokumente + Testsatz (eval/cases.json)
```

## Grenzen und nächste Schritte

Bewusst **nicht** gebaut, aber naheliegend:

- **Eingang aus Microsoft 365:** Rechnungen direkt aus einem Outlook-Postfach (Microsoft Graph),
  freigegebene Daten ins ERP / nach DATEV.
- **Single Sign-on** mit Microsoft Entra ID statt eigener Passwörter.
- **Betrieb:** Deployment auf einem Ubuntu-Server mit HTTPS (Caddy), Datenbank-Backups,
  automatisches Löschen der Originaldateien nach einer Frist (Datensparsamkeit), Monitoring.
- **Skalierung:** echte Job-Queue statt Threads im API-Prozess, Datenbank-Migrationen (Alembic)
  statt `create_all`.
- **Qualität:** schwierigere Testfälle aus echten Kundendokumenten; Agenten mit Werkzeugen auch für
  Verträge (z. B. Abgleich mit einem Vertragsregister).
