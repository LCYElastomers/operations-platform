// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  EMPTY_REVIEWER_SELECTION,
  ReviewerAssignmentPicker,
  SHIFT_FUNCTION_PAIR_OPTIONS,
} from "./reviewer-assignment-picker";
import type { ReviewEmployee, ReviewGroup } from "./api";

const groups: ReviewGroup[] = [];

const employees: ReviewEmployee[] = [
  {
    id: 1,
    employeeId: "11111111-1111-1111-1111-111111111111",
    employeeNumber: "1001",
    fullName: "Ada FinishingA",
    firstName: "Ada",
    lastName: "FinishingA",
    shift: "A",
    functionalArea: "FINISHING",
    email: "ada@example.test",
    emailAvailable: true,
    emailOrigin: "manual",
    emailVerified: true,
    notificationEligible: true,
    active: true,
    sourceSystem: "MANUAL",
    sourceSystemLabel: "Manual",
    employmentOrganization: null,
  },
  {
    id: 2,
    employeeId: "22222222-2222-2222-2222-222222222222",
    employeeNumber: "1002",
    fullName: "Bea ReactionA",
    firstName: "Bea",
    lastName: "ReactionA",
    shift: "A",
    functionalArea: "REACTION",
    email: null,
    emailAvailable: false,
    emailOrigin: null,
    emailVerified: false,
    notificationEligible: false,
    active: true,
    sourceSystem: "MANUAL",
    sourceSystemLabel: "Manual",
    employmentOrganization: null,
  },
];

describe("ReviewerAssignmentPicker", () => {
  let container: HTMLDivElement;
  let root: Root | null = null;

  afterEach(() => {
    act(() => {
      root?.unmount();
    });
    root = null;
    container.remove();
  });

  it("renders three compact multiselects and no permanent checkbox panels", async () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    const onChange = vi.fn();
    await act(async () => {
      root!.render(
        <ReviewerAssignmentPicker
          groups={groups}
          employees={employees}
          value={EMPTY_REVIEWER_SELECTION}
          onChange={onChange}
        />,
      );
    });

    expect(container.textContent).toContain("Shifts");
    expect(container.textContent).toContain("Functions");
    expect(container.textContent).toContain("Shift + Function");
    expect(container.textContent).toContain("Additional Employees");
    expect(container.querySelectorAll('input[type="checkbox"]').length).toBe(0);
    expect(SHIFT_FUNCTION_PAIR_OPTIONS).toHaveLength(12);
  });

  it("toggles a single shift without selecting all", async () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    let latest = EMPTY_REVIEWER_SELECTION;
    await act(async () => {
      root!.render(
        <ReviewerAssignmentPicker
          groups={groups}
          employees={employees}
          value={latest}
          onChange={(next) => {
            latest = next;
          }}
        />,
      );
    });

    const shiftTrigger = Array.from(container.querySelectorAll("button")).find((button) =>
      button.textContent?.includes("Select shifts"),
    );
    expect(shiftTrigger).toBeTruthy();
    await act(async () => {
      shiftTrigger!.click();
    });
    const option = Array.from(document.querySelectorAll('[role="option"]')).find((row) =>
      row.textContent?.includes("All A Shift"),
    );
    expect(option).toBeTruthy();
    await act(async () => {
      (option as HTMLButtonElement).click();
    });
    expect(latest.shifts).toEqual(["A"]);
    expect(latest.functions).toEqual([]);
    expect(latest.shiftFunctionPairs ?? []).toEqual([]);
  });
});
