import { describe, expect, it } from "vitest";

import { simplifyLine } from "../simplifyLine";

describe("simplifyLine", () => {
  it("bỏ các đỉnh nằm gần như thẳng hàng, giữ góc rẽ và hai đầu", () => {
    const straight = Array.from({ length: 101 }, (_, i) => [106.7 + i * 1e-4, 10.77]);
    const withTurn = [...straight, [106.71, 10.78]];
    expect(simplifyLine(straight)).toEqual([straight[0], straight[100]]);
    expect(simplifyLine(withTurn)).toEqual([straight[0], straight[100], [106.71, 10.78]]);
  });
});
