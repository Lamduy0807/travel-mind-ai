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
function serve(given: Record<string, [number, unknown][]>) {
  const routes = { "GET /api/v1/auth/me": [[200, { email: "an@example.com" }]], ...given } as Record<
    string,
    [number, unknown][]
  >;
  const fetch = vi.fn(async (url: string, options?: RequestInit) => {
    const replies = routes[`${options?.method ?? "GET"} ${url.replace("/api/v1/plans", "")}`];
    const [status, body] = replies!.length > 1 ? replies!.shift()! : replies![0]!;
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const sent = (fetch: ReturnType<typeof serve>, path: string) => {
  const call = fetch.mock.calls.find(([url, options]) => options?.method === "POST" && url === path);
  return JSON.parse(String(call![1]!.body));
};

/** Opens the page and waits until it knows who is signed in. */
async function open() {
  render(<App />);
  await screen.findByRole("button", { name: "Đăng xuất" });
}

/** The requests other than the one that asks who is signed in. */
const asked = (fetch: ReturnType<typeof serve>) =>
  fetch.mock.calls.filter(([url]) => !url.startsWith("/api/v1/auth/"));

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
  await open();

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
  await open();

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
  await open();
  press("Điền biểu mẫu");

  press("Lập kế hoạch");
  expect(screen.getAllByText("Vui lòng điền mục này")).toHaveLength(5);
  expect(asked(fetch)).toHaveLength(0);

  type("Nơi đi", "TP.HCM");
  type("Nơi đến", "Đà Lạt");
  type("Ngày khởi hành", "15/01/2027");
  type("Số ngày", "31");
  type("Số người", "5");
  press("Lập kế hoạch");
  expect(screen.getByText("Giá trị nằm ngoài giới hạn")).toBeTruthy();

  type("Số ngày", "4");
  type(/Ngân sách tối đa/, "3500000");
  type("Giờ xuất phát", "7:30");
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
      departure_time: "07:30",
    },
  });
});

test("offers a retry when a plan failed", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const fetch = serve({
    "GET /abc": [[200, planOf("failed", null, "it kept stopping before finishing")]],
    "POST /abc/retry": [[202, planOf("queued")]],
  });
  await open();

  await screen.findByText("tiến trình liên tục dừng trước khi xong");
  press("Thử lại");

  await vi.waitFor(() =>
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/retry"))).toBe(true),
  );
});

test("picking a destination fills in the search box and sends nothing", async () => {
  const fetch = serve({});
  await open();

  fireEvent.click(screen.getByRole("button", { name: /Hội An/ }));

  const box = screen.getByLabelText("Mô tả chuyến đi của bạn");
  expect((box as HTMLInputElement).value).toBe("Tôi muốn đi Hội An, ");
  expect(document.activeElement).toBe(box);
  expect(asked(fetch)).toHaveLength(0);
});

test("switches the interface to English", async () => {
  serve({});
  await open();

  fireEvent.click(screen.getAllByRole("button", { name: "English" })[0]!);

  expect(screen.getByText("Describe your trip")).toBeTruthy();
  expect(document.documentElement.lang).toBe("en");
});

test("asks to sign in first, then opens the plan in the address", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const fetch = serve({
    "GET /api/v1/auth/me": [[401, { detail: "sign in first" }]],
    "POST /api/v1/auth/login": [
      [401, { detail: "wrong email or password" }],
      [200, { email: "an@example.com" }],
    ],
    "GET /abc": [[200, planOf("failed", null, "it kept stopping before finishing")]],
  });
  render(<App />);

  await screen.findByRole("heading", { name: "Đăng nhập" });
  expect(asked(fetch)).toHaveLength(0);

  type("Email", "an@example.com");
  type("Mật khẩu", "wrong");
  press("Đăng nhập");
  expect((await screen.findByRole("alert")).textContent).toContain("sai email hoặc mật khẩu");

  type("Mật khẩu", "a long made-up password");
  press("Đăng nhập");
  await screen.findByText("tiến trình liên tục dừng trước khi xong");
});

test("signs out to the sign-in page and forgets the plan", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  serve({
    "GET /abc": [[200, planOf("failed", null, "it kept stopping before finishing")]],
    "POST /api/v1/auth/logout": [[204, null]],
  });
  await open();

  press("Đăng xuất");

  await screen.findByRole("heading", { name: "Đăng nhập" });
  expect(window.location.hash).toBe("");
  expect(screen.queryByText("tiến trình liên tục dừng trước khi xong")).toBeNull();
});

test("goes back to signing in when the session has ended", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  serve({ "GET /abc": [[401, { detail: "sign in first" }]] });
  render(<App />);

  await screen.findByRole("heading", { name: "Đăng nhập" });
  expect(window.location.hash).toBe("#plan=abc"); // signing in again brings the plan back
});

