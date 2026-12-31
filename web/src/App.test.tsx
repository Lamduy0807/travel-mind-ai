// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

class FakeStream {
  static all: FakeStream[] = [];
  closed = false;
  private listeners = new Map<string, (event: { data: string }) => void>();
  constructor(readonly url: string) {
    FakeStream.all.push(this);
  }
  addEventListener(type: string, listener: (event: { data: string }) => void) {
    this.listeners.set(type, listener);
  }
  close() {
    this.closed = true;
  }
  emit(type: string, data: unknown) {
    act(() => this.listeners.get(type)?.({ data: JSON.stringify(data) }));
  }
}

const stream = () => FakeStream.all.at(-1)!;

const source = (id: string, title: string, url: string | null = "https://example.com/a") => ({
  id,
  title,
  url,
  retrieved_at: "2026-12-01T00:00:00Z",
});
const result = (data: unknown, sources: unknown[] = []) => ({
  status: "success",
  data,
  facts: [],
  sources,
  warnings: [],
});
const vnd = (amount: string) => ({ amount, currency: "VND" });

const snapshot = {
  question: null,
  changes: 0,
  version: 1,
  version_status: "draft",
  requirements: {
    origin: "TP.HCM",
    destination: "Đà Lạt",
    start_date: "2027-01-15",
    duration_days: 2,
    guest_count: 5,
    budget_per_person: { minimum: null, maximum: "3500000", currency: "VND" },
    transport_preference: null,
    accommodation: null,
  },
  transport: result(
    {
      options: [
        {
          mode: "bus",
          operator: "Bus A",
          price_low: vnd("200000"),
          price_high: vnd("300000"),
          status: "estimated",
          source_ids: ["s1"],
        },
      ],
    },
    [source("s1", "Bus page")],
  ),
  activities: result(
    {
      activities: [
        {
          name: "Lake A",
          location: { address: "Lake A, Đà Lạt", source: source("map-1", "OSM Lake A") },
          opening_hours: null,
          hours_source_id: null,
          fee_low: null,
          fee_high: null,
          fee_source_id: null,
          source_ids: ["s1"],
          flags: [],
        },
      ],
      unlocated: [],
    },
    // The same id as the bus page: each result keeps its own list.
    [source("s1", "Lake guide"), source("map-1", "OSM Lake A", "javascript:alert(1)")],
  ),
  itinerary: result({
    days: [
      {
        date: "2027-01-15",
        items: [
          {
            kind: "activity",
            name: "Lake A",
            start: "13:00:00",
            end: "14:30:00",
            place: null,
            opens: null,
            closes: null,
            travel_minutes: null,
            notes: [],
          },
        ],
      },
    ],
    unscheduled: [],
    violations: [],
    assumptions: [],
  }),
  budget: {
    currency: "VND",
    lines: [
      {
        item: {
          category: "transport",
          label: "Bus A, both ways",
          basis: "person",
          amount: vnd("300000"),
          status: "estimated",
          source_ids: ["s1"],
        },
        group_total: "3000000",
      },
    ],
    known_total: "3000000",
    known_per_person: "600000",
    missing: ["food"],
    has_estimates: true,
    verdict: "unknown",
    over_by_per_person: null,
    warnings: [],
  },
  warnings: ["no transport price was found: it is not verified"],
  failed_agents: [],
};

const planOf = (status: string, plan: unknown = null, error: string | null = null) => ({
  run_id: "abc",
  status,
  error,
  cost_usd: null,
  plan,
});

