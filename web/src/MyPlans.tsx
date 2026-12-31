import { useCallback, useEffect, useState } from "react";
import { deletePlan, listPlans, type PlanSummary } from "./api";
import { day } from "./format";
import type { Language, Words } from "./i18n";
import { Remove } from "./Remove";

export function MyPlans({
  t,
  language,
  onOpen,
  onProblem,
}: {
  t: Words;
  language: Language;
  onOpen: (runId: string) => void;
  onProblem: (problem: unknown) => void;
}) {
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    setFailed(false);
    try {
      setPlans(await listPlans());
    } catch (problem) {
      setFailed(true);
      onProblem(problem);
    }
  }, [onProblem]);
  useEffect(() => {
    void load();
  }, [load]);

  async function remove(runId: string) {
    setBusy(true);
    try {
      await deletePlan(runId);
    } catch (problem) {
      onProblem(problem);
    }
    await load();
    setBusy(false);
  }

  return (
    <section className="card">
      <h2>{t.myPlans}</h2>
      {plans === null && !failed && <p className="note">{t.loading}</p>}
      {failed && (
        <button type="button" className="quiet" onClick={() => void load()}>
          {t.retry}
        </button>
      )}
      {plans?.length === 0 && <p className="note">{t.noPlans}</p>}
      <ul className="my-plans">
        {plans?.map((plan) => (
          <li key={plan.run_id}>
            <button type="button" className="quiet" onClick={() => onOpen(plan.run_id)}>
              {plan.destination ? `${plan.origin} → ${plan.destination}` : t.untitled}
            </button>
            <span className="note">
              {plan.start_date && `${day(plan.start_date, language)} · `}
              {plan.duration_days && `${t.days}: ${plan.duration_days} · `}
              {plan.status === "done" && plan.version_status
                ? t.versionStatus[plan.version_status]
                : t.planStatus[plan.status]}
              {" · "}
              {t.created} {plan.created_at.slice(0, 10)}
            </span>
            {plan.status !== "queued" && plan.status !== "running" && (
              <Remove t={t} busy={busy} onRemove={() => void remove(plan.run_id)} />
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
