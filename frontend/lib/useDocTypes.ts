"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type DocType } from "./api";

// Loads the document types (schemas) once per page; most pages need their names and fields.
export function useDocTypes() {
  const [types, setTypes] = useState<DocType[]>([]);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(
    () =>
      api
        .listDocTypes()
        .then((t) => {
          setTypes(t);
          setError(null);
        })
        .catch((e) => setError((e as Error).message)),
    [],
  );

  useEffect(() => {
    reload();
  }, [reload]);

  const byKey = (key: string | null | undefined) => types.find((t) => t.key === key);
  const nameOf = (key: string | null | undefined) => (key ? (byKey(key)?.name ?? key) : "–");
  return { types, byKey, nameOf, reload, error };
}