test("deletes a plan only after a second press", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const fetch = serve({
    "GET /abc": [[200, planOf("failed", null, "it kept stopping before finishing")]],
    "DELETE /abc": [[204, null]],
  });
  const deletions = () => fetch.mock.calls.filter(([, options]) => options?.method === "DELETE");
  await open();

  fireEvent.click(await screen.findByRole("button", { name: "Xoá kế hoạch này" }));
  expect(deletions()).toHaveLength(0);
  press("Bấm lần nữa để xoá hẳn");

  await vi.waitFor(() => expect(window.location.hash).toBe(""));
  expect(deletions()).toHaveLength(1);
  expect(screen.queryByText("tiến trình liên tục dừng trước khi xong")).toBeNull();
});

test("lists your plans and opens one", async () => {
  window.history.replaceState(null, "", "#plans");
  const listed = {
    run_id: "abc",
    status: "done",
    created_at: "2026-12-01T00:00:00Z",
    origin: "TP.HCM",
    destination: "Đà Lạt",
    start_date: "2027-01-15",
    duration_days: 2,
    version: 1,
    version_status: "approved",
  };
  serve({
    "GET ": [[200, [listed]]],
    "GET /abc": [[200, planOf("done", snapshot)]],
    "GET /abc/versions": [[200, []]],
  });
  await open();

  fireEvent.click(await screen.findByRole("button", { name: "TP.HCM → Đà Lạt" }));

  expect(window.location.hash).toBe("#plan=abc");
  expect(await screen.findByRole("heading", { name: "Lịch trình" })).toBeTruthy();
});

test("shows an older version without offering a decision on it", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const earlier = { ...snapshot, warnings: ["an earlier warning"] };
  serve({
    "GET /abc": [[200, planOf("waiting_approval", { ...snapshot, version: 2 })]],
    "GET /abc/versions": [
      [
        200,
        [
          { version: 1, status: "draft", change: null, content: earlier },
          { version: 2, status: "draft", change: null, content: snapshot },
        ],
      ],
    ],
  });
  await open();

  fireEvent.click(await screen.findByRole("button", { name: "Xem" }));

  expect(screen.getByText("an earlier warning")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Yêu cầu thay đổi" })).toBeNull();
  press("Về bản mới nhất");
  expect(screen.queryByText("an earlier warning")).toBeNull();
});

test("does not keep loading when the list cannot be read", async () => {
  window.history.replaceState(null, "", "#plans");
  serve({ "GET ": [[405, { detail: "Method Not Allowed" }], [200, []]] });
  await open();

  expect((await screen.findByRole("alert")).textContent).toContain("Method Not Allowed");
  expect(screen.queryByText("Đang tải…")).toBeNull();
  press("Thử lại");
  expect(await screen.findByText("Bạn chưa có kế hoạch nào.")).toBeTruthy();
});

test("arranges the schedule by hand and saves it as one edit", async () => {
  window.history.replaceState(null, "", "#plan=abc");
  const fetch = serve({
    "GET /abc": [[200, planOf("waiting_approval", snapshot)]],
    "GET /abc/versions": [[200, []]],
    "POST /abc/decision": [[409, { detail: "at most 30 edits; approve or reject the plan" }]],
  });
  await open();

  fireEvent.click(await screen.findByRole("button", { name: "Sửa lịch" }));
  const save = () => screen.getByRole("button", { name: "Lưu lịch" }) as HTMLButtonElement;
  expect(save().disabled).toBe(true); // nothing has changed yet
  type("Số phút: Lake A", "45");
  type("Hoặc gõ tên nơi khác, ngày 1", "Quán B");
  fireEvent.click(screen.getAllByRole("button", { name: "Thêm" })[0]!);
  press("Chuyển lên: Quán B");
  press("Lưu lịch");

  await screen.findByRole("alert");
  expect(sent(fetch, "/api/v1/plans/abc/decision")).toEqual({
    action: "edit",
    remove: [],
    days: [
      [
        { name: "Quán B", minutes: 60 },
        { name: "Lake A", minutes: 45 },
      ],
    ],
  });
});

test("credits a place's photo, and labels the drawing shown without one", async () => {
  const photo = {
    name: "Lake A",
    url: "https://upload.wikimedia.org/a.jpg",
    page_url: "https://commons.wikimedia.org/wiki/File:a.jpg",
    author: "Someone",
    license: "CC BY 4.0",
    retrieved_at: "2026-12-01T00:00:00Z",
  };
  window.history.replaceState(null, "", "#plan=abc");
  serve({
    "GET /abc": [[200, planOf("waiting_approval", snapshot)]],
    "GET /abc/versions": [[200, []]],
    "GET /abc/photos": [[200, [photo]]],
  });
  await open();

  const credit = await screen.findByRole("link", { name: "Ảnh: Someone · CC BY 4.0" });
  expect(credit.getAttribute("href")).toBe(photo.page_url);
  expect(screen.getByRole("img", { name: "Lake A" }).getAttribute("src")).toBe(photo.url);

  // A picture that does not load gives way to the drawing.
  fireEvent.error(screen.getByRole("img", { name: "Lake A" }));
  expect(screen.getByText("Hình minh hoạ")).toBeTruthy();
});
