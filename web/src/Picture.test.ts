import { expect, test } from "vitest";
import { kindOf } from "./Picture";

test("picks a drawing from the words in a place's name", () => {
  expect(kindOf("Hải đăng núi Nhỏ")).toBe("lighthouse");
  expect(kindOf("Bảo tàng Bà Rịa - Vũng Tàu")).toBe("museum");
  expect(kindOf("Hồ Cốc")).toBe("water");
  expect(kindOf("Đỉnh Langbiang")).toBe("mountain");
  expect(kindOf("Chợ đêm")).toBe("place");
});
