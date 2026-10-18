"""Generate German demo documents, one per demo scenario.

The suppliers match backend/app/seed.py. Run from the repo root:
    python samples/generate_samples.py

Scenarios:
  01  everything correct                      -> ready
  02  gross != net + VAT                       -> needs_review (amounts)
  03  valid IBAN, but not the master-data one  -> needs_review (possible fraud)
  04  supplier not in master data              -> needs_review (unknown supplier)
  05  correct, but > 5000 € and a "Mahnung"     -> needs_review (the two seeded custom rules)
  (upload 01 twice                             -> needs_review (duplicate))

Other document types (recognised automatically):
  06  IT maintenance contract, 36 months, auto-renewal -> needs_review (two seeded contract rules)
  07  tender for M365 + IT security, deadline 30.10.2026 -> needs_review ("Angebotsfrist knapp")
  08  customer request for notebooks + M365 migration    -> ready
  11  CloudHost maintenance invoice "gemäß Vertrag WV-2026-014": 495 € instead of the agreed 450 €/month
      -> needs_review (cross-document check against 06; upload 06 first)
  12  Word offer (.docx) with a line-item table                     -> ready
  13  Excel purchase order (.xlsx): header sheet + items sheet         -> ready
  10  scanned invoice (image only, slightly rotated) from Weber with the CORRECT IBAN -> ready via OCR
  09  ~30-page framework agreement; key clauses deep inside (remuneration p. 8,
      penalty p. 16, term/notice p. 23, liability + jurisdiction p. 29)
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).parent
RECIPIENT = ["Beispiel Handels GmbH", "Buchhaltung", "Rheinstraße 12", "64283 Darmstadt"]


def make_iban(blz: str, account: str) -> str:
    """Build a German IBAN with a correct mod-97 check (so only the master-data
    comparison can catch scenario 03, not the checksum)."""
    bban = blz + account.zfill(10)
    digits = "".join(str(int(c, 36)) for c in bban + "DE00")
    return f"DE{98 - int(digits) % 97:02d}{bban}"


def eur(x: float) -> str:
    # German format: 1.234,56 €
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_iban(iban: str) -> str:
    return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))


def invoice(
    filename: str,
    supplier: dict,
    number: str,
    date: str,
    due: str,
    items: list[tuple[str, float, float]],
    vat_rate: float = 19.0,
    gross_override: float | None = None,
    notice: str | None = None,
) -> None:
    net = round(sum(q * p for _, q, p in items), 2)
    vat = round(net * vat_rate / 100, 2)
    gross = gross_override if gross_override is not None else round(net + vat, 2)

    c = canvas.Canvas(str(OUT / filename), pagesize=A4)
    w, h = A4
    left, right = 20 * mm, w - 20 * mm

    # Letterhead
    c.setFont("Helvetica-Bold", 16)
    c.drawString(left, h - 25 * mm, supplier["name"])
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.grey)
    c.drawString(left, h - 31 * mm, f"{supplier['street']} · {supplier['city']}")
    c.setFillColor(colors.black)

    # Recipient
    c.setFont("Helvetica", 10)
    y = h - 50 * mm
    for line in RECIPIENT:
        c.drawString(left, y, line)
        y -= 5 * mm

    # Invoice meta (right column)
    meta = [("Rechnungsnummer", number), ("Rechnungsdatum", date), ("Fällig am", due),
            ("USt-IdNr.", supplier["vat_id"])]
    y = h - 50 * mm
    for k, v in meta:
        c.drawRightString(right - 45 * mm, y, k + ":")
        c.drawRightString(right, y, v)
        y -= 5 * mm

    if notice:  # e.g. a payment reminder line above the title
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(colors.red)
        c.drawString(left, h - 78 * mm, notice)
        c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(left, h - 85 * mm, f"Rechnung {number}")

    # Line items
    y = h - 98 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(left, y, "Pos.")
    c.drawString(left + 12 * mm, y, "Beschreibung")
    c.drawRightString(right - 60 * mm, y, "Menge")
    c.drawRightString(right - 30 * mm, y, "Einzelpreis")
    c.drawRightString(right, y, "Gesamt")
    c.line(left, y - 2 * mm, right, y - 2 * mm)
    c.setFont("Helvetica", 9)
    y -= 8 * mm
    for i, (desc, qty, price) in enumerate(items, 1):
        c.drawString(left, y, str(i))
        c.drawString(left + 12 * mm, y, desc)
        c.drawRightString(right - 60 * mm, y, f"{qty:g}".replace(".", ","))
        c.drawRightString(right - 30 * mm, y, eur(price))
        c.drawRightString(right, y, eur(round(qty * price, 2)))
        y -= 6 * mm

    # Totals
    c.line(right - 80 * mm, y, right, y)
    y -= 6 * mm
    for label, value, bold in [
        ("Nettobetrag", net, False),
        (f"zzgl. {vat_rate:g} % USt.", vat, False),
        ("Rechnungsbetrag", gross, True),
    ]:
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10)
        c.drawRightString(right - 35 * mm, y, label)
        c.drawRightString(right, y, eur(value))
        y -= 6 * mm

    # Payment info
    y -= 10 * mm
    c.setFont("Helvetica", 9)
    c.drawString(left, y, f"Bitte überweisen Sie den Rechnungsbetrag bis zum {due} auf folgendes Konto:")
    c.drawString(left, y - 5 * mm, f"IBAN: {fmt_iban(supplier['iban'])}   ·   {supplier['bank']}")
    c.drawString(left, y - 10 * mm, f"Verwendungszweck: {number}")

    # Footer
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.grey)
    c.drawString(left, 15 * mm, f"{supplier['name']} · {supplier['street']} · {supplier['city']} · USt-IdNr. {supplier['vat_id']}")
    c.save()
    print(f"  {filename}: netto {net} / USt {vat} / brutto {gross} / IBAN {supplier['iban']}")


SCHMIDT = {"name": "Büro Schmidt GmbH", "street": "Bahnhofstraße 5", "city": "64283 Darmstadt",
           "vat_id": "DE123456789", "iban": "DE89370400440532013000", "bank": "Commerzbank Köln"}
CLOUDHOST = {"name": "CloudHost Rhein-Main GmbH", "street": "Hanauer Landstraße 200", "city": "60314 Frankfurt am Main",
             "vat_id": "DE987654321", "iban": "DE02120300000000202051", "bank": "Deutsche Kreditbank"}
# Same supplier as in master data, but a *different* (still checksum-valid) IBAN – classic invoice fraud.
# The real Weber bank details (as in the master data) – used for the scanned invoice
WEBER = {"name": "Druckerei Weber KG", "street": "Mainzer Straße 41", "city": "65185 Wiesbaden",
         "vat_id": "DE111222333", "iban": "DE44500105175407324931", "bank": "Commerzbank Wiesbaden"}
WEBER_FAKE = {"name": "Druckerei Weber KG", "street": "Mainzer Straße 41", "city": "65185 Wiesbaden",
              "vat_id": "DE111222333", "iban": make_iban("50070010", "9876543210"), "bank": "Deutsche Bank"}
NEUMANN = {"name": "Elektro Neumann e.K.", "street": "Odenwaldring 8", "city": "64380 Roßdorf",
           "vat_id": "DE445566778", "iban": make_iban("50850150", "1122334455"), "bank": "Sparkasse Darmstadt"}


def scan_of(source: str, target: str) -> None:
    """Turn a generated PDF into a "scan": render each page to a grey image, tilt it slightly,
    add paper noise and save it as an image-only PDF – no text layer, so OCR is needed."""
    import random

    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter

    random.seed(7)  # reproducible
    pages = []
    pdf = pdfium.PdfDocument(str(OUT / source))
    try:
        for page in pdf:
            img = page.render(scale=150 / 72).to_pil().convert("L")
            img = img.rotate(0.8, expand=False, fillcolor=255, resample=Image.BICUBIC)
            noise = Image.effect_noise(img.size, 18).point(lambda v: 255 if v > 120 else 235)
            img = Image.composite(img, noise, img.point(lambda v: 255 if v < 200 else 0)).filter(ImageFilter.SMOOTH)
            pages.append(img.convert("RGB"))
    finally:
        pdf.close()  # Windows can't delete a file that is still open
    pages[0].save(str(OUT / target), save_all=True, append_images=pages[1:], resolution=150)
    (OUT / source).unlink()  # only the scan is kept
    print(f"  {target} (scan of {source})")


def text_document(filename: str, blocks: list[tuple[str, str]]) -> None:
    """Multi-paragraph documents (contract, tender, letter). blocks: (style, text),
    style one of "title", "h", "p"."""
    styles = getSampleStyleSheet()
    style = {"title": styles["Title"], "h": styles["Heading3"], "p": styles["BodyText"]}
    story = []
    for kind, text in blocks:
        story.append(Paragraph(text, style[kind]))
        if kind == "p":
            story.append(Spacer(1, 2 * mm))
    SimpleDocTemplate(str(OUT / filename), pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm,
                      topMargin=20 * mm, bottomMargin=20 * mm).build(story)
    print(f"  {filename}")


CONTRACT = [
    ("title", "IT-Wartungs- und Supportvertrag"),
    ("p", "Vertragsnummer: WV-2026-014"),
    ("p", "zwischen der <b>CloudHost Rhein-Main GmbH</b>, Hanauer Landstraße 200, 60314 Frankfurt am Main "
          "(nachfolgend „Auftragnehmer“) und der <b>Beispiel Handels GmbH</b>, Rheinstraße 12, 64283 Darmstadt "
          "(nachfolgend „Auftraggeber“)."),
    ("h", "§ 1 Vertragsgegenstand"),
    ("p", "Der Auftragnehmer übernimmt die Wartung, Überwachung und den Support der IT-Infrastruktur des "
          "Auftraggebers (2 Server, 35 Arbeitsplätze, Microsoft-365-Mandant) gemäß Leistungsbeschreibung in Anlage 1."),
    ("h", "§ 2 Laufzeit und Kündigung"),
    ("p", "Der Vertrag beginnt am 01.11.2026 und hat eine Mindestlaufzeit von 36 Monaten bis zum 31.10.2029. "
          "Er verlängert sich automatisch um jeweils weitere 12 Monate, wenn er nicht mit einer Frist von "
          "3 Monaten zum Ende der jeweiligen Laufzeit schriftlich gekündigt wird."),
    ("h", "§ 3 Vergütung"),
    ("p", "Die monatliche Pauschale beträgt 450,00 EUR netto zzgl. gesetzlicher Umsatzsteuer, zahlbar monatlich "
          "im Voraus. Leistungen außerhalb des Pauschalumfangs werden mit 95,00 EUR netto je Stunde abgerechnet."),
    ("h", "§ 4 Service Level"),
    ("p", "Reaktionszeit bei Störungen der Priorität 1: 4 Stunden an Werktagen von 8 bis 18 Uhr. "
          "Verfügbarkeit der betreuten Server: 99,5 % im Monatsmittel."),
    ("h", "§ 5 Haftung und Vertragsstrafe"),
    ("p", "Die Haftung des Auftragnehmers für leichte Fahrlässigkeit ist auf 25.000 EUR je Schadensfall begrenzt. "
          "Unterschreitet die Verfügbarkeit 99,5 %, erhält der Auftraggeber eine Gutschrift von 10 % der "
          "Monatspauschale je angefangenem Prozentpunkt."),
    ("h", "§ 6 Schlussbestimmungen"),
    ("p", "Es gilt deutsches Recht. Gerichtsstand ist Frankfurt am Main."),
    ("p", "Frankfurt am Main / Darmstadt, den 15.10.2026"),
]

TENDER = [
    ("title", "Bekanntmachung – Aufforderung zur Angebotsabgabe"),
    ("p", "<b>Auftraggeber:</b> Digitalverbund Bergstraße-Odenwald (Zweckverband), Am Markt 3, 64625 Bensheim"),
    ("p", "<b>Vergabenummer:</b> DVBO-2026-031 &nbsp;&nbsp; <b>Verfahrensart:</b> Offenes Verfahren nach VgV"),
    ("h", "Gegenstand der Ausschreibung"),
    ("p", "Bereitstellung, Migration und Betrieb einer Microsoft-365-Umgebung für 14 Mitgliedsgemeinden "
          "(ca. 620 Arbeitsplätze) einschließlich IT-Sicherheitsdienstleistungen."),
    ("p", "Los 1: Migration nach Microsoft 365 und Betrieb (Exchange Online, Teams, SharePoint, Intune). "
          "Los 2: IT-Sicherheit (Security Monitoring, Schwachstellenmanagement, Security-Awareness-Schulungen)."),
    ("h", "Fristen"),
    ("p", "Fragen von Bietern sind bis zum 23.10.2026 über die Vergabeplattform einzureichen. "
          "Die Angebote müssen bis spätestens <b>30.10.2026, 12:00 Uhr</b> elektronisch eingegangen sein."),
    ("h", "Leistungsort und Laufzeit"),
    ("p", "Leistungsort: Bensheim und die Verwaltungsstandorte der Mitgliedsgemeinden. "
          "Vertragslaufzeit: 36 Monate mit Option auf zweimalige Verlängerung um je 12 Monate."),
    ("h", "Geschätzter Auftragswert"),
    ("p", "480.000 EUR netto für die Gesamtlaufzeit (beide Lose)."),
    ("h", "Eignungskriterien"),
    ("p", "Zertifizierung nach ISO/IEC 27001 oder BSI IT-Grundschutz; mindestens drei Referenzen vergleichbarer "
          "Microsoft-365-Projekte im öffentlichen Sektor aus den letzten drei Jahren; Microsoft Solutions Partner "
          "(Modern Work); Betriebshaftpflichtversicherung mit mindestens 3 Mio. EUR Deckung."),
    ("h", "Zuschlagskriterien"),
    ("p", "Preis 40 %, Qualität des Betriebs- und Sicherheitskonzepts 45 %, Migrationskonzept 15 %."),
]

REQUEST = [
    ("p", "Kanzlei Hoffmann &amp; Partner Rechtsanwälte · Wilhelminenstraße 9 · 64283 Darmstadt"),
    ("p", "An: Beispiel Handels GmbH, IT-Dienstleistungen, Rheinstraße 12, 64283 Darmstadt"),
    ("p", "Darmstadt, 16.10.2026"),
    ("h", "Anfrage: Neue Notebooks und Umstellung auf Microsoft 365"),
    ("p", "Sehr geehrte Damen und Herren,"),
    ("p", "wir möchten unsere Kanzlei-IT modernisieren und bitten um ein Angebot für folgende Leistungen:"),
    ("p", "1. 25 Business-Notebooks (14 Zoll, 16 GB RAM, Windows 11 Pro) inkl. Einrichtung<br/>"
          "2. Migration unseres lokalen Exchange-Servers nach Microsoft 365 Business Premium (25 Nutzer)<br/>"
          "3. Einrichtung einer verschlüsselten Datensicherung für unsere Mandantenakten<br/>"
          "4. Eine Security-Awareness-Schulung für alle Mitarbeitenden"),
    ("p", "Die Umstellung sollte bis zum 01.12.2026 abgeschlossen sein, da unser bisheriger Wartungsvertrag "
          "zum Jahresende ausläuft. Wir haben dafür ein Budget von etwa 35.000 EUR netto eingeplant. "
          "Die Angelegenheit ist für uns dringend."),
    ("p", "Für Rückfragen erreichen Sie mich unter 06151 123456 oder per E-Mail an "
          "j.hoffmann@kanzlei-hoffmann.example."),
    ("p", "Mit freundlichen Grüßen<br/>Dr. Julia Hoffmann, Partnerin"),
]


def long_contract() -> list[tuple[str, str]]:
    """A long framework agreement. Most pages are realistic boilerplate (service
    descriptions per module); the facts that matter are deliberately placed deep inside."""
    modules = ["Arbeitsplatz-Management", "Server-Betrieb", "Netzwerk und Firewall", "Microsoft 365",
               "Backup und Wiederherstellung", "Endpoint Security", "Telefonie", "Druckerumgebung",
               "Benutzerverwaltung", "Lizenzmanagement", "Monitoring", "Dokumentation"]
    boiler = [
        "Der Auftragnehmer erbringt die Leistungen dieses Moduls nach dem anerkannten Stand der Technik und "
        "unter Beachtung der beim Auftraggeber geltenden Sicherheitsrichtlinien. Änderungen an Konfigurationen "
        "werden vorab mit dem benannten Ansprechpartner des Auftraggebers abgestimmt und im Ticketsystem dokumentiert.",
        "Zum Leistungsumfang gehören die regelmäßige Überprüfung der Systemzustände, das Einspielen freigegebener "
        "Updates in den vereinbarten Wartungsfenstern sowie die Bearbeitung von Störungsmeldungen. Nicht umfasst sind "
        "Leistungen, die durch unsachgemäße Bedienung oder Eingriffe Dritter erforderlich werden.",
        "Der Auftraggeber stellt die für die Leistungserbringung erforderlichen Zugänge, Informationen und "
        "Mitwirkungshandlungen rechtzeitig bereit. Verzögerungen, die auf fehlende Mitwirkung zurückzuführen sind, "
        "hat der Auftragnehmer nicht zu vertreten.",
        "Über die erbrachten Leistungen erstellt der Auftragnehmer monatlich einen Bericht, der die bearbeiteten "
        "Tickets, die Einhaltung der Reaktionszeiten und empfohlene Maßnahmen enthält. Der Bericht wird im "
        "Kundenportal bereitgestellt.",
    ]
    blocks: list[tuple[str, str]] = [
        ("title", "Rahmenvertrag über IT-Dienstleistungen"),
        ("p", "Vertragsnummer: RV-2026-007"),
        ("p", "zwischen der <b>Rhein-Neckar Systemhaus GmbH</b>, Industriestraße 40, 68169 Mannheim "
              "(„Auftragnehmer“) und der <b>Beispiel Handels GmbH</b>, Rheinstraße 12, 64283 Darmstadt („Auftraggeber“)."),
        ("h", "§ 1 Gegenstand des Vertrages"),
        ("p", "Dieser Rahmenvertrag regelt die Erbringung von IT-Dienstleistungen durch den Auftragnehmer. "
              "Die einzelnen Leistungen sind in den Leistungsmodulen (Anlage 1) beschrieben."),
        ("h", "Anlage 1 – Leistungsbeschreibung"),
    ]

    def module(n: int, name: str) -> None:
        blocks.append(("h", f"Modul {n}: {name}"))
        for i in range(6):
            for b in boiler:
                blocks.append(("p", f"{n}.{i + 1} {b}"))

    for n, name in enumerate(modules[:4], start=1):
        module(n, name)
    blocks += [
        ("h", "§ 7 Vergütung"),
        ("p", "Für die Leistungen der Module 1 bis 12 zahlt der Auftraggeber eine monatliche Pauschale von "
              "<b>3.850,00 EUR netto</b>. Zusatzleistungen werden mit 110,00 EUR netto je Stunde abgerechnet. "
              "Rechnungen sind innerhalb von 14 Tagen ohne Abzug zahlbar."),
    ]
    for n, name in enumerate(modules[4:8], start=5):
        module(n, name)
    blocks += [
        ("h", "§ 11 Service Level und Vertragsstrafe"),
        ("p", "Störungen der Priorität 1 werden innerhalb von 2 Stunden bearbeitet. Überschreitet der Auftragnehmer "
              "diese Reaktionszeit, ist eine Vertragsstrafe von <b>500,00 EUR je Einzelfall</b> fällig, insgesamt "
              "höchstens 5 % der Jahresvergütung."),
    ]
    for n, name in enumerate(modules[8:], start=9):
        module(n, name)
    blocks += [
        ("h", "§ 18 Laufzeit und Kündigung"),
        ("p", "Der Vertrag beginnt am 01.01.2027 und läuft zunächst <b>48 Monate</b> bis zum 31.12.2030. "
              "Er verlängert sich automatisch um jeweils 24 Monate, sofern er nicht mit einer Frist von "
              "<b>sechs Monaten zum Laufzeitende</b> schriftlich gekündigt wird. Das Recht zur außerordentlichen "
              "Kündigung bleibt unberührt."),
    ]
    for n, name in enumerate(modules[:3], start=13):  # second part of the annex
        module(n, f"{name} – Erweiterte Leistungen")
    blocks += [
        ("h", "§ 21 Haftung"),
        ("p", "Der Auftragnehmer haftet unbeschränkt für Vorsatz und grobe Fahrlässigkeit. Für leichte Fahrlässigkeit "
              "ist die Haftung auf <b>50.000 EUR je Schadensfall</b> und 150.000 EUR je Vertragsjahr begrenzt."),
        ("h", "§ 22 Schlussbestimmungen"),
        ("p", "Es gilt deutsches Recht. Gerichtsstand ist Mannheim. Änderungen bedürfen der Schriftform."),
        ("p", "Mannheim / Darmstadt, den 12.10.2026"),
    ]
    return blocks


def word_offer(filename: str) -> None:
    """An offer as Word file – line items in a table, as offers usually are."""
    from docx import Document as WordDocument

    d = WordDocument()
    d.add_paragraph("Rhein-Neckar Systemhaus GmbH · Industriestraße 40 · 68169 Mannheim")
    d.add_paragraph("Beispiel Handels GmbH\nIT-Leitung\nRheinstraße 12\n64283 Darmstadt")
    d.add_heading("Angebot AN-2026-311", level=1)
    d.add_paragraph("Angebotsdatum: 14.10.2026\nGültig bis: 13.11.2026")
    d.add_paragraph("Sehr geehrte Damen und Herren,\nvielen Dank für Ihre Anfrage. Gerne bieten wir Ihnen an:")
    items = [("1", "Business-Notebook 14 Zoll, 16 GB RAM, Windows 11 Pro", "25", "1.290,00 €", "32.250,00 €"),
             ("2", "Einrichtung Microsoft 365 Business Premium, 25 Nutzer (Pauschale)", "1", "2.400,00 €", "2.400,00 €"),
             ("3", "Einrichtung verschlüsselte Datensicherung", "1", "1.850,00 €", "1.850,00 €")]
    t = d.add_table(rows=1, cols=5)
    t.style = "Table Grid"
    for i, h in enumerate(["Pos.", "Beschreibung", "Menge", "Einzelpreis", "Gesamt"]):
        t.rows[0].cells[i].text = h
    for row in items:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    d.add_paragraph("Nettobetrag: 36.500,00 €\nzzgl. 19 % USt.: 6.935,00 €\nGesamtbetrag: 43.435,00 €")
    d.add_paragraph("Lieferzeit: ca. 3 Wochen nach Auftragseingang. Zahlungsbedingungen: 14 Tage netto.")
    d.add_paragraph("Mit freundlichen Grüßen\nRhein-Neckar Systemhaus GmbH")
    d.save(str(OUT / filename))
    print(f"  {filename}")


def excel_order(filename: str) -> None:
    """A purchase order as Excel file: header data on one sheet, line items on another."""
    from datetime import date

    from openpyxl import Workbook

    wb = Workbook()
    head = wb.active
    head.title = "Bestellung"
    for row in [("Bestellung", ""), ("Besteller", "Beispiel Handels GmbH"), ("Lieferant", "Büro Schmidt GmbH"),
                ("Bestellnummer", "BE-2026-077"), ("Bestelldatum", date(2026, 10, 20)),
                ("Liefertermin", date(2026, 11, 3)), ("Lieferadresse", "Rheinstraße 12, 64283 Darmstadt"),
                ("Währung", "EUR"), ("Gesamtbetrag (netto)", 4484.0)]:
        head.append(row)
    items = wb.create_sheet("Positionen")
    items.append(["Pos.", "Artikel", "Menge", "Einzelpreis (netto)", "Gesamt (netto)"])
    for pos, (name, qty, price) in enumerate([("Monitor 27 Zoll, USB-C", 10, 249.50),
                                              ("Dockingstation USB-C", 10, 139.00),
                                              ("Tastatur + Maus Set, kabellos", 10, 59.90)], start=1):
        items.append([pos, name, qty, price, round(qty * price, 2)])
    wb.save(str(OUT / filename))
    print(f"  {filename}")


if __name__ == "__main__":
    print("Generating sample invoices:")
    invoice("01_ok_buero_schmidt.pdf", SCHMIDT, "RE-2026-1042", "12.10.2026", "26.10.2026", [
        ("Kopierpapier A4, 80 g, 5 x 500 Blatt", 10, 24.90),
        ("Toner HP 59A schwarz", 2, 89.00),
        ("Ordner breit, blau", 20, 2.45),
    ])
    invoice("02_rechenfehler_cloudhost.pdf", CLOUDHOST, "CH-260934", "01.10.2026", "15.10.2026", [
        ("Managed Server M (Oktober 2026)", 1, 149.00),
        ("Backup-Speicher 500 GB", 1, 25.00),
        ("Microsoft 365 Business Standard, Lizenz", 12, 11.70),
    ], gross_override=389.99)  # correct would be 314.40 € net + 59.74 € VAT = 374.14 €
    invoice("03_iban_geaendert_weber.pdf", WEBER_FAKE, "W-2026-0577", "08.10.2026", "22.10.2026", [
        ("Flyer DIN A5, 4/4-farbig, 2.500 Stück", 1, 186.00),
        ("Visitenkarten, 500 Stück", 3, 39.50),
    ])
    invoice("04_unbekannter_lieferant.pdf", NEUMANN, "EN-26-118", "14.10.2026", "28.10.2026", [
        ("Prüfung ortsveränderlicher Geräte (DGUV V3)", 45, 4.80),
        ("Anfahrtspauschale", 1, 35.00),
    ])
    invoice("05_mahnung_hoher_betrag_schmidt.pdf", SCHMIDT, "RE-2026-0988", "15.09.2026", "29.09.2026", [
        ("Schreibtisch, elektrisch höhenverstellbar", 8, 589.00),
        ("Bürodrehstuhl, ergonomisch", 8, 349.00),
    ], notice="Zahlungserinnerung – 1. Mahnung: Die Rechnung ist seit dem 29.09.2026 überfällig.")
    invoice("_tmp_weber_ok.pdf", WEBER, "W-2026-0612", "13.10.2026", "27.10.2026", [
        ("Briefpapier, 100 g, 1.000 Stück", 1, 148.00),
        ("Briefumschläge DIN lang, 1.000 Stück", 2, 64.50),
    ])
    scan_of("_tmp_weber_ok.pdf", "10_scan_rechnung_weber.pdf")
    invoice("11_rechnung_wartung_cloudhost.pdf", CLOUDHOST, "CH-261107", "02.11.2026", "16.11.2026", [
        ("Wartungspauschale November 2026 gemäß Vertrag WV-2026-014", 1, 495.00),
    ])
    print("Generating other document types:")
    text_document("06_vertrag_wartung_cloudhost.pdf", CONTRACT)
    text_document("07_ausschreibung_m365_sicherheit.pdf", TENDER)
    text_document("08_kundenanfrage_kanzlei.pdf", REQUEST)
    text_document("09_rahmenvertrag_lang.pdf", long_contract())
    print("Generating Word and Excel files:")
    word_offer("12_angebot_rhein_neckar.docx")
    excel_order("13_bestellung_hardware.xlsx")
    print("Done. Duplicate scenario: upload 01_ok_buero_schmidt.pdf twice.")
