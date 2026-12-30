// Mirrors src/travelmind/api/schemas.py. Only the fields the page uses are listed.

export interface Trip {
  id: string;
  requirements: {
    origin: string;
    destination: string;
    start_date: string;
    duration_days: number;
    guest_count: number;
    budget_per_person: { minimum: string | null; maximum: string; currency: string } | null;
    transport_preference: string | null;
    accommodation: { type: string | null; minimum_bedrooms: number | null } | null;
  };
}

export interface CreateReply {
  status: "created" | "needs_input";
  trip: Trip | null;
  question: string | null;
  previous: unknown;
}

export interface Fact {
  subject: string;
  attribute: string;
  value: string | { amount: string; currency: string } | null;
  status: "verified" | "estimated" | "user_provided" | "missing";
  source_ids: string[];
}

export interface Run {
  id: string;
  status: "success" | "partial" | "failed" | "needs_input";
  facts: Fact[];
  warnings: string[];
  cost_usd: string | null;
}

export interface Source {
  id: string;
  agent_run_id: string;
  key: string;
  title: string;
  url: string | null;
  retrieved_at: string;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const detail = problem?.detail;
    throw new Error(typeof detail === "string" ? detail : `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const createTrip = (text: string, previous: unknown, language: string) =>
  call<CreateReply>("/trips", { text, language, ...(previous ? { previous } : {}) });

export const researchTrip = (tripId: string) => call<Run>(`/trips/${tripId}/research`, {});

export const getSources = (tripId: string) => call<Source[]>(`/trips/${tripId}/sources`);
