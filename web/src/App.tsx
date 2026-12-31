import { type FormEvent, type MouseEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  type Photo,
  type Plan,
  type Step,
  type Version,
  answerPlan,
  decidePlan,
  deletePlan,
  getMe,
  getPhotos,
  getPlan,
  getVersions,
  retryPlan,
  signIn,
  signOut,
  startPlan,
  watchPlan,
} from "./api";
import { Decide } from "./Decide";
import { Editor } from "./Editor";
import { Footer } from "./Footer";
import { type Language, TEXT, type Words } from "./i18n";
import { Logo } from "./Logo";
import { MyPlans } from "./MyPlans";
import { PlanView } from "./PlanView";
import { Progress } from "./Progress";
import { Remove } from "./Remove";
import { SignIn } from "./SignIn";
import { translate } from "./translate";
import { TripForm } from "./TripForm";

// The plan's id is kept in the address, so a reload or a bookmark finds it again.
const fromAddress = () => /^#plan=([\w-]+)$/.exec(window.location.hash)?.[1] ?? null;

const LIST = "#plans";

const message = (problem: unknown) => (problem instanceof Error ? problem.message : String(problem));

export function App() {
  const [language, setLanguage] = useState<Language>("vi");
  // The signed-in email: undefined until the server has said, null when nobody is signed in.
  const [me, setMe] = useState<string | null | undefined>(undefined);
  const [runId, setRunId] = useState(fromAddress);
  const [listing, setListing] = useState(() => window.location.hash === LIST);
  const [viewing, setViewing] = useState<number | null>(null); // an older version
  const [editing, setEditing] = useState(false);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [photos, setPhotos] = useState<Photo[]>([]);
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
      setListing(window.location.hash === LIST);
      setViewing(null);
      setPlan(null);
      setSteps([]);
      setVersions([]);
      setError(null);
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  // Shows a problem. An ended session shows the sign-in page instead.
  const report = useCallback((problem: unknown) => {
    if (problem instanceof ApiError && problem.status === 401) setMe(null);
    else setError(message(problem));
  }, []);

  useEffect(() => {
    getMe()
      .then((found) => setMe(found.email))
      .catch((problem) => {
        setMe(null);
        report(problem);
      });
  }, [report]);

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
    if (!runId || !me) return;
    setSteps([]);
    refresh(runId).catch(report);
    return watchPlan(
      runId,
      (step) => {
        setSteps((seen) => [...seen, step]);
        setPlan((known) =>
          known && known.status === "queued" ? { ...known, status: "running" } : known,
        );
      },
      () => void refresh(runId).catch(report),
    );
  }, [me, runId, round, refresh, report]);

  // Asked for again only when the places change, as after an edit.
  const places = [
    ...(plan?.plan?.activities?.data?.activities ?? []),
    ...(plan?.plan?.activities?.data?.unlocated ?? []),
  ]
    .map((one) => one.name)
    .join("\n");
  useEffect(() => {
    setPhotos([]);
    if (!runId || !places) return;
    let current = true;
    void getPhotos(runId).then((found) => current && setPhotos(found));
    return () => {
      current = false;
    };
  }, [runId, places]);

  async function attempt(work: () => Promise<Plan>) {
    setBusy(true);
    setError(null);
    try {
      const next = await work();
      window.history.replaceState(null, "", `#plan=${next.run_id}`);
      setViewing(null);
      setEditing(false);
      setPlan(next);
      setRunId(next.run_id);
      setRound((count) => count + 1);
    } catch (problem) {
      report(problem);
      // Someone else, such as another tab, may have moved the plan on.
      if (runId && problem instanceof ApiError && problem.status === 409) {
        await refresh(runId).catch(() => {});
      }
    } finally {
      setBusy(false);
    }
  }

  /** Moves to the new plan form, the list of plans, or one plan. */
  function go(address: string) {
    window.history.pushState(null, "", address || window.location.pathname);
    setRunId(fromAddress());
    setListing(window.location.hash === LIST);
    setViewing(null);
    setEditing(false);
    setPlan(null);
    setSteps([]);
    setVersions([]);
    setError(null);
  }

  const restart = () => go("");

  async function remove(id: string) {
    setBusy(true);
    setError(null);
    try {
      await deletePlan(id);
      restart();
    } catch (problem) {
      report(problem);
    } finally {
      setBusy(false);
    }
  }

  async function enter(email: string, password: string) {
    setBusy(true);
    setError(null);
    try {
      setMe((await signIn(email, password)).email);
    } catch (problem) {
      setError(message(problem)); // here a 401 means a wrong password, which must be shown
    } finally {
      setBusy(false);
    }
  }

  async function leave() {
    setError(null);
    try {
      await signOut();
      restart();
      setMe(null);
    } catch (problem) {
      report(problem);
    }
  }

  const toggle = () => setLanguage(language === "vi" ? "en" : "vi");
  // Scrolls without changing the address, which holds the plan's id.
  function jump(event: MouseEvent, id: string) {
    event.preventDefault();
    document.getElementById(id)?.scrollIntoView();
  }

  const shown = plan?.plan;
  const working = plan?.status === "queued" || plan?.status === "running";
  const old = versions.find((one) => one.version === viewing);

  return (
    <>
      <header>
        <div className="wrap">
          <button type="button" className="brand" onClick={restart} title={t.home}>
            <Logo />
          </button>
          <nav>
            {me && !runId && !listing && (
              <>
                <a href="#explore" onClick={(event) => jump(event, "explore")}>
                  {t.explore}
                </a>
                <a href="#how" onClick={(event) => jump(event, "how")}>
                  {t.how}
                </a>
              </>
            )}
            {me && !listing && (
              <button type="button" className="quiet" onClick={() => go(LIST)}>
                {t.myPlans}
              </button>
            )}
            {me && (runId || listing) && (
              <button type="button" className="dark" onClick={restart}>
                {t.newTrip}
              </button>
            )}
            {me && (
              <button type="button" className="quiet" title={me} onClick={() => void leave()}>
                {t.signOut}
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

      <main className={runId || listing ? "plan" : undefined}>
        {error && (
          <p role="alert" className="error">
            {t.failed}: {translate(error, language)}
          </p>
        )}

        {me === null && <SignIn t={t} busy={busy} onSignIn={(e, p) => void enter(e, p)} />}

        {me && (
          <>
          {listing && (
            <MyPlans
              t={t}
              language={language}
              onOpen={(id) => go(`#plan=${id}`)}
              onProblem={report}
            />
          )}

          {!runId && !listing && (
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
          {old && (
            <p className="card">
              {t.viewing(old.version)}{" "}
              <button type="button" className="quiet" onClick={() => setViewing(null)}>
                {t.backToLatest}
              </button>
            </p>
          )}
          {old && <PlanView plan={old.content} t={t} language={language} photos={photos} />}

          {plan && shown && !old && (
            <div className={working ? "stale" : undefined}>
              <PlanView plan={shown} t={t} language={language} photos={photos} />
            </div>
          )}

          {plan?.status === "waiting_approval" && shown?.itinerary?.data && !old && (
            <>
              <p className="actions">
                <button type="button" className="quiet" onClick={() => setEditing(!editing)}>
                  {editing ? t.editClose : t.editOpen}
                </button>
              </p>
              {editing && (
                <Editor
                  key={shown.version}
                  plan={shown}
                  t={t}
                  language={language}
                  busy={busy}
                  onDecide={(decision) => void attempt(() => decidePlan(plan.run_id, decision))}
                />
              )}
            </>
          )}

          {plan?.status === "waiting_approval" && shown && !old && (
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
                    {one.version !== plan?.plan?.version && (
                      <>
                        {" "}
                        <button type="button" className="quiet" onClick={() => setViewing(one.version)}>
                          {t.viewVersion}
                        </button>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {plan && !working && (
            <Remove key={plan.run_id} t={t} busy={busy} onRemove={() => void remove(plan.run_id)} />
          )}

          {plan?.cost_usd && (
            <p className="note">
              {t.cost}: US${Number(plan.cost_usd).toFixed(4)}
            </p>
          )}
          </>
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
