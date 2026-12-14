// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FilterMultiSelect } from "./filter-bar";

const OPTIONS = [
  { value: "a", label: "Alpha" },
  { value: "b", label: "Beta" },
  { value: "c", label: "Charlie" },
];

describe("FilterMultiSelect", () => {
  let container: HTMLDivElement;
  let root: Root | null = null;

  afterEach(() => {
    act(() => {
      root?.unmount();
    });
    root = null;
    container.remove();
  });

  async function render(props: {
    values?: string[];
    onChange?: (values: string[]) => void;
  }) {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    const onChange = props.onChange ?? vi.fn();
    await act(async () => {
      root!.render(
        <FilterMultiSelect
          label="Department"
          values={props.values ?? []}
          options={OPTIONS}
          onChange={onChange}
          emptyLabel="All departments"
        />,
      );
    });
    return onChange;
  }

  const trigger = () =>
    container.querySelector<HTMLButtonElement>('button[aria-haspopup="listbox"]')!;

  it("shows empty summary when closed and opens a compact checkbox panel", async () => {
    await render({});
    expect(trigger().textContent).toContain("All departments");
    expect(trigger().getAttribute("aria-expanded")).toBe("false");
    expect(container.querySelector('[role="listbox"]')).toBeNull();
    expect(container.querySelector("select[multiple]")).toBeNull();

    await act(async () => {
      trigger().click();
    });
    expect(trigger().getAttribute("aria-expanded")).toBe("true");
    const panel = container.querySelector('[role="listbox"]')!;
    expect(panel.className).toContain("sm:absolute");
    expect(panel.querySelectorAll('input[type="checkbox"]')).toHaveLength(3);
  });

  it("supports single and multiple checkbox selections", async () => {
    const onChange = await render({});
    await act(async () => {
      trigger().click();
    });
    let boxes = [...container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')];
    expect(boxes).toHaveLength(3);
    await act(async () => {
      boxes[0].click();
    });
    expect(onChange).toHaveBeenLastCalledWith(["a"]);

    await act(async () => {
      root!.render(
        <FilterMultiSelect
          label="Department"
          values={["a"]}
          options={OPTIONS}
          onChange={onChange}
          emptyLabel="All departments"
        />,
      );
    });
    expect(trigger().textContent).toContain("Alpha");
    if (!container.querySelector('[role="listbox"]')) {
      await act(async () => {
        trigger().click();
      });
    }
    boxes = [...container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')];
    expect(boxes).toHaveLength(3);
    expect(boxes[0].checked).toBe(true);
    await act(async () => {
      boxes[1].click();
    });
    expect(onChange).toHaveBeenLastCalledWith(["a", "b"]);
  });

  it("shows a selected-count summary for multiple values", async () => {
    await render({ values: ["a", "c"] });
    expect(trigger().textContent).toContain("2 selected");
  });

  it("selects all and clears from the panel actions", async () => {
    const onChange = await render({ values: ["a"] });
    await act(async () => {
      trigger().click();
    });
    const panel = container.querySelector('[role="listbox"]')!;
    const buttons = [...panel.querySelectorAll("button")];
    const selectAll = buttons.find((button) => button.textContent === "Select all")!;
    const clear = buttons.find((button) => button.textContent === "Clear")!;
    await act(async () => {
      selectAll.click();
    });
    expect(onChange).toHaveBeenLastCalledWith(["a", "b", "c"]);
    await act(async () => {
      clear.click();
    });
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  it("closes on Escape and returns focus to the trigger", async () => {
    await render({});
    await act(async () => {
      trigger().click();
    });
    const panel = container.querySelector('[role="listbox"]')!;
    await act(async () => {
      panel.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(container.querySelector('[role="listbox"]')).toBeNull();
    expect(document.activeElement).toBe(trigger());
  });
});
