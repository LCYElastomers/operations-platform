// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import {
  DOCUMENT_LIST_GRID,
  DocumentComplianceBadge,
  DocumentListRow,
  DocumentListShell,
  DocumentRowActions,
  DocumentWorkflowBadge,
} from "./document-list-shared";

describe("document-list-shared", () => {
  let container: HTMLDivElement;
  let root: Root;

  afterEach(() => {
    act(() => {
      root.unmount();
    });
    container.remove();
  });

  function mount(node: React.ReactNode) {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    act(() => {
      root.render(node);
    });
  }

  it("renders primary fields and truncates long titles without a table", () => {
    const longTitle =
      "Calibration and verification procedure for laboratory analytical balances including quarterly cross-checks and extended plant-area instructions";
    mount(
      <DocumentListShell countLabel="1 document">
        <DocumentListRow
          documentNumber="QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG"
          title={longTitle}
          departmentName="Quality"
          dueNext="2026-01-15"
          scheduleCode="overdue"
          scheduleLabel="Overdue"
          secondary={["SOP", "Annual", "Reviewer Pat"]}
          detailLine={null}
          badges={<DocumentWorkflowBadge status="in_progress" label="In Progress" />}
          actions={
            <DocumentRowActions
              sharepointUrl="https://example.sharepoint.com/doc"
              primary={<button type="button">Manage Review</button>}
            />
          }
        />
      </DocumentListShell>,
    );

    expect(container.querySelector("table")).toBeNull();
    expect(container.textContent).toContain("QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG");
    expect(container.textContent).toContain(longTitle);
    expect(container.textContent).toContain("Overdue");
    expect(container.textContent).toContain("In Progress");
    expect(container.textContent).toContain("Manage Review");
    expect(container.textContent).toContain("Open Document");
    expect(container.querySelector("p.truncate")).not.toBeNull();
    expect(DOCUMENT_LIST_GRID).toContain("xl:grid-cols-");
  });

  it("handles missing metadata without placeholders collapsing the row", () => {
    mount(
      <DocumentListRow
        documentNumber="SOP-1"
        title="Minimal"
        departmentName="Production"
        dueNext={null}
        scheduleCode="unscheduled"
        scheduleLabel="Unscheduled"
        secondary={[]}
        detailLine={null}
        actions={<DocumentRowActions primary={<button type="button">Details</button>} />}
      />,
    );

    expect(container.textContent).toContain("SOP-1");
    expect(container.textContent).toContain("—");
    expect(container.textContent).toContain("Unscheduled");
  });

  it("shows compliance badge tones for schedule status", () => {
    mount(<DocumentComplianceBadge code="due_soon" label="Due Soon" />);
    expect(container.textContent).toContain("Due Soon");
  });

  it("keeps primary actions visible with overflow menu for secondary actions", () => {
    let archived = false;
    mount(
      <DocumentRowActions
        primary={<button type="button">Edit</button>}
        menuItems={[{ label: "Archive", onClick: () => { archived = true; } }]}
      />,
    );

    expect(container.textContent).toContain("Edit");
    const more = container.querySelector('button[aria-label="More actions"]');
    expect(more).not.toBeNull();
    act(() => {
      more!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    const archive = [...container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "Archive",
    );
    expect(archive).not.toBeNull();
    act(() => {
      archive!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(archived).toBe(true);
  });

  it("applies responsive min-width guards on shell", () => {
    mount(
      <DocumentListShell countLabel="0 documents" dueColumnLabel="Review due">
        <li />
      </DocumentListShell>,
    );
    expect(container.querySelector(".min-w-0")).not.toBeNull();
    expect(container.textContent).toContain("Review due");
  });
});
