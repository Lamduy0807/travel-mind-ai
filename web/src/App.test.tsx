// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

const trip = {
  id: "t1",
  requirements: {
    origin: "TP.HCM",
    destination: "Đà Lạt",
    start_date: "2027-01-15",
    duration_days: 4,
    guest_count: 5,
    budget_per_person: { minimum: null, maximum: "3500000", currency: "VND" },
    transport_preference: null,
    accommodation: null,
  },
};

function serve(...replies: [number, unknown][]) {
  const fetch = vi.fn(async (_url: string, _options?: RequestInit) => {
    const [status, body] = replies.shift()!;
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function send(text: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("asks the follow-up question, then shows the trip, facts and sources", async () => {
  const previous = { draft: {}, missing: ["guest_count"], invalid: [] };
  const run = {
    id: "r1",
    status: "success",
    warnings: [],
    cost_usd: "0.028",
    facts: [
      { subject: "Lake A", attribute: "price", value: "free", status: "estimated", source_ids: ["s2"] },
    ],
  };
  const source = { id: "x", agent_run_id: "r1", retrieved_at: "2026-12-01T00:00:00Z" };
  const fetch = serve(
    [200, { status: "needs_input", question: "Có bao nhiêu người đi?", trip: null, previous }],
    [201, { status: "created", question: null, trip, previous: null }],
    [200, run],
    [200, [
      { ...source, key: "s2", title: "Guide", url: "https://example.com/a" },
      { ...source, id: "y", agent_run_id: "old", key: "s9", title: "Old run", url: null },
    ]],
  );
  render(<App />);

  send("Đi Đà Lạt");
  await screen.findByText("Có bao nhiêu người đi?");
  send("5 người");
  await screen.findByText("TP.HCM → Đà Lạt");
  expect(JSON.parse(String(fetch.mock.calls[1]![1]!.body)).previous).toEqual(previous);

  fireEvent.click(screen.getByRole("button", { name: "Tìm hiểu điểm đến" }));
  await screen.findByText("Lake A");
  expect(screen.getByText("chưa kiểm chứng")).toBeTruthy();
  expect(screen.getByRole("link", { name: "[1]" }).getAttribute("href")).toBe("#source-s2");
  expect(screen.getByRole("link", { name: "Guide" }).getAttribute("rel")).toContain("noopener");
  expect(screen.queryByText("Old run")).toBeNull();
});

test("shows the reason when a request fails", async () => {
  serve([502, { detail: "Claude API timed out" }]);
  render(<App />);

  send("Đi Đà Lạt");

  expect((await screen.findByRole("alert")).textContent).toContain("Claude API timed out");
});

test("switches the interface to English", () => {
  render(<App />);

  fireEvent.click(screen.getByRole("button", { name: "English" }));

  expect(screen.getByText("Describe your trip")).toBeTruthy();
});
