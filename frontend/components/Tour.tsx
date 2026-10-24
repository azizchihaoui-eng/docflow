"use client";

import { X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";

// Guided tour for first-time visitors: walks through the pages and highlights the element of each
// step (marked with data-tour="..."). Shown once per user and browser (localStorage), and
// can be restarted any time from the sidebar. No library – a spotlight box and a card.

type Step = {
  title: string;
  body: React.ReactNode;
  path?: string; // page to open for this step
  target?: string; // data-tour value to highlight; none = card in the middle
  adminOnly?: boolean;
  limitedOnly?: boolean; // only for test accounts with a document / question limit
};

const b = (text: string) => <strong className="font-semibold text-slate-900">{text}</strong>;

const STEPS: Step[] = [
  {
    path: "/",
    title: "Willkommen bei DocFlow 👋",
    body: (
      <>
        <p>
          DocFlow ist ein KI-Posteingang für kleine Unternehmen: Rechnungen, Verträge, Ausschreibungen, Angebote,
          Bestellungen und Anfragen werden hochgeladen, von der KI gelesen und geprüft – und erst nach{" "}
          {b("menschlicher Freigabe")} weitergegeben.
        </p>
        <p>Diese Tour zeigt in ca. 2 Minuten, was Sie sehen und ausprobieren können.</p>
        <p className="text-slate-500">
          Alle Daten sind Beispieldaten. Die KI-Verarbeitung läuft ausschließlich in der EU.
        </p>
      </>
    ),
  },
  {
    path: "/",
    target: "nav-/",
    title: "Übersicht",
    body: (
      <p>
        Das Dashboard: offene Prüfungen, Anteil der Dokumente ohne Befund, Bearbeitungszeit und KI-Kosten auf einen
        Blick.
      </p>
    ),
  },
  {
    path: "/documents",
    target: "nav-/documents",
    title: "Dokumente – das Herzstück",
    body: <p>Hier laden Sie Dateien hoch, sehen den Bearbeitungsstand und öffnen Dokumente zur Prüfung.</p>,
  },
  {
    path: "/documents",
    target: "samples",
    title: "Beispieldateien",
    body: (
      <>
        <p>Laden Sie eine Beispieldatei herunter und gleich darunter wieder hoch. Spannend sind:</p>
        <ul className="list-disc space-y-0.5 pl-5">
          <li>{b("IBAN geändert")} – Warnung vor Rechnungsbetrug</li>
          <li>{b("Rechenfehler")} – Summen passen nicht</li>
          <li>{b("Rechnung zu Vertrag")} – Monatsbetrag weicht vom Vertrag ab</li>
          <li>{b("Scan")} – Seite ohne Text, die KI liest das Bild</li>
          <li>{b("Word / Excel")} – nicht nur PDFs</li>
        </ul>
      </>
    ),
  },
  {
    path: "/documents",
    target: "upload",
    title: "Hochladen in zwei Schritten",
    body: (
      <>
        <p>
          {b("1. Was soll ausgelesen werden?")} Die KI erkennt den Dokumenttyp selbst – oder Sie wählen ihn.
          Administratoren können den Bedarf auch in eigenen Worten beschreiben; die KI entwirft daraus ein Schema.
        </p>
        <p>
          {b("2. Datei ablegen")} (PDF, Word, Excel). Die Verarbeitung läuft im Hintergrund und dauert meist 20–60
          Sekunden.
        </p>
      </>
    ),
  },
  {
    path: "/documents",
    target: "status",
    title: "Status jedes Dokuments",
    body: (
      <p>
        {b("In Arbeit")} → {b("Bereit")} (keine Auffälligkeiten) oder {b("Prüfen")} (mit Begründung) →{" "}
        {b("Freigegeben")}. Nichts verlässt das System ohne Freigabe durch einen Menschen.
      </p>
    ),
  },
  {
    title: "Ein Dokument prüfen",
    body: (
      <>
        <p>Ein Klick auf ein Dokument in der Liste öffnet die Prüfansicht:</p>
        <ul className="list-disc space-y-0.5 pl-5">
          <li>links das Original, daneben die ausgelesenen Felder – jedes mit Verweis auf seine Seite</li>
          <li>Felder korrigieren (wird neu geprüft) oder den Dokumenttyp ändern</li>
          <li>
            {b("Frage an das Dokument")}: Antwort mit Seite und wörtlichem Zitat, das automatisch gegen den Text geprüft
            wird
          </li>
          <li>{b("Freigeben")}: Export als CSV bzw. Weitergabe an ein ERP-System</li>
          <li>die Zeitleiste zeigt jeden Schritt – auch, wer was freigegeben hat</li>
        </ul>
      </>
    ),
  },
  {
    title: "Wie die KI prüft",
    body: (
      <>
        <p>
          Bei {b("Rechnungen")} arbeitet ein Prüfagent mit Werkzeugen: Lieferant und IBAN gegen die Stammdaten,
          Dubletten, Rechenprüfung, IBAN-Prüfziffer und Abgleich mit dem Vertrag.
        </p>
        <p>
          Das Prinzip: {b("Die KI entscheidet, was geprüft wird – das Ergebnis berechnet Code.")} Feste Schutzregeln
          greifen immer, auch wenn die KI einen Schritt vergisst. Andere Dokumenttypen werden auf Pflichtfelder,
          Sicherheit der KI und eigene Prüfregeln geprüft.
        </p>
      </>
    ),
  },
  {
    path: "/types",
    target: "nav-/types",
    title: "Dokumenttypen",
    body: (
      <p>
        Welche Felder pro Typ ausgelesen werden. Ein neuer Anwendungsfall ist ein neuer Typ – kein neuer Code. Der
        KI-Schema-Assistent entwirft ihn aus einer Beschreibung in Alltagssprache, ein Mensch prüft und speichert.
      </p>
    ),
  },
  {
    path: "/rules",
    target: "nav-/rules",
    title: "Prüfregeln",
    body: (
      <p>
        Eigene Regeln je Typ, z. B. „Vertragslaufzeit über 24 Monate“ oder „Abgabefrist in weniger als 14 Tagen“. Trifft
        eine Regel zu, wird das Dokument zur Prüfung markiert.
      </p>
    ),
  },
  {
    path: "/suppliers",
    target: "nav-/suppliers",
    title: "Lieferanten",
    body: (
      <p>
        Die Stammdaten mit hinterlegter IBAN. Steht auf einer Rechnung eine andere IBAN, schlägt DocFlow Alarm – ein
        klassisches Betrugsmuster.
      </p>
    ),
  },
  {
    path: "/quality",
    target: "nav-/quality",
    title: "Qualität: Woher weiß man, dass die KI richtig liegt?",
    body: (
      <p>
        Ein Testset mit bekannten richtigen Ergebnissen läuft durch die echte Verarbeitung. Bewertet wird im Code –
        Felder, Typ, Status und Befunde – vergleichbar pro KI-Modell.
      </p>
    ),
  },
  {
    path: "/costs",
    target: "nav-/costs",
    title: "KI-Kosten",
    body: (
      <p>
        Jede KI-Anfrage wird mit Tokens, Dauer und Kosten protokolliert – pro Dokument, Verarbeitungsschritt und Modell.
        Ein Dokument kostet etwa 1 Cent.
      </p>
    ),
  },
  {
    target: "usage",
    title: "Kostenbremse",
    body: (
      <p>
        Tages- und Monatslimits sind im Code hinterlegt: Ist das Budget erreicht, stoppt DocFlow die KI-Aufrufe – statt
        nur eine Warnung zu schicken.
      </p>
    ),
  },
  {
    path: "/users",
    target: "nav-/users",
    adminOnly: true,
    title: "Benutzer",
    body: (
      <p>
        Es gibt keine Registrierung: Sie laden Benutzer ein, vergeben Rollen und begrenzen Testzugänge auf eine Anzahl
        Dokumente und Fragen.
      </p>
    ),
  },
  {
    target: "trial",
    limitedOnly: true,
    title: "Ihr Testzugang",
    body: <p>Hier sehen Sie, wie viele Dokumente und Fragen Ihnen noch zur Verfügung stehen.</p>,
  },
  {
    path: "/documents",
    title: "Viel Spaß beim Ausprobieren!",
    body: (
      <>
        <p>
          Vorschlag: Laden Sie die Beispieldatei {b("„IBAN geändert“")} herunter, laden Sie sie hoch und öffnen Sie das
          Dokument, sobald es fertig ist.
        </p>
        <p className="text-slate-500">
          Die Tour können Sie jederzeit unten in der Seitenleiste über „Tour“ erneut starten.
        </p>
      </>
    ),
  },
];

const TourContext = createContext<{ start: () => void }>({ start: () => {} });
export const useTour = () => useContext(TourContext);

const seenKey = (userId: number) => `docflow-tour-seen-${userId}`;

export function TourProvider({ children }: { children: React.ReactNode }) {
  const { user, isAdmin } = useAuth();
  const [index, setIndex] = useState<number | null>(null);
  const limited = user ? user.document_limit !== null || user.question_limit !== null : false;
  const steps = STEPS.filter((s) => (!s.adminOnly || isAdmin) && (!s.limitedOnly || limited));

  // First visit: start automatically (storage may be blocked – then the tour simply shows)
  useEffect(() => {
    if (!user) return;
    let seen = false;
    try {
      seen = localStorage.getItem(seenKey(user.id)) === "1";
    } catch {}
    if (!seen) setIndex(0);
  }, [user]);

  const close = useCallback(() => {
    setIndex(null);
    try {
      if (user) localStorage.setItem(seenKey(user.id), "1");
    } catch {}
  }, [user]);

  return (
    <TourContext.Provider value={{ start: () => setIndex(0) }}>
      {children}
      {index !== null && <TourOverlay steps={steps} index={index} setIndex={setIndex} close={close} />}
    </TourContext.Provider>
  );
}

function TourOverlay({
  steps,
  index,
  setIndex,
  close,
}: {
  steps: Step[];
  index: number;
  setIndex: (i: number) => void;
  close: () => void;
}) {
  const router = useRouter();
  const path = usePathname();
  const step = steps[index];
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [ready, setReady] = useState(false);
  const last = index === steps.length - 1;

  // Open the step's page
  useEffect(() => {
    if (step.path && path !== step.path) router.push(step.path);
  }, [step, path, router]);

  // Find the highlighted element once the page has rendered it (pages load their data first)
  useEffect(() => {
    setRect(null);
    setReady(!step.target);
    if (!step.target || (step.path && path !== step.path)) return;
    let el: Element | null = null;
    const find = () => {
      el = document.querySelector(`[data-tour="${step.target}"]`);
      const r = el?.getBoundingClientRect();
      return r && r.width > 0 ? el : null; // hidden (e.g. sidebar on a phone) counts as missing
    };
    const measure = () => el && setRect(el.getBoundingClientRect());
    let tries = 0;
    const timer = setInterval(() => {
      if (find()) {
        clearInterval(timer);
        el!.scrollIntoView({ block: "center", behavior: "smooth" });
        setTimeout(() => {
          measure();
          setReady(true);
        }, 350);
      } else if (++tries > 15) {
        clearInterval(timer);
        setReady(true); // not on screen (e.g. sidebar on a phone): show the card without a highlight
      }
    }, 100);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      clearInterval(timer);
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [step, path]);

  const next = useCallback(() => {
    if (last) close();
    else setIndex(index + 1);
  }, [last, close, setIndex, index]);
  const back = useCallback(() => {
    if (index > 0) setIndex(index - 1);
  }, [index, setIndex]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
      if (e.key === "ArrowRight") next();
      if (e.key === "ArrowLeft") back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close, next, back]);

  if (!ready) return <div className="fixed inset-0 z-50 bg-slate-900/50" />;

  const pad = 6;
  const cardBox = (
    <div className="max-h-[calc(100vh-32px)] w-[min(380px,calc(100vw-32px))] overflow-y-auto rounded-xl bg-white p-5 shadow-2xl">
      <div className="flex items-start justify-between gap-3">
        <h2 id="tour-title" className="text-base font-semibold text-slate-900">
          {step.title}
        </h2>
        <button
          onClick={close}
          aria-label="Tour beenden"
          className="-mr-1 -mt-1 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-2 space-y-2 text-sm leading-relaxed text-slate-600">{step.body}</div>

      <div className="mt-4 flex items-center justify-between gap-3">
        <span className="text-xs tabular-nums text-slate-400" aria-label={`Schritt ${index + 1} von ${steps.length}`}>
          {index + 1} / {steps.length}
        </span>
        <div className="flex shrink-0 gap-2">
          {index === 0 ? (
            <button onClick={close} className="rounded-lg px-3 py-1.5 text-sm text-slate-500 hover:bg-slate-100">
              Überspringen
            </button>
          ) : (
            <button onClick={back} className="rounded-lg px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100">
              Zurück
            </button>
          )}
          <button
            onClick={next}
            autoFocus
            className="rounded-lg bg-blue-800 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-900"
          >
            {index === 0 ? "Tour starten" : last ? "Fertig" : "Weiter"}
          </button>
        </div>
      </div>
    </div>
  );
  const placed = cardPosition(rect, pad); // null: centered, or docked at the bottom on small screens
  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      {rect ? (
        // The spotlight: a transparent box whose huge shadow darkens everything else
        <div
          className="pointer-events-none fixed rounded-lg ring-2 ring-blue-400 transition-all duration-200"
          style={{
            top: rect.top - pad,
            left: rect.left - pad,
            width: rect.width + pad * 2,
            height: rect.height + pad * 2,
            boxShadow: "0 0 0 9999px rgba(15, 23, 42, 0.55)",
          }}
        />
      ) : (
        <div className="fixed inset-0 bg-slate-900/55" />
      )}

      {placed ? (
        <div className="fixed" style={placed}>
          {cardBox}
        </div>
      ) : (
        <div className={`fixed inset-0 flex justify-center p-4 ${rect ? "items-end" : "items-center"}`}>{cardBox}</div>
      )}
    </div>
  );
}

// Card next to the highlighted element: right of it if there is room (sidebar), else below or above.
function cardPosition(rect: DOMRect | null, pad: number): React.CSSProperties | null {
  const W = Math.min(380, window.innerWidth - 32);
  const H = 300; // rough card height, only used to keep it on screen
  const gap = 14;
  if (!rect || window.innerWidth < 640) return null;
  const clampTop = (t: number) => Math.max(16, Math.min(t, window.innerHeight - H - 16));
  const clampLeft = (l: number) => Math.max(16, Math.min(l, window.innerWidth - W - 16));
  if (rect.right + pad + gap + W < window.innerWidth - 16) {
    return { top: clampTop(rect.top - 8), left: rect.right + pad + gap };
  }
  if (rect.bottom + pad + gap + H < window.innerHeight) {
    return { top: rect.bottom + pad + gap, left: clampLeft(rect.left) };
  }
  if (rect.top - pad - gap - H > 0) {
    return { bottom: window.innerHeight - rect.top + pad + gap, left: clampLeft(rect.left) };
  }
  return null;
}
