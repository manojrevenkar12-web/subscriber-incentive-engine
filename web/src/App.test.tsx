import { fireEvent, render, screen } from "@testing-library/react";
import App from "./App";
import report from "../public/data/report.json";
import decisions from "../public/data/decisions.json";

afterEach(() => vi.restoreAllMocks());

function serve(rep: unknown = report, dec: unknown = decisions) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((url) =>
    Promise.resolve(new Response(JSON.stringify(String(url).includes("decisions") ? dec : rep))),
  );
}

describe("console", () => {
  it("shows a loading state, then every section", async () => {
    serve();
    render(<App />);
    expect(screen.getByRole("status")).toBeTruthy();
    expect(await screen.findByRole("group", { name: "Quarter" })).toBeTruthy();
    for (const t of ["Every design on the same customers", "What each design offers", "Would the release gate ship it?"]) {
      expect(screen.getByText(t)).toBeTruthy();
    }
  });

  it("switches quarter and customer", async () => {
    serve();
    render(<App />);
    const group = await screen.findByRole("group", { name: "Quarter" });
    const second = group.querySelectorAll("button")[1] as HTMLButtonElement;
    fireEvent.click(second);
    expect(second.getAttribute("aria-pressed")).toBe("true");
    const customers = await screen.findByRole("group", { name: "Customer" });
    const other = customers.querySelectorAll("button")[2] as HTMLButtonElement;
    fireEvent.click(other);
    expect(other.getAttribute("aria-pressed")).toBe("true");
  });

  it("says what to do when results are missing, and retries", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("x", { status: 404 }));
    render(<App />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/returned 404/);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(f.mock.calls.length).toBeGreaterThan(2);
  });

  it("shows an empty state when no quarter has run", async () => {
    serve({ ...report, worlds: [] });
    render(<App />);
    expect(await screen.findByText("No quarters have run yet")).toBeTruthy();
  });
});
