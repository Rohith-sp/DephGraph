from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import BigBodyId, Page

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "NONE"]  # vulnerability.severity CHECK
ActionStatus = Literal["PENDING", "DONE", "SKIPPED"]


class ServiceOut(BaseModel):
    service_id: int
    team_id: int
    team_name: str
    name: str
    language: str | None
    repo_url: str | None
    root_path: str
    package_count: int
    vuln_count: int
    critical_count: int
    worst_severity: Severity | None  # None: nothing open, or nothing scored
    last_error: str | None = None  # why the last import was refused; only without packages


class GraphService(BaseModel):
    service_id: int
    name: str
    team_name: str
    language: str | None


class GraphNode(BaseModel):
    id: str
    package_id: int
    name: str
    ecosystem: str
    version: str
    is_direct: bool
    description: str | None
    depth: int
    vuln_count: int
    max_cvss: float | None
    fixed_in: str | None  # version that fixes its worst vulnerability
    running: bool | None  # seen loaded in production; None: no collector reported on it


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str


class GraphOut(BaseModel):
    service: GraphService
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = False  # transitive closure stopped at the depth cap


class PrunableOut(BaseModel):
    package_id: int
    name: str
    ecosystem: str
    version: str
    exec_count: int
    deploy_seq: int


class LicenceRisk(BaseModel):
    name: str
    version: str
    licence: str
    is_direct: bool


class AbandonedPackage(BaseModel):
    name: str
    version: str
    score: int  # 0 to 100, see v_abandonment


class RisksOut(BaseModel):
    licences: list[LicenceRisk]
    abandoned: list[AbandonedPackage]


class VulnRef(BaseModel):
    vuln_id: int
    osv_id: str
    severity: Severity | None
    cvss_score: float | None


class VulnerablePackage(BaseModel):
    package_id: int
    name: str
    version: str
    depth: int
    path: list[str]
    vulns: list[VulnRef]


class BlastRadiusOut(BaseModel):
    service_id: int
    vulnerable_packages: list[VulnerablePackage]
    total_vulns: int
    critical_count: int
    truncated: bool = False  # transitive closure stopped at the depth cap: some paths are missing
    cached: bool = False


class VulnOut(BaseModel):
    vuln_id: int
    osv_id: str
    title: str | None
    severity: Severity | None
    cvss_score: float | None
    published_at: datetime | None
    affected_packages: int
    affected_services: int
    has_fix: bool


class VulnHit(BaseModel):
    name: str
    ecosystem: str
    version: str
    fixed_in: str | None
    description: str | None


class VulnService(BaseModel):
    service_id: int
    name: str


class VulnRow(VulnOut):
    hits: list[VulnHit]  # the caller's package versions it affects
    services: list[VulnService]


class AffectedOut(BaseModel):
    package_id: int
    name: str
    ecosystem: str
    version: str
    fixed_in: str | None
    description: str | None


class VulnDetail(VulnOut):
    summary: str | None
    details: str | None
    affected: list[AffectedOut]


class PlanTarget(BaseModel):
    service_id: int
    name: str
    can_open_pr: bool  # the service's own manifest may declare it: direct, pip or npm, on GitHub
    pr_url: str | None  # the fix pull request DephGraph opened for this upgrade, if any
    pr_state: Literal["OPEN", "MERGED", "CLOSED"] | None


class PlanStep(BaseModel):
    step: int
    package: str
    package_id: int
    ecosystem: str
    description: str | None
    from_version: str
    to_version: str
    to_version_checked: bool  # False: OSV did not answer about `to_version`
    to_version_vulns: list[str]  # advisories `to_version` still has; a fix PR is refused then
    vulns_fixed: list[str]
    services_affected: list[str]
    targets: list[PlanTarget]
    new_coverage: int
    cumulative_coverage_pct: float
    total_findings: int  # everything open in the team, fixable or not; the same on every step
    plan_id: int | None  # most recent saved plan of the team that holds this upgrade
    action_seq: int | None
    action_status: ActionStatus | None


class FixPrCreate(BaseModel):
    service_id: BigBodyId
    package_id: BigBodyId


class FixPrOut(BaseModel):
    url: str
    created: bool  # False: the pull request was already open
    needs_lockfile: bool  # a lockfile next to the manifest still has the old version


class FixAllCreate(BaseModel):
    service_id: BigBodyId


class FixedPackage(BaseModel):
    package_id: int
    package: str
    to_version: str


class SkippedPackage(BaseModel):
    package: str
    reason: str
    url: str | None = None  # the pull request that already covers it


class FixAllOut(FixPrOut):
    packages: list[FixedPackage]  # what the pull request raises
    skipped: list[SkippedPackage]  # vulnerable, but left out


class PlanCreate(BaseModel):
    team_id: BigBodyId
    title: str | None = Field(default=None, max_length=255)


class ActionOut(BaseModel):
    action_seq: int
    description: str | None
    status: ActionStatus


class PlanOut(BaseModel):
    plan_id: int
    team_id: int
    title: str | None
    status: Literal["DRAFT", "ACTIVE", "CLOSED"]
    coverage_pct: float
    actions: list[ActionOut]


class ActionPatch(BaseModel):
    status: ActionStatus


class SeverityCounts(BaseModel):
    CRITICAL: int = 0
    HIGH: int = 0
    MEDIUM: int = 0
    LOW: int = 0
    UNSCORED: int = 0


class VulnPage(Page[VulnRow]):
    severity_counts: SeverityCounts  # of the same search with any severity


class RiskPoint(BaseModel):
    day: date
    open_findings: int  # (service, package, vulnerability), as the remediation plan counts them
    critical_findings: int


class StatsOut(BaseModel):
    services: int
    packages: int
    open_vulns: int
    critical_vulns: int
    prunable_packages: int
    severity_counts: SeverityCounts


class SyncOut(BaseModel):
    packages_scanned: int
    vulns_fetched: int


class ClusterMember(BaseModel):
    package_id: int
    name: str
    ecosystem: str
    x: float | None  # null only if Mongo embeddings are unavailable
    y: float | None


class ClusterOut(BaseModel):
    cluster_id: int
    label: str
    keywords: list[str]
    member_count: int
    members: list[ClusterMember]
    embeddings_available: bool = True  # False: the embedding store could not be read


class RedundancyOut(BaseModel):
    service_id: int
    service_name: str
    cluster_id: int
    cluster_label: str
    package_count: int
    packages: list[str]


class VerdictOut(BaseModel):
    pr_number: int
    dep_name: str
    verdict: Literal["PASS", "ADVISORY", "BLOCK"]
    stage_reached: int
    reasoning: str | None
    decided_at: datetime


class MeTeam(BaseModel):
    team_id: int
    name: str
    slug: str
    role: Literal["member", "admin"]


class MeOut(BaseModel):
    user_id: str
    allowed: bool  # False: see `reason`; every other route answers 403
    org_admin: bool  # may create teams
    reason: str | None = None
    teams: list[MeTeam]
