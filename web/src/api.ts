// Mirrors src/travelmind/api/plans.py and the results inside a plan snapshot.
// Only the fields the page uses are listed.

export type FactStatus = "verified" | "estimated" | "user_provided" | "missing";

export interface Money {
  amount: string;
  currency: string;
}

export interface Source {
  id: string;
  title: string;
  url: string | null;
  retrieved_at: string;
}

export interface Fact {
  subject: string;
  attribute: string;
  value: string | Money | null;
  status: FactStatus;
  source_ids: string[];
}

/** Source ids are only unique within the result that lists them. */
export interface Result<Data> {
  status: "success" | "partial" | "failed" | "needs_input";
  data: Data | null;
  facts: Fact[];
  sources: Source[];
  warnings: string[];
}

export interface Place {
  address: string;
  source: Source;
}

export interface TransportOption {
  mode: string;
  operator: string | null;
  price_low: Money | null;
  price_high: Money | null;
  status: FactStatus;
  source_ids: string[];
}

export interface Stay {
  name: string;
  fit: "suitable" | "unconfirmed" | "rejected";
  reason: string | null;
  bedrooms: number | null;
  price_low: Money | null;
  price_high: Money | null;
  status: FactStatus;
  source_ids: string[];
}

export interface Activity {
  name: string;
  location: Place | null;
  opening_hours: string | null;
  hours_source_id: string | null;
  fee_low: Money | null;
  fee_high: Money | null;
  fee_source_id: string | null;
  source_ids: string[];
  flags: string[];
}

export interface Photo {
  name: string;
  url: string;
  page_url: string;
  author: string | null;
  license: string;
  retrieved_at: string;
}

export interface ScheduleItem {
  kind: "activity" | "meal" | "free";
  name: string;
  start: string;
  end: string;
  place: Place | null;
  opens: string | null;
  closes: string | null;
  travel_minutes: number | null;
  notes: string[];
}

export interface ItineraryData {
  days: { date: string; items: ScheduleItem[] }[];
  unscheduled: { name: string; reason: string }[];
  violations: { day: string; item: string; problem: string; detail: string }[];
  assumptions: string[];
}

export interface Budget {
  currency: string;
  lines: {
    item: {
      category: string;
      label: string;
      basis: string;
      amount: Money | null;
      status: FactStatus;
      source_ids: string[];
    };
    group_total: string | null;
  }[];
  known_total: string;
  known_per_person: string;
  missing: string[];
  has_estimates: boolean;
  verdict: "within_budget" | "over_budget" | "unknown" | "no_budget";
  over_by_per_person: string | null;
  warnings: string[];
}

export interface MotorbikeInput {
  rented: boolean | null;
  fuel_price_per_litre: Money | null;
  rental_price_per_day: Money | null;
}

export interface Requirements {
  origin: string;
  destination: string;
  start_date: string;
  duration_days: number;
  guest_count: number;
  budget_per_person: { minimum: string | null; maximum: string; currency: string } | null;
  transport_preference: string | null;
  motorbike?: MotorbikeInput | null;
  departure_time?: string | null;
  return_time?: string | null;
  accommodation: { type: string | null; minimum_bedrooms: number | null } | null;
}

export interface Snapshot {
  question: string | null;
  changes?: number;
  edits?: number;
  version?: number;
  version_status?: "draft" | "approved" | "rejected";
  requirements?: Requirements;
  research?: Result<unknown>;
  transport?: Result<{ options: TransportOption[] }>;
  accommodation?: Result<{ stays: Stay[] }>;
  activities?: Result<{ activities: Activity[]; unlocated: Activity[] }>;
  itinerary?: Result<ItineraryData>;
  budget?: Budget;
  warnings?: string[];
  failed_agents?: string[];
}

export type PlanStatus =
  | "queued"
  | "running"
  | "waiting_answer"
  | "waiting_approval"
  | "done"
  | "failed";

export interface Plan {
  run_id: string;
  status: PlanStatus;
  error: string | null;
  cost_usd: string | null;
  plan: Snapshot | null;
}

export interface Version {
  version: number;
  status: "draft" | "approved" | "rejected";
  change: string | null;
  content: Snapshot;
}

export interface PlanSummary {
  run_id: string;
  status: PlanStatus;
  created_at: string;
  origin: string | null;
  destination: string | null;
  start_date: string | null;
  duration_days: number | null;
  version: number | null;
  version_status: "draft" | "approved" | "rejected" | null;
}

export interface Step {
  step: string;
  status: "started" | "finished" | "waiting" | "failed";
}

export interface PlannedVisit {
  name: string;
  minutes: number;
}

export type Decision =
  | { action: "approve" | "reject" }
  | { action: "edit"; remove: string[]; days: PlannedVisit[][] }
  | { action: "change"; text?: string; remove: string[];
      motorbike?: MotorbikeInput;
      departure_time?: string;
      return_time?: string;
    };

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
): Promise<Response> {
  // The session cookie goes along by itself, because the page and the API share an address.
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const detail = problem?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => (typeof item === "string" ? item : item?.msg)).join("; ")
      : detail;
    throw new ApiError(
      typeof message === "string" && message ? message : `HTTP ${response.status}`,
      response.status,
    );
  }
  return response;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  return (await request(`/plans${path}`, body)).json() as Promise<T>;
}

export interface Me {
  email: string;
}

export const getMe = async () => (await request("/auth/me")).json() as Promise<Me>;
export const signIn = async (email: string, password: string) =>
  (await request("/auth/login", { email, password })).json() as Promise<Me>;
export const signOut = async () => void (await request("/auth/logout", {}));

const id = (runId: string) => `/${encodeURIComponent(runId)}`;

export const startPlan = (
  input: { text: string } | { requirements: unknown },
  language: string,
) => call<Plan>("", { ...input, language });
export const listPlans = () => call<PlanSummary[]>("");
export const getPlan = (runId: string) => call<Plan>(id(runId));
export const answerPlan = (runId: string, answer: string) =>
  call<Plan>(`${id(runId)}/answer`, { answer });
export const decidePlan = (runId: string, decision: Decision) =>
  call<Plan>(`${id(runId)}/decision`, decision);
export const deletePlan = async (runId: string) =>
  void (await request(`/plans${id(runId)}`, undefined, "DELETE"));
export const retryPlan = (runId: string) => call<Plan>(`${id(runId)}/retry`, {});
export const getVersions = (runId: string) => call<Version[]>(`${id(runId)}/versions`);

/**
 * Calls `onStep` for each step of the plan, past and new, until it stops working.
 * Returns a function that stops listening.
 */
export function watchPlan(runId: string, onStep: (step: Step) => void, onEnd: () => void) {
  const stream = new EventSource(`/api/v1/plans${id(runId)}/events`);
  stream.addEventListener("step", (event) => onStep(JSON.parse(event.data) as Step));
  stream.addEventListener("status", () => {
    stream.close(); // or the browser would reconnect for ever
    onEnd();
  });
  // Dropped connections are retried by the browser, which resumes from the last step it got.
  // A refusal, such as an ended session, closes the stream for good: then ask what happened.
  stream.addEventListener("error", () => {
    if (stream.readyState === EventSource.CLOSED) onEnd();
  });
  return () => stream.close();
}

/** Pictures of the plan's places. A plan reads fine without them, so a failure gives none. */
export async function getPhotos(runId: string): Promise<Photo[]> {
  try {
    const found = await (await request(`/plans/${encodeURIComponent(runId)}/photos`)).json();
    return Array.isArray(found) ? found : [];
  } catch {
    return [];
  }
}
