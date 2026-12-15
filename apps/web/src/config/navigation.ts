import {
  Activity,
  ChartColumn,
  CircleDollarSign,
  ClipboardCheck,
  ClipboardList,
  Clock,
  Database,
  Droplets,
  FilePlus2,
  FileSearch,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  Gauge,
  Grid2x2,
  HardHat,
  Handshake,
  Inbox,
  LayoutDashboard,
  Leaf,
  ListChecks,
  Mail,
  Printer,
  RefreshCw,
  ScrollText,
  Settings,
  ShieldCheck,
  TableProperties,
  Tags,
  Upload,
  TrendingDown,
  Truck,
  UserRound,
  Users,
  Wrench,
} from "lucide-react";

import { findNavItemByHref, type NavItem, type NavSection } from "@/lib/navigation";

const APP = { all: ["app.view"] } as const;

export const navigation: NavSection[] = [
  {
    id: "main",
    items: [
      { id: "overview", label: "Overview", href: "/", exact: true, icon: LayoutDashboard, requires: APP },
      {
        id: "my-assignments",
        label: "My Assignments",
        href: "/my-assignments",
        icon: Inbox,
        requires: { all: ["assignments.viewOwn"] },
        description: "Corrective Action Reports, CAR actions and quality cost items assigned to you.",
      },
    ],
  },
  {
    id: "modules",
    label: "Modules",
    items: [
      {
        id: "quality",
        label: "Quality",
        icon: FlaskConical,
        status: "in-development",
        description: "Raw material, in-process, and finished product quality analysis.",
        children: [
          { id: "quality-overview", label: "Overview", href: "/quality", exact: true, requires: { all: ["quality.view"] } },
          {
            id: "quality-raw-materials",
            label: "Raw Materials",
            children: [
              {
                id: "quality-moisture",
                label: "Moisture Analysis",
                href: "/quality/raw-materials/moisture",
                icon: Droplets,
                status: "in-development",
                fixture: true,
                requires: { all: ["quality.view"] },
                description: "Moisture, color, and combined BD of incoming raw materials.",
              },
            ],
          },
          {
            id: "quality-cost",
            label: "Cost of Quality",
            children: [
              {
                id: "quality-cost-register",
                label: "Quality Cost Register",
                href: "/quality/cost/register",
                icon: ClipboardList,
                status: "in-development",
                requires: { all: ["qualityCost.view"] },
                description:
                  "Every quality cost item, classified as prevention, appraisal, internal or external failure. Add, review and update items here.",
              },
              {
                id: "quality-copq",
                label: "Cost of Poor Quality",
                href: "/quality/cost/copq",
                icon: CircleDollarSign,
                status: "in-development",
                requires: { all: ["qualityCost.view", "qualityDashboard.view"] },
                description:
                  "Internal and external failure costs from the Quality Cost Register: confirmed cost, potential exposure, recovery, trends and aging, plus an incident cost estimator.",
              },
              {
                id: "quality-coq-matrix",
                label: "COQ Matrix",
                href: "/quality/cost/matrix",
                icon: Grid2x2,
                status: "in-development",
                requires: { all: ["qualityCost.view", "qualityDashboard.view"] },
                description:
                  "Prevention, appraisal, internal and external failure costs from the Quality Cost Register, and the cost of quality mix.",
              },
            ],
          },
          {
            id: "quality-cars",
            label: "Corrective Action Reports",
            children: [
              {
                id: "quality-cars-dashboard",
                label: "Dashboard",
                href: "/quality/cars",
                exact: true,
                icon: ChartColumn,
                status: "in-development",
                requires: { all: ["car.view", "qualityDashboard.view"] },
                description:
                  "Open, past-due and due-soon CARs, effectiveness reviews waiting, trends, aging and cost impact.",
              },
              {
                id: "quality-cars-register",
                label: "CAR Register",
                href: "/quality/cars/register",
                icon: ClipboardCheck,
                status: "in-development",
                requires: { all: ["car.view"] },
                description:
                  "Every Corrective Action Report with its status, actions, effectiveness and cost impact. Select a CAR to open, edit and progress it.",
              },
              {
                id: "quality-cars-new",
                label: "+ New CAR",
                href: "/quality/cars/new",
                icon: FilePlus2,
                status: "in-development",
                requires: { all: ["car.view", "car.create"] },
                description:
                  "Record a new Corrective Action Report. Only the subject and request date are needed to save; the other steps can be completed later.",
              },
            ],
          },
        ],
      },
      {
        id: "mechanical-integrity",
        label: "Mechanical Integrity",
        href: "/mechanical-integrity",
        icon: Wrench,
        status: "not-configured",
        requires: APP,
        description: "Inspection, testing, and preventive maintenance of fixed equipment.",
      },
      {
        id: "safety",
        label: "Safety",
        icon: HardHat,
        status: "in-development",
        description:
          "Departmental safety reporting: Incident & Near Miss, Safety Observations, Safety Performance, TRIR Experience, and Process Safety Management.",
        children: [
          { id: "safety-overview", label: "Overview", href: "/safety", exact: true, requires: { all: ["safety.view"] } },
          {
            id: "safety-incidents",
            label: "Incident & Near Miss",
            description: "Monthly incident classification, near miss, LOPC, damage, PIT, and PSIF counts.",
            children: [
              {
                id: "safety-incidents-data-entry",
                label: "Data Entry",
                href: "/safety/incidents/data-entry",
                icon: TableProperties,
                status: "in-development",
                requires: { all: ["safetyRecord.view"] },
                description: "Enter monthly Incident & Near Miss counts in the familiar spreadsheet layout.",
              },
              {
                id: "safety-incidents-dashboard",
                label: "Dashboard",
                href: "/safety/incidents/dashboard",
                icon: ChartColumn,
                status: "in-development",
                requires: { all: ["safetyRecord.view", "safetyDashboard.view"] },
                description:
                  "Year-to-date Incident, Near Miss, LOPC, PSIF, PIT and damage counts, with monthly trends through a chosen month.",
              },
            ],
          },
          {
            id: "safety-observations",
            label: "Safety Observations",
            description: "Safe and unsafe acts and conditions, recorded one observation at a time.",
            children: [
              {
                id: "safety-observations-entry",
                label: "Observations",
                href: "/safety/observations",
                exact: true,
                icon: ClipboardList,
                status: "in-development",
                requires: { all: ["safetyObservation.view"] },
                description: "Record safe and unsafe acts and conditions, and review the month's observations.",
              },
              {
                id: "safety-observations-dashboard",
                label: "Dashboard",
                href: "/safety/observations/dashboard",
                icon: ChartColumn,
                status: "in-development",
                requires: { all: ["safetyObservation.view", "safetyDashboard.view"] },
                description: "Year-to-date Safe vs Unsafe, Act / Condition, and category trends.",
              },
            ],
          },
          {
            id: "safety-performance",
            label: "Safety Performance",
            description: "Worked hours and TRIR, First Aid, LOPC and Property & Equipment Damage rates.",
            children: [
              {
                id: "safety-performance-data-entry",
                label: "Data Entry",
                href: "/safety/performance/data-entry",
                icon: Clock,
                status: "in-development",
                requires: { all: ["safetyRecord.view"] },
                description: "Enter monthly worked hours and close months once their event counts are complete.",
              },
              {
                id: "safety-performance-dashboard",
                label: "Dashboard",
                href: "/safety/performance/dashboard",
                icon: Activity,
                status: "in-development",
                requires: { all: ["safetyRecord.view", "safetyDashboard.view"] },
                description: "YTD and 12-Month Rolling Average (12MRA) rates, worked hours, and annual TRIR.",
              },
            ],
          },
          {
            id: "safety-trir",
            label: "TRIR Experience",
            description: "Total Recordable Incident Rate history against the industry benchmark.",
            children: [
              {
                id: "safety-trir-experience",
                label: "Experience",
                href: "/safety/trir",
                icon: TrendingDown,
                status: "in-development",
                requires: { all: ["safetyRecord.view", "safetyDashboard.view"] },
                description:
                  "LCY TRIR by year and month with the benchmark, every calculation shown, and the methodology.",
              },
            ],
          },
          {
            id: "safety-psm",
            label: "Process Safety Management",
            description: "Process hazard analyses, their recommendations and hazard scenarios, and the actions that close them.",
            children: [
              {
                id: "safety-psm-command-center",
                label: "Command Center",
                href: "/safety/psm",
                exact: true,
                icon: Gauge,
                status: "in-development",
                requires: { all: ["psm.view"] },
                description:
                  "PHA recommendations from identification to verified closure: risk, dispositions, action status, deadlines and who holds the work.",
              },
              {
                id: "safety-psm-pha",
                label: "PHA Management",
                href: "/safety/psm/pha",
                icon: FileSearch,
                status: "in-development",
                requires: { all: ["psm.view"] },
                description:
                  "Process hazard analysis studies and every recommendation with its hazard scenarios, disposition and action.",
              },
              {
                id: "safety-psm-actions",
                label: "Action Items",
                href: "/safety/psm/actions",
                icon: ListChecks,
                status: "in-development",
                requires: { all: ["psm.view"] },
                description: "Actions generated from accepted recommendations, from assignment through verified closure.",
              },
              {
                id: "safety-psm-audits",
                label: "PSM Audits",
                href: "/safety/psm/audits",
                icon: ClipboardCheck,
                status: "not-configured",
                requires: { all: ["psm.view"] },
                description: "Compliance audits of the PSM elements. Not configured yet.",
              },
              {
                id: "safety-psm-reports",
                label: "Reports",
                href: "/safety/psm/reports",
                icon: FileSpreadsheet,
                status: "in-development",
                requires: { all: ["psm.view", "psm.export"] },
                description: "Excel workbooks of the recommendation register (with scenarios) and the action items.",
              },
              {
                id: "safety-psm-settings",
                label: "Settings",
                href: "/safety/psm/settings",
                icon: Settings,
                status: "in-development",
                requires: { all: ["psm.view"], any: ["psm.admin", "psm.import"] },
                description: "Departments, process nodes, email notifications and the PHA workbook import.",
              },
            ],
          },
        ],
      },
      {
        id: "document-control",
        label: "Document Control",
        icon: FileText,
        status: "in-development",
        description:
          "Centralized controlled documents, department ownership, periodic reviews and compliance reporting.",
        children: [
          {
            id: "document-control-overview",
            label: "Overview",
            href: "/documents",
            exact: true,
            icon: LayoutDashboard,
            status: "in-development",
            requires: { all: ["documentControl.view"] },
            description:
              "Plant-wide compliance dashboard for all departments: KPIs, charts, and actionable reviews. Opens Production SOP Management and Quality Management System workspaces.",
          },
          {
            id: "document-control-production",
            label: "Production SOPs",
            children: [
              {
                id: "document-control-production-overview",
                label: "Overview",
                href: "/documents/production/overview",
                exact: true,
                icon: LayoutDashboard,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Production SOP Management dashboard: compliance KPIs, assignment progress, and Monday planning.",
              },
              {
                id: "document-control-production-register",
                label: "SOP Register",
                href: "/documents/production",
                exact: true,
                icon: ClipboardList,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Production (PROD) SOP register: ownership, revision, review due dates, and SharePoint links.",
              },
              {
                id: "document-control-production-planning",
                label: "Review Planning",
                href: "/documents/production/planning",
                icon: ClipboardCheck,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Plan and start Production SOP review cycles. Schedule reviews against the Production register.",
              },
              {
                id: "document-control-production-reviews",
                label: "Review Assignments",
                href: "/documents/production/reviews",
                icon: Users,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Open Production SOP reviews with shift/group assignments, employee completion, and packets.",
              },
              {
                id: "document-control-production-history",
                label: "Review History",
                href: "/documents/production/history",
                icon: ClipboardCheck,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description: "Completed Production SOP review cycles (read-only history).",
              },
            ],
          },
          {
            id: "document-control-department-docs",
            label: "Quality Management System",
            children: [
              {
                id: "document-control-dept-overview",
                label: "Overview",
                href: "/documents/departments/overview",
                exact: true,
                icon: LayoutDashboard,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Quality Management System dashboard for non-Production controlled documents: KPIs, charts, and actionable reviews.",
              },
              {
                id: "document-control-dept-register",
                label: "Document Register",
                href: "/documents/departments/register",
                icon: ClipboardList,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Non-Production controlled documents (including plant-wide): ownership, revision, and due dates.",
              },
              {
                id: "document-control-dept-reviews",
                label: "Document Reviews",
                href: "/documents/departments/reviews",
                icon: ClipboardCheck,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description:
                  "Review tracker for non-Production documents using the standard assigned-reviewer workflow.",
              },
              {
                id: "document-control-dept-history",
                label: "Review History",
                href: "/documents/departments/history",
                icon: ClipboardCheck,
                status: "in-development",
                requires: { all: ["documentControl.view"] },
                description: "Completed non-Production document review cycles (read-only history).",
              },
            ],
          },
          {
            id: "document-control-reports",
            label: "Reports",
            href: "/documents/reports",
            icon: FileSpreadsheet,
            status: "in-development",
            requires: { all: ["documentControl.view", "documentControl.export"] },
            description:
              "Exports and compliance reports for Document Control. No reports are configured yet.",
          },
          {
            id: "document-control-administration",
            label: "Administration",
            children: [
              {
                id: "document-control-departments",
                label: "Departments",
                href: "/documents/departments",
                icon: Settings,
                status: "in-development",
                requires: { all: ["documentControl.admin"] },
                description:
                  "Maintain the Document Control department catalog: add, edit, deactivate and reactivate departments.",
              },
              {
                id: "document-control-classifications",
                label: "Classifications",
                href: "/documents/classifications",
                icon: Tags,
                status: "in-development",
                requires: { all: ["documentControl.admin"] },
                description:
                  "Maintain document classifications used on the controlled-document register.",
              },
              {
                id: "document-control-review-packets",
                label: "Review Packet Templates",
                href: "/documents/admin/review-packets",
                icon: Printer,
                status: "in-development",
                requires: { all: ["documentControl.admin"] },
                description:
                  "Configure and preview printable Production SOP review packet templates independent of active reviews.",
              },
              {
                id: "document-control-review-groups",
                label: "Review Groups",
                href: "/documents/review-groups",
                icon: Users,
                status: "in-development",
                requires: { all: ["documentControl.manageGroups"] },
                description:
                  "Configure SOP review assignment groups by shift and function, and manage group membership.",
              },
              {
                id: "document-control-employee-roster",
                label: "Employee Roster",
                href: "/documents/employee-roster",
                icon: UserRound,
                status: "in-development",
                requires: { all: ["documentControl.manageRoster"] },
                description:
                  "Maintain the Document Control review employee roster independent of application accounts.",
              },
              {
                id: "document-control-import",
                label: "Import Review",
                href: "/documents/import",
                icon: Upload,
                status: "in-development",
                requires: { all: ["documentControl.import"] },
                description:
                  "Preview a master document workbook, resolve exceptions, approve the import plan, execute approved creates and updates, and review import history.",
              },
            ],
          },
        ],
      },
      {
        id: "environmental",
        label: "Environmental",
        href: "/environmental",
        icon: Leaf,
        status: "not-configured",
        requires: APP,
        description: "Emissions, permits, and environmental compliance monitoring.",
      },
      {
        id: "procurement",
        label: "Procurement",
        href: "/procurement",
        icon: Truck,
        status: "not-configured",
        requires: APP,
        description: "Purchasing, supplier performance, and inbound material tracking.",
      },
      {
        id: "sales",
        label: "Sales",
        href: "/sales",
        icon: Handshake,
        status: "not-configured",
        requires: APP,
        description: "Orders, shipments, and customer demand.",
      },
    ],
  },
  {
    id: "administration",
    label: "Administration",
    items: [
      {
        id: "admin-users",
        label: "Users",
        href: "/admin/users",
        icon: Users,
        requires: { all: ["users.view"] },
        description: "Create user accounts, assign roles, activate and deactivate users, and issue password setup links.",
      },
      {
        id: "admin-roles",
        label: "Roles & Permissions",
        href: "/admin/roles",
        icon: ShieldCheck,
        requires: { all: ["roles.view"] },
        description: "Roles and the permissions each grants. A user's access is the union of their active roles.",
      },
      {
        id: "admin-email",
        label: "Email Management",
        icon: Mail,
        description: "Shared notification templates, workflows, delivery log, and email settings.",
        children: [
          {
            id: "admin-email-overview",
            label: "Overview",
            href: "/admin/email",
            exact: true,
            requires: { all: ["notifications.view"] },
            description: "Provider status, delivery mode, outbox health, and recent email deliveries.",
          },
          {
            id: "admin-email-templates",
            label: "Templates",
            href: "/admin/email/templates",
            requires: { all: ["notifications.templates.manage"] },
            description: "Edit draft email templates, preview variables, and publish revisions.",
          },
          {
            id: "admin-email-workflows",
            label: "Workflows",
            href: "/admin/email/workflows",
            requires: { all: ["notifications.workflows.manage"] },
            description: "Enable event workflows, choose recipient rules, and gate delivery on published templates.",
          },
          {
            id: "admin-email-deliveries",
            label: "Delivery Log",
            href: "/admin/email/deliveries",
            requires: { all: ["notifications.delivery.view"] },
            description: "Inspect queued and accepted emails, attempt history, and retry failed deliveries.",
          },
          {
            id: "admin-email-test",
            label: "Test Center",
            href: "/admin/email/test",
            requires: { all: ["notifications.test.send"] },
            description: "Preview and send TEST-labeled emails using authorized record context.",
          },
          {
            id: "admin-email-settings",
            label: "Settings",
            href: "/admin/email/settings",
            requires: { all: ["notifications.settings.manage"] },
            description: "View non-secret email configuration and emergency pause delivery.",
          },
        ],
      },
    ],
  },
  {
    id: "system",
    label: "System",
    items: [
      {
        id: "data-sources",
        label: "Data Sources",
        href: "/system/data-sources",
        icon: Database,
        requires: APP,
        description: "Connections to source systems that feed platform modules.",
      },
      {
        id: "sync",
        label: "Sync Status",
        href: "/system/sync",
        icon: RefreshCw,
        requires: APP,
        description: "Health and history of data synchronization jobs.",
      },
      {
        id: "audit",
        label: "Audit Log",
        href: "/system/audit",
        icon: ScrollText,
        requires: { all: ["audit.view"] },
        description: "Who changed what and when: user and role changes, password links, and record changes.",
      },
    ],
  },
];

/** Pages reached from the user menu rather than the sidebar. */
export const accountNavigation: NavSection[] = [
  {
    id: "account",
    items: [
      {
        id: "profile",
        label: "Profile",
        href: "/profile",
        icon: UserRound,
        requires: APP,
        description: "Your account details, roles and permissions, and your password.",
      },
    ],
  },
];

export const moduleItems: NavItem[] =
  navigation.find((section) => section.id === "modules")?.items ?? [];

export function getNavItem(href: string): NavItem {
  const item = findNavItemByHref([...navigation, ...accountNavigation], href);
  if (!item) throw new Error(`No navigation item registered for ${href}`);
  return item;
}
