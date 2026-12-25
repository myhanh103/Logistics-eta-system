import { useState } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import LocationField from "../LocationField";
import { suggestPlaces } from "../placesApi";

vi.mock("../placesApi", () => ({ suggestPlaces: vi.fn(), describePoint: vi.fn() }));
vi.mock("@/shared/map/OpenGisMap", () => ({ default: () => null }));

const LE_LOI = { name: "Lê Lợi", detail: "Phường Sài Gòn", lat: 10.7745, lng: 106.7015, exact: true };
let current;

function Host() {
  const [value, setValue] = useState(null);
  current = value;
  return <LocationField id="place" label="Nơi giao" value={value} onChange={setValue} />;
}

describe("LocationField", () => {
  beforeEach(() => {
    suggestPlaces.mockReset();
    render(<Host />);
  });

  it("gõ thì có gợi ý, chỉ hỏi máy chủ một lần sau khi ngừng gõ", async () => {
    suggestPlaces.mockResolvedValue({ results: [LE_LOI], online: true });
    await userEvent.type(screen.getByLabelText("Nơi giao"), "lê lợi");
    await userEvent.click(await screen.findByRole("option", { name: /Lê Lợi/ }));
    expect(suggestPlaces).toHaveBeenCalledTimes(1);
    expect(current).toEqual(LE_LOI);
    expect(screen.getByLabelText("Nơi giao")).toHaveValue("Lê Lợi");
  });

  it("chọn được bằng bàn phím", async () => {
    suggestPlaces.mockResolvedValue({ results: [{ ...LE_LOI, name: "Lê Lai" }, LE_LOI], online: true });
    await userEvent.type(screen.getByLabelText("Nơi giao"), "lê l");
    await screen.findAllByRole("option");
    await userEvent.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(current).toEqual(LE_LOI);
  });

  it("sửa chữ sau khi chọn thì bỏ vị trí cũ", async () => {
    suggestPlaces.mockResolvedValue({ results: [LE_LOI], online: true });
    const input = screen.getByLabelText("Nơi giao");
    await userEvent.type(input, "lê lợi");
    await userEvent.click(await screen.findByRole("option"));
    await userEvent.type(input, "x");
    expect(current).toBeNull();
  });

  it("nói rõ khi chỉ có gợi ý phường và khi gọi lỗi", async () => {
    suggestPlaces.mockResolvedValueOnce({ results: [], online: false }).mockRejectedValueOnce(new Error("Mất kết nối"));
    await userEvent.type(screen.getByLabelText("Nơi giao"), "ab");
    expect(await screen.findByText(/chỉ gợi ý phường/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Nơi giao"), "c");
    await waitFor(() => expect(screen.getByText("Mất kết nối")).toBeInTheDocument());
  });
});
