"use client";

import { createContext, useContext, useMemo, useState } from "react";

type Selection = {
  /** The key of the field the reviewer clicked (lib/locations.ts `fieldKey`), or null. */
  selected: string | null;
  /** Whether the document scrolls to the field; not when it sits below the clicked place. */
  follow: boolean;
  select: (key: string | null, follow?: boolean) => void;
};

const SelectionContext = createContext<Selection>({
  selected: null,
  follow: true,
  select: () => undefined,
});

/** Shares the clicked field between the notes, the fields table and the document. */
export function SelectionProvider({ children }: { children: React.ReactNode }) {
  const [selection, setSelection] = useState<Omit<Selection, "select">>({
    selected: null,
    follow: true,
  });
  const value = useMemo(
    () => ({
      ...selection,
      select: (selected: string | null, follow = true) =>
        setSelection({ selected, follow }),
    }),
    [selection],
  );
  return (
    <SelectionContext.Provider value={value}>
      {children}
    </SelectionContext.Provider>
  );
}

export function useSelection(): Selection {
  return useContext(SelectionContext);
}
