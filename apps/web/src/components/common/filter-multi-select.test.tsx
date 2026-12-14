// @vitest-environment jsdom
import { useState } from "react";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FilterMultiSelect } from "./filter-bar";

const OPTIONS = [
  { value: "a", label: "Alpha" },
  { value: "b", label: "Beta" },
  { value: "c", label: "Charlie" },
];

function StatefulHarness({
  onValues,
}: {
  onValues?: (values: string[]) => void;
}) {
  const [values, setValues] = useState<string[]>([]);
  return (
    <div>
      <p data-testid="values">{values.join(",")}</p>
      <FilterMultiSelect
        label="Department"
        values={values}
        options={OPTIONS}
        emptyLabel="All departments"
        onChange={(next) => {
          setValues(next);
          onValues?.(next);
        }}
      />
    </div>
  );
}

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

  async function render(
    props: {
      values?: string[];
      onChange?: (values: string[]) => void;
    } = {},
  ) {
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

  async function renderStateful(onValues?: (values: string[]) => void) {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => {
      root!.render(<StatefulHarness onValues={onValues} />);
    });
  }

  const trigger = () =>
    container.querySelector<HTMLButtonElement>('button[aria-haspopup="listbox"]')!;
  const options = () =>
    [...container.querySelectorAll<HTMLButtonElement>('[role="option"]')];
  const selectedOptions = () => options().filter((option) => option.getAttribute("aria-selected") === "true");

  it("shows empty summary when closed and opens a compact option panel", async () => {
    await render({});
    expect(trigger().textContent).toContain("All departments");
    expect(trigger().getAttribute("aria-expanded")).toBe("false");
    expect(container.querySelector('[role="listbox"]')).toBeNull();
    expect(container.querySelector("select[multiple]")).toBeNull();
    expect(container.querySelector('input[type="checkbox"]')).toBeNull();

    await act(async () => {
      trigger().click();
    });
    expect(trigger().getAttribute("aria-expanded")).toBe("true");
    const panel = container.querySelector('[role="listbox"]')!;
    expect(panel.className).toContain("sm:absolute");
    expect(options()).toHaveLength(3);
    // Select all must not be autofocused.
    expect(document.activeElement?.textContent).not.toBe("Select all");
  });

  it("selects one, then two, then three options without selecting the rest", async () => {
    const history: string[][] = [];
    await renderStateful((values) => history.push([...values]));
    await act(async () => {
      trigger().click();
    });

    await act(async () => {
      options()[0].click();
    });
    expect(history.at(-1)).toEqual(["a"]);
    expect(selectedOptions()).toHaveLength(1);
    expect(trigger().textContent).toContain("Alpha");

    await act(async () => {
      options()[1].click();
    });
    expect(history.at(-1)).toEqual(["a", "b"]);
    expect(selectedOptions()).toHaveLength(2);
    expect(trigger().textContent).toContain("2 selected");

    await act(async () => {
      options()[2].click();
    });
    expect(history.at(-1)).toEqual(["a", "b", "c"]);
    expect(selectedOptions()).toHaveLength(3);
  });

  it("deselects only the clicked option", async () => {
    const history: string[][] = [];
    await renderStateful((values) => history.push([...values]));
    await act(async () => {
      trigger().click();
    });
    await act(async () => {
      options()[0].click();
    });
    await act(async () => {
      options()[1].click();
    });
    await act(async () => {
      options()[2].click();
    });
    await act(async () => {
      options()[1].click();
    });
    expect(history.at(-1)).toEqual(["a", "c"]);
    expect(selectedOptions().map((option) => option.textContent)).toEqual([
      expect.stringContaining("Alpha"),
      expect.stringContaining("Charlie"),
    ]);
  });

  it("Select all and Clear only run from explicit actions", async () => {
    const history: string[][] = [];
    await renderStateful((values) => history.push([...values]));
    await act(async () => {
      trigger().click();
    });
    await act(async () => {
      options()[0].click();
    });
    expect(history.at(-1)).toEqual(["a"]);

    const selectAll = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Select all",
    )!;
    const clear = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Clear",
    )!;

    await act(async () => {
      selectAll.click();
    });
    expect(history.at(-1)).toEqual(["a", "b", "c"]);
    expect(selectedOptions()).toHaveLength(3);

    await act(async () => {
      clear.click();
    });
    expect(history.at(-1)).toEqual([]);
    expect(selectedOptions()).toHaveLength(0);
    expect(trigger().textContent).toContain("All departments");
  });

  it("keeps selection after rerender while open", async () => {
    const onChange = vi.fn();
    await render({ values: ["a"], onChange });
    await act(async () => {
      trigger().click();
    });
    expect(selectedOptions()).toHaveLength(1);

    await act(async () => {
      root!.render(
        <FilterMultiSelect
          label="Department"
          values={["a", "b"]}
          options={OPTIONS}
          onChange={onChange}
          emptyLabel="All departments"
        />,
      );
    });
    expect(trigger().textContent).toContain("2 selected");
    expect(container.querySelector('[role="listbox"]')).not.toBeNull();
    expect(selectedOptions()).toHaveLength(2);

    await act(async () => {
      options()[2].click();
    });
    expect(onChange).toHaveBeenLastCalledWith(["a", "b", "c"]);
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

  it("runs independent filters without shared selection state", async () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    function Dual() {
      const [departments, setDepartments] = useState<string[]>([]);
      const [types, setTypes] = useState<string[]>([]);
      return (
        <div>
          <p data-testid="dept">{departments.join(",")}</p>
          <p data-testid="types">{types.join(",")}</p>
          <FilterMultiSelect
            label="Department"
            values={departments}
            options={OPTIONS}
            onChange={setDepartments}
          />
          <FilterMultiSelect
            label="Document type"
            values={types}
            options={[
              { value: "sop", label: "SOP" },
              { value: "procedure", label: "Procedure" },
            ]}
            onChange={setTypes}
          />
        </div>
      );
    }

    await act(async () => {
      root!.render(<Dual />);
    });

    const triggers = [
      ...container.querySelectorAll<HTMLButtonElement>('button[aria-haspopup="listbox"]'),
    ];
    await act(async () => {
      triggers[0].click();
    });
    await act(async () => {
      options()[0].click();
    });
    expect(container.querySelector('[data-testid="dept"]')!.textContent).toBe("a");
    expect(container.querySelector('[data-testid="types"]')!.textContent).toBe("");

    await act(async () => {
      triggers[1].click();
    });
    const typeOptions = [
      ...container.querySelectorAll<HTMLButtonElement>('[role="option"]'),
    ].filter((option) => option.textContent?.includes("SOP") || option.textContent?.includes("Procedure"));
    await act(async () => {
      typeOptions[0].click();
    });
    expect(container.querySelector('[data-testid="dept"]')!.textContent).toBe("a");
    expect(container.querySelector('[data-testid="types"]')!.textContent).toBe("sop");
  });
});
