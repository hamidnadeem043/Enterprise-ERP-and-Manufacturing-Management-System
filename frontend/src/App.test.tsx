import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App shell", () => {
  it("renders the application heading", () => {
    const { getByRole } = render(<App />);
    expect(getByRole("heading", { level: 1 })).toBeInTheDocument();
  });
});