/** Answers each request by method and path; the last reply for a route is repeated. */
function serve(routes: Record<string, [number, unknown][]>) {
  const fetch = vi.fn(async (url: string, options?: RequestInit) => {
    const replies = routes[`${options?.method ?? "GET"} ${url.replace("/api/v1/plans", "")}`];
    const [status, body] = replies!.length > 1 ? replies!.shift()! : replies![0]!;
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const sent = (fetch: ReturnType<typeof serve>, path: string) => {
  const call = fetch.mock.calls.find(([url, options]) => options?.method === "POST" && url === path);
  return JSON.parse(String(call![1]!.body));
};

const type = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

beforeEach(() => {
  FakeStream.all = [];
  vi.stubGlobal("EventSource", FakeStream);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

test("asks the follow-up question, shows progress, then the plan with its sources", async () => {
  const fetch = serve({
    "POST ": [[202, planOf("queued")]],
    "GET /abc": [
      [200, planOf("queued")],
      [200, planOf("waiting_answer", { question: "Có bao nhiêu người đi?" })],
      [200, planOf("running")],
      [200, planOf("waiting_approval", snapshot)],
    ],
    "POST /abc/answer": [[202, planOf("queued")]],
    "GET /abc/versions": [[200, [{ version: 1, status: "draft", change: null }]]],
  });
  render(<App />);

  type("Mô tả chuyến đi của bạn", "Đi Đà Lạt");
  press("Lập kế hoạch");
  await screen.findByText("Đang chờ đến lượt");
  expect(window.location.hash).toBe("#plan=abc");
  expect(stream().url).toBe("/api/v1/plans/abc/events");

  stream().emit("step", { step: "extract", status: "finished" });
  stream().emit("status", { status: "waiting_answer" });
  await screen.findByText("Có bao nhiêu người đi?");
  expect(stream().closed).toBe(true);

  type("Câu trả lời của bạn", "5 người");
  press("Gửi");
  await vi.waitFor(() => expect(FakeStream.all).toHaveLength(2));
  await screen.findByText("Đang lập kế hoạch");
  stream().emit("status", { status: "waiting_approval" });
  await screen.findByText("TP.HCM → Đà Lạt");
  expect(sent(fetch, "/api/v1/plans/abc/answer")).toEqual({ answer: "5 người" });

  const itinerary = screen.getByRole("heading", { name: "Lịch trình" }).closest("section")!;
  expect(within(itinerary).getByText("13:00 – 14:30")).toBeTruthy();
  // Unknown hours and fee are marked missing, never shown as zero.
  expect(within(itinerary).getAllByText("thiếu")).toHaveLength(2);
  const lake = within(itinerary).getAllByRole("link", { name: "Lake guide" })[0]!;
  expect(lake.getAttribute("rel")).toContain("noopener");
  expect(within(itinerary).queryByRole("link", { name: "OSM Lake A" })).toBeNull();

  const budget = screen.getByRole("heading", { name: "Ngân sách" }).closest("section")!;
  expect(within(budget).getByText("Chưa thể kết luận vì còn thiếu giá")).toBeTruthy();
  expect(within(budget).getByRole("link", { name: "Bus page" })).toBeTruthy();
  expect(within(budget).getByText("ít nhất 600.000 VND")).toBeTruthy();
  expect(screen.getByText("Phiên bản 1: bản nháp")).toBeTruthy();
  // What the server wrote is shown in the language of the page.
  expect(screen.getByText("không tìm được giá phương tiện")).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: "English" })[0]!);
  expect(screen.getByText("no transport price was found: it is not verified")).toBeTruthy();
});

test("sends a change, and rejects only after a second press", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const fetch = serve({
    "GET /abc": [[200, planOf("waiting_approval", snapshot)]],
    "GET /abc/versions": [[200, []]],
    "POST /abc/decision": [[409, { detail: "the plan is no longer waiting_approval" }]],
  });
  render(<App />);

  fireEvent.click(await screen.findByRole("checkbox", { name: "Lake A" }));
  press("Yêu cầu thay đổi");
  expect((await screen.findByRole("alert")).textContent).toContain("đã chuyển sang trạng thái khác");
  expect(sent(fetch, "/api/v1/plans/abc/decision")).toEqual({
    action: "change",
    remove: ["Lake A"],
  });

  const decisions = () => fetch.mock.calls.filter(([url]) => url.endsWith("/decision")).length;
  press("Bỏ kế hoạch");
  expect(decisions()).toBe(1);
  press("Bấm lần nữa để bỏ");
  await vi.waitFor(() => expect(decisions()).toBe(2));
});

test("checks the form before sending structured requirements", async () => {
  const fetch = serve({ "POST ": [[429, { detail: "at most 3 plans" }]] });
  render(<App />);
  press("Điền biểu mẫu");

  press("Lập kế hoạch");
  expect(screen.getAllByText("Vui lòng điền mục này")).toHaveLength(5);
  expect(fetch).not.toHaveBeenCalled();

  type("Nơi đi", "TP.HCM");
  type("Nơi đến", "Đà Lạt");
  type("Ngày khởi hành", "2027-01-15");
  type("Số ngày", "31");
  type("Số người", "5");
  press("Lập kế hoạch");
  expect(screen.getByText("Giá trị nằm ngoài giới hạn")).toBeTruthy();

  type("Số ngày", "4");
  type(/Ngân sách tối đa/, "3500000");
  press("Lập kế hoạch");
  expect((await screen.findByRole("alert")).textContent).toContain("at most 3 plans");
  expect(sent(fetch, "/api/v1/plans")).toEqual({
    language: "vi",
    requirements: {
      origin: "TP.HCM",
      destination: "Đà Lạt",
      start_date: "2027-01-15",
      duration_days: 4,
      guest_count: 5,
      budget_per_person: { maximum: "3500000", currency: "VND" },
      accommodation: null,
      transport_preference: null,
    },
  });
});

test("offers a retry when a plan failed", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const fetch = serve({
    "GET /abc": [[200, planOf("failed", null, "it kept stopping before finishing")]],
    "POST /abc/retry": [[202, planOf("queued")]],
  });
  render(<App />);

  await screen.findByText("tiến trình liên tục dừng trước khi xong");
  press("Thử lại");

  await vi.waitFor(() =>
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/retry"))).toBe(true),
  );
});

test("picking a destination fills in the search box and sends nothing", () => {
  const fetch = serve({});
  render(<App />);

  fireEvent.click(screen.getByRole("button", { name: /Hội An/ }));

  const box = screen.getByLabelText("Mô tả chuyến đi của bạn");
  expect((box as HTMLInputElement).value).toBe("Tôi muốn đi Hội An, ");
  expect(document.activeElement).toBe(box);
  expect(fetch).not.toHaveBeenCalled();
});

test("switches the interface to English", () => {
  render(<App />);

  fireEvent.click(screen.getAllByRole("button", { name: "English" })[0]!);

  expect(screen.getByText("Describe your trip")).toBeTruthy();
  expect(document.documentElement.lang).toBe("en");
});
