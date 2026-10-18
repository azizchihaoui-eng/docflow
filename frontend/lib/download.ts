import { api } from "./api";

// Downloads the approval CSV of one document type. Fetches first, so a missing export
// can be shown as a friendly message instead of opening a JSON error page.
export async function downloadExport(docType: string, filename: string): Promise<boolean> {
  const res = await fetch(api.exportUrl(docType), { credentials: "include" });
  if (!res.ok) return false;
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
  URL.revokeObjectURL(url);
  return true;
}
