"use client";

import { Upload } from "lucide-react";
import { useState } from "react";
import { ACCEPTED_FILES, api, fileKindOf, type DocType } from "@/lib/api";
import { emptyEditing, SchemaEditor, toDocTypeIn, type Editing } from "./SchemaEditor";

type Mode = "auto" | "existing" | "new";

// Two steps: (1) choose WHAT to extract – let the AI pick a schema, pick one yourself, or
// describe a new one with the schema assistant – then (2) drop the PDFs.
// Uploads run in parallel; the backend returns immediately and processes in the background.
// The page owns `inputRef`, so other buttons (e.g. a quick action) can open the file picker too.
export function UploadZone({
  onUploaded,
  inputRef,
  docTypes,
  onTypesChanged,
  canCreateSchema,
}: {
  onUploaded: () => void;
  inputRef: React.RefObject<HTMLInputElement | null>;
  docTypes: DocType[];
  onTypesChanged: () => Promise<unknown>;
  canCreateSchema: boolean; // creating schemas is an admin task
}) {
  const [mode, setMode] = useState<Mode>("auto");
  const [typeKey, setTypeKey] = useState("invoice");
  const [editing, setEditing] = useState<Editing>(emptyEditing);
  const [notice, setNotice] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);

  const selected = docTypes.find((t) => t.key === typeKey);
  const canUpload = mode !== "new";

  async function saveSchema() {
    setErrors([]);
    try {
      const saved = await api.createDocType(toDocTypeIn(editing));
      await onTypesChanged();
      setTypeKey(saved.key);
      setMode("existing");
      setEditing(emptyEditing());
      setNotice(`Schema „${saved.name}“ gespeichert – jetzt die PDFs hochladen.`);
    } catch (e) {
      setErrors([(e as Error).message]);
    }
  }

  async function handleFiles(list: FileList | null) {
    const files = Array.from(list ?? []);
    if (files.length === 0 || !canUpload) return;
    setErrors([]);
    setNotice(null);
    setUploading(files.length);

    const docType = mode === "auto" ? "auto" : typeKey;
    const results = await Promise.allSettled(
      files.map(async (f) => {
        if (!fileKindOf(f.name)) throw new Error("nur PDF, Word (.docx) oder Excel (.xlsx)");
        await api.upload(f, docType);
      }),
    );
    setErrors(
      results.flatMap((r, i) => (r.status === "rejected" ? [`${files[i].name}: ${(r.reason as Error).message}`] : [])),
    );
    setUploading(0);
    onUploaded();
  }

  const modeButton = (m: Mode, label: string) => (
    <button
      type="button"
      onClick={() => setMode(m)}
      className={`rounded-md px-3 py-1.5 text-sm ${mode === m ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
    >
      {label}
    </button>
  );

  return (
    <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-4">
      <div className="space-y-3">
        <p className="text-sm font-medium">1. Was soll extrahiert werden?</p>
        <div className="flex w-fit flex-wrap rounded-lg border border-slate-200 bg-slate-50 p-1">
          {modeButton("auto", "Automatisch erkennen")}
          {modeButton("existing", "Vorhandenes Schema")}
          {canCreateSchema && modeButton("new", "Neues Schema beschreiben")}
        </div>

        {mode === "auto" && (
          <p className="text-sm text-slate-500">
            Die KI erkennt den Dokumenttyp und extrahiert mit dem passenden Schema:{" "}
            {docTypes.map((t) => t.name).join(", ")}. Unsichere Erkennung landet in „Prüfen“.
          </p>
        )}

        {mode === "existing" && (
          <div className="space-y-2">
            <select
              value={typeKey}
              onChange={(e) => setTypeKey(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              {docTypes.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.name}
                  {t.builtin ? "" : " (eigenes Schema)"}
                </option>
              ))}
            </select>
            {/* Show exactly which fields will be extracted – the schema is the contract with the AI */}
            {selected && (
              <div className="flex flex-wrap gap-1.5">
                {selected.fields.map((f) => (
                  <span key={f.key} className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                    {f.label}
                    {f.required && <span className="text-amber-600"> *</span>}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {mode === "new" && (
          <SchemaEditor editing={editing} onChange={setEditing} onSave={saveSchema} saveLabel="Schema speichern" />
        )}
      </div>

      <div className="space-y-2">
        <p className={`text-sm font-medium ${canUpload ? "" : "text-slate-400"}`}>2. Dateien hochladen</p>
        <button
          type="button"
          disabled={!canUpload}
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            if (canUpload) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFiles(e.dataTransfer.files);
          }}
          className={`flex w-full items-center justify-center gap-3 rounded-lg border-2 border-dashed px-6 py-5 text-sm transition disabled:cursor-not-allowed disabled:opacity-50 ${
            dragging ? "border-blue-500 bg-blue-50" : "border-slate-300 bg-white hover:border-blue-400 hover:bg-slate-50"
          }`}
        >
          <Upload className="h-5 w-5 text-blue-700" />
          <span className="font-medium text-slate-800">
            {!canUpload
              ? "Erst das neue Schema speichern"
              : uploading
                ? `${uploading} Datei(en) werden hochgeladen…`
                : `Dateien hierher ziehen${mode === "existing" && selected ? ` – Schema „${selected.name}“` : ""}`}
          </span>
          {canUpload && <span className="text-slate-500">PDF, Word, Excel · auch lange Dokumente und Scans · max. 20 MB</span>}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPTED_FILES}
          multiple
          hidden
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = ""; // allow selecting the same file again (duplicate demo)
          }}
        />
      </div>

      {notice && <p className="text-sm text-green-700">{notice}</p>}
      {errors.length > 0 && (
        <ul className="space-y-1 text-sm text-red-700">
          {errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
