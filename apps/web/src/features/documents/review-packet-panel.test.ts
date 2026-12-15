import { describe, expect, it } from "vitest";

import type { ReviewEmployeeAssignment, ReviewRound } from "./api";
import { derivePacketStatuses } from "./review-packet-panel";

const assignee: ReviewEmployeeAssignment = {
  id: 1,
  reviewId: 1,
  roundId: 1,
  groupAssignmentId: null,
  sourceGroupId: null,
  employeeId: 9,
  employeePublicId: "pub-9",
  employeeNumber: "1",
  fullName: "A",
  employmentOrganization: null,
  sourceSystem: "MANUAL",
  shift: "A",
  functionalArea: "Finishing",
  groupCode: null,
  groupName: null,
  status: "pending",
  statusLabel: "Pending",
  excusedReason: null,
  completedAt: null,
  statusChangedAt: "2026-12-15T12:00:00Z",
  email: "a@example.com",
  emailAvailable: true,
  emailOrigin: "manual",
  emailVerified: true,
  notificationEligible: true,
  notificationStatus: "not_requested",
  notificationStatusLabel: "Not requested",
  notifiedEmail: null,
  notifiedAt: null,
  notificationError: null,
};

function round(
  partial: Partial<ReviewRound> & Pick<ReviewRound, "employeeAssignments">,
): ReviewRound {
  return {
    id: 1,
    reviewId: 1,
    roundNumber: 1,
    kind: "initial",
    kindLabel: "Initial",
    status: "open",
    statusLabel: "Open",
    required: true,
    assignmentDate: "2026-12-15",
    dueDate: "2026-12-29",
    reusedFromRoundId: null,
    generalFindings: null,
    operatorFeedbackSummary: null,
    additionalNotes: null,
    reviewerNotes: null,
    closedAt: null,
    groupAssignments: [],
    assignmentSummary: { pending: 1, completed: 0, excused: 0, total: 1 },
    sopCopy: null,
    ...partial,
  };
}

describe("derivePacketStatuses", () => {
  it("marks forms ready when assignees exist", () => {
    const status = derivePacketStatuses({
      round: round({ employeeAssignments: [assignee] }),
      sharepointUrl: "https://contoso.sharepoint.com/sop",
      sopUploaded: false,
    });
    expect(status.formsLabel).toBe("Forms Ready");
    expect(status.sopLabel).toBe("SOP Needed");
    expect(status.completeLabel).toBe("Complete Packet Incomplete");
  });

  it("flags missing SharePoint links", () => {
    const status = derivePacketStatuses({
      round: round({ employeeAssignments: [] }),
      sharepointUrl: "http://insecure.example/sop",
      sopUploaded: false,
    });
    expect(status.sopLabel).toBe("SharePoint Link Missing");
  });

  it("unlocks complete packet when SOP is retained", () => {
    const status = derivePacketStatuses({
      round: round({
        employeeAssignments: [assignee],
        sopCopy: {
          id: 3,
          reviewId: 1,
          roundId: 1,
          originalFilename: "sop.pdf",
          contentType: "application/pdf",
          fileExtension: "pdf",
          byteSize: 12,
          userConfirmedRevision: "C",
          status: "ready",
          errorMessage: null,
          uploadedAt: "2026-12-15T12:00:00Z",
          uploadedBy: "user",
          completePacketReady: true,
        },
      }),
      sharepointUrl: "https://contoso.sharepoint.com/sop",
    });
    expect(status.sopLabel).toBe("SOP Copy Ready");
    expect(status.completeLabel).toBe("Complete Packet Ready");
  });
});
