// Response shapes of the FastAPI app, derived from its OpenAPI schema (src/lib/api-schema.ts, written
// by `npm run gen:api`). Only the names components import live here; never hand-write a shape.
import type { components } from "./api-schema";

type Schemas = components["schemas"];

export type Severity = keyof Schemas["SeverityCounts"];
export type ActionStatus = Schemas["ActionPatch"]["status"];

export type Service = Schemas["ServiceOut"];
export type GraphNode = Schemas["GraphNode"];
export type ServiceGraph = Schemas["GraphOut"];
export type PrunablePackage = Schemas["PrunableOut"];
export type Vulnerability = Schemas["VulnRow"];
export type Advisory = Schemas["VulnDetail"];
export type ServiceRisks = Schemas["RisksOut"];
export type Verdict = Schemas["VerdictOut"];
export type ScanResult = Schemas["ScanResult"];
export type VulnerabilityPage = Schemas["VulnPage"];
export type RemediationStep = Schemas["PlanStep"];
export type PlanAction = Schemas["ActionOut"];
export type RemediationPlan = Schemas["PlanOut"];
export type MeTeam = Schemas["MeTeam"];
export type Me = Schemas["MeOut"];
export type AlertSettings = Schemas["AlertSettingsOut"];
export type AlertSeverity = AlertSettings["min_severity"];
export type TeamMember = Schemas["MemberOut"];
export type TeamInvite = Schemas["InviteOut"];
export type ServiceToken = Schemas["TokenOut"];
export type CreatedToken = Schemas["TokenCreated"];
export type StatsOverview = Schemas["StatsOut"];
export type RiskPoint = Schemas["RiskPoint"];
export type JobHealth = Schemas["JobHealthOut"];
export type FixPr = Schemas["FixPrOut"];
export type FixAll = Schemas["FixAllOut"];
export type Cluster = Schemas["ClusterOut"];
export type ClusterMember = Schemas["ClusterMember"];
export type ClusterRedundancy = Schemas["RedundancyOut"];
