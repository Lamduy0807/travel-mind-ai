import { type FormEvent, type MouseEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  type Plan,
  type Step,
  type Version,
  answerPlan,
  decidePlan,
  getPlan,
  getVersions,
  retryPlan,
  startPlan,
  watchPlan,
} from "./api";
import { Decide } from "./Decide";
import { Footer } from "./Footer";
import { type Language, TEXT, type Words } from "./i18n";
import { Logo } from "./Logo";
import { PlanView } from "./PlanView";
import { Progress } from "./Progress";
import { translate } from "./translate";
import { TripForm } from "./TripForm";

// The plan's id is kept in the address, so a reload or a bookmark finds it again.
const fromAddress = () => /^#plan=([\w-]+)$/.exec(window.location.hash)?.[1] ?? null;

const message = (problem: unknown) => (problem instanceof Error ? problem.message : String(problem));

export function App() {
  const [language, setLanguage] = useState<Language>("vi");
  const [runId, setRunId] = useState(fromAddress);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [round, setRound] = useState(0); // grows each time the worker is given more to do
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const t = TEXT[language];

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  useEffect(() => {
    const follow = () => {
      setRunId(fromAddress());
      setPlan(null);
      setSteps([]);
      setVersions([]);
      setError(null);
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  const asked = useRef(0);
  const refresh = useCallback(async (id: string) => {
    const request = ++asked.current;
    const latest = await getPlan(id);
    const history = latest.plan?.version ? await getVersions(id) : [];
    // Ignore it if the organizer has moved on, or a newer request has been made since.
    if (fromAddress() !== id || request !== asked.current) return;
    setPlan(latest);
    setVersions(history);
  }, []);

  // Load the plan, then listen until the worker stops.
  useEffect(() => {
    if (!runId) return;
    setSteps([]);
    const failed = (problem: unknown) => setError(message(problem));
    refresh(runId).catch(failed);
    return watchPlan(
      runId,
      (step) => {
        setSteps((seen) => [...seen, step]);
        setPlan((known) =>
          known && known.status === "queued" ? { ...known, status: "running" } : known,
        );
      },
      () => void refresh(runId).catch(failed),
    );
  }, [runId, round, refresh]);

  async function attempt(work: () => Promise<Plan>) {
    setBusy(true);
    setError(null);
    try {
      const next = await work();
      window.history.replaceState(null, "", `#plan=${next.run_id}`);
      setPlan(next);
      setRunId(next.run_id);
      setRound((count) => count + 1);
    } catch (problem) {
      setError(message(problem));
      // Someone else, such as another tab, may have moved the plan on.
      if (runId && problem instanceof ApiError && problem.status === 409) {
        await refresh(runId).catch(() => {});
      }
    } finally {
      setBusy(false);
    }
  }

  function restart() {
    window.history.pushState(null, "", window.location.pathname);
    setRunId(null);
    setPlan(null);
    setSteps([]);
    setVersions([]);
    setError(null);
  }

  const toggle = () => setLanguage(language === "vi" ? "en" : "vi");
  // Scrolls without changing the address, which holds the plan's id.
  function jump(event: MouseEvent, id: string) {
    event.preventDefault();
    document.getElementById(id)?.scrollIntoView();
  }

  const shown = plan?.plan;
  const working = plan?.status === "queued" || plan?.status === "running";

  return (
    <>
      <header>
        <div className="wrap">
          <button type="button" className="brand" onClick={restart} title={t.home}>
            <Logo />
          </button>
          <nav>
            {!runId && (
              <>
                <a href="#explore" onClick={(event) => jump(event, "explore")}>
                  {t.explore}
                </a>
                <a href="#how" onClick={(event) => jump(event, "how")}>
                  {t.how}
                </a>
              </>
            )}
            {runId && (
              <button type="button" className="dark" onClick={restart}>
                {t.newTrip}
              </button>
            )}
            <button
              type="button"
              className="outline"
              lang={language === "vi" ? "en" : "vi"}
              onClick={toggle}
            >
              {t.otherLanguage}
            </button>
          </nav>
        </div>
      </header>

      <main className={runId ? "plan" : undefined}>
        {error && (
          <p role="alert" className="error">
            {t.failed}: {translate(error, language)}
          </p>
        )}

        {!runId && (
          <TripForm
            t={t}
            busy={busy}
            onStart={(input) => void attempt(() => startPlan(input, language))}
          />
        )}

        {plan && <Progress steps={steps} status={plan.status} t={t} />}

        {plan?.status === "waiting_answer" && shown?.question && (
          <Question
            key={shown.question}
            question={shown.question}
            t={t}
            busy={busy}
            onAnswer={(answer) => void attempt(() => answerPlan(plan.run_id, answer))}
          />
        )}

        {plan?.status === "failed" && (
          <section className="card">
            <p role="alert" className="error">
              {plan.error && translate(plan.error, language)}
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() => void attempt(() => retryPlan(plan.run_id))}
            >
              {t.retry}
            </button>
          </section>
        )}

        {plan?.status === "done" && shown?.version_status && (
          <p className={`card outcome ${shown.version_status}`}>
            {shown.version_status === "approved" ? t.approved : t.rejected}
          </p>
        )}

        {/* While a change is being worked on, the version it replaces stays visible but dimmed. */}
        {plan && shown && (
          <div className={working ? "stale" : undefined}>
            <PlanView plan={shown} t={t} language={language} />
          </div>
        )}

        {plan?.status === "waiting_approval" && shown && (
          <Decide
            key={shown.version}
            plan={shown}
            t={t}
            busy={busy}
            onDecide={(decision) => void attempt(() => decidePlan(plan.run_id, decision))}
          />
        )}

        {versions.length > 0 && (
          <section className="card">
            <h2>{t.versions}</h2>
            <ul>
              {versions.map((one) => (
                <li key={one.version}>
                  {t.version} {one.version}: {t.versionStatus[one.status]}
                  {one.change && ` · ${translate(one.change, language)}`}
                </li>
              ))}
            </ul>
          </section>
        )}

        {plan?.cost_usd && (
          <p className="note">
            {t.cost}: US${Number(plan.cost_usd).toFixed(4)}
          </p>
        )}
      </main>

      <Footer t={t} onLanguage={toggle} />
    </>
  );
}

function Question({
  question,
  t,
  busy,
  onAnswer,
}: {
  question: string;
  t: Words;
  busy: boolean;
  onAnswer: (answer: string) => void;
}) {
  const [answer, setAnswer] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (answer.trim()) onAnswer(answer.trim());
  }

  return (
    <form className="card" onSubmit={submit}>
      <p className="question">{question}</p>
      <div className="field">
        <label htmlFor="answer">{t.answer}</label>
        <textarea
          id="answer"
          rows={2}
          maxLength={1000}
          value={answer}
          onChange={(event) => setAnswer(event.target.value)}
        />
      </div>
      <div className="actions">
        <button type="submit" disabled={busy || !answer.trim()}>
          {t.send}
        </button>
      </div>
    </form>
  );
}
