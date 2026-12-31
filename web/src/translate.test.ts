import { expect, test } from "vitest";
import { translate } from "./translate";

test("translates the parts of a message, and leaves names alone", () => {
  expect(translate("accommodation: availability and prices for your dates are not checked", "vi")).toBe(
    "chỗ ở: chưa kiểm tra còn phòng và giá cho ngày bạn đi",
  );
  expect(translate("budget: the budget cannot be confirmed, not verified: Lake A, food", "vi")).toBe(
    "ngân sách: chưa thể xác nhận ngân sách, còn thiếu giá: Lake A, ăn uống",
  );
  expect(translate("removed Lake A; removed Park B", "vi")).toBe("đã bỏ Lake A; đã bỏ Park B");
  expect(translate("bus, both ways (same price back assumed)", "vi")).toBe(
    "xe khách, khứ hồi (giả định giá về bằng giá đi)",
  );
});

test("writes amounts the Vietnamese way", () => {
  const text = "budget: over budget by at least 1,600,000 VND per person; the largest known cost is food";

  expect(translate(text, "vi")).toContain("ít nhất 1.600.000 VND mỗi người");
  expect(translate(text, "en")).toBe(text);
});

test("leaves English, and messages it does not know, as they are", () => {
  expect(translate("lunch", "en")).toBe("lunch");
  expect(translate("something new", "vi")).toBe("something new");
});
