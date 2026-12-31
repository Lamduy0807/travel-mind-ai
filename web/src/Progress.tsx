import type { PlanStatus, Step } from "./api";
import type { Words } from "./i18n";

// Workflow steps shown under one line of the list.
const SHOWN_AS: Record<string, string> = {
  ask_user: "extract",
  combine: "itinerary",
  revise: "review",
  replan: "extract",
  approval: "save_draft",
};

export function Progress({ steps, status, t }: { steps: Step[]; status: PlanStatus; t: Words }) {
  const latest = new Map<string, Step["status"]>();
  for (const step of steps) {
    // Waiting for the organizer is what the status line says, not a state of the list.
    if (step.step === "approval" || step.step === "ask_user") continue;
    latest.set(SHOWN_AS[step.step] ?? step.step, step.status);
  }
  const working = status === "queued" || status === "running";

  return (
    <section className="card">
      <h2>{t.progress}</h2>
      <p role="status" className="state">
        {working && <span className="spinner" aria-hidden="true" />}
        {t.statuses[status]}
      </p>
      {status === "queued" && <p className="note">{t.slowQueue}</p>}
      <ol className="steps">
        {Object.entries(t.steps).map(([name, label]) => {
          const state = latest.get(name) ?? "pending";
          return (
            <li key={name} className={state}>
              <span className="mark" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="14" height="14">
                  {state === "finished" && <path d="M5 13l4 4L19 7" />}
                  {state === "failed" && <path d="M6 6l12 12M18 6L6 18" />}
                </svg>
              </span>
              <span>{label}</span>
              <small>{t.stepStatus[state]}</small>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
