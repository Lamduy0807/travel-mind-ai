import { useState } from "react";
import type { Words } from "./i18n";

interface Props {
  t: Words;
  busy: boolean;
  onRemove: () => void;
}

/** Deleting cannot be undone, so it takes a second press. */
export function Remove({ t, busy, onRemove }: Props) {
  const [sure, setSure] = useState(false);
  return (
    <p className="actions">
      <button
        type="button"
        className="danger"
        disabled={busy}
        onClick={() => (sure ? onRemove() : setSure(true))}
      >
        {sure ? t.removeAgain : t.remove}
      </button>
    </p>
  );
}
