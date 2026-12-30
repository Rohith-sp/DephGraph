import json
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pymongo.errors import PyMongoError
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentMember, Member, get_current_user
from app.config import settings
from app.database import DbSession
from app.models.mongo import raw_manifests
from app.models.sql import RemediationAction, RemediationPlan
from app.schemas.analysis import (
    ActionOut,
    ActionPatch,
    FixAllCreate,
    FixAllOut,
    FixPrCreate,
    FixPrOut,
    PlanCreate,
    PlanOut,
    PlanStep,
)
from app.schemas.common import BigId, Envelope, SmallId, ok
from app.services import cache, fix_pr, github, upgrade
from app.services.cache import cached_json
from app.services.manifest_parser import is_lockfile
from app.services.queries import LATEST, open_vuln_rows, rows, version_key
from app.services.set_cover import greedy_set_cover

log = structlog.get_logger()
router = APIRouter(
    prefix="/remediation", dependencies=[Depends(get_current_user)], tags=["remediation"]
)


def _targets(rs: list[dict[str, Any]]) -> dict[int, tuple[str, bool]]:
    """Service id -> (name, whether a fix PR can be opened there) for one upgrade."""
    found: dict[int, tuple[str, bool]] = {}
    for r in rs:
        can = (
            r["is_direct"]
            and r["ecosystem"] in fix_pr.ECOSYSTEMS
            and github.full_name(r["repo_url"]) is not None
        )
        found[r["service_id"]] = (
            r["service_name"],
            can or found.get(r["service_id"], ("", False))[1],
        )
    return found


async def build_plan(
    session: AsyncSession, team_id: int, member: Member, service_id: int | None = None
) -> list[dict[str, Any]]:
    """Greedy set cover over fixable open vulns; one step = upgrade one package.

    `service_id` limits the plan to that service's findings. The versions to go to are still chosen
    for the whole team, because a fix pull request uses those.
    """
    if team_id not in member.team_ids:  # another team's id looks like a missing one
        raise HTTPException(404, "Team not found")
    open_rows = await open_vuln_rows(session, team_id)
    by_pkg: dict[int, list[dict[str, Any]]] = {}
    known: dict[upgrade.Package, set[str]] = {}
    for r in open_rows:
        known.setdefault((r["ecosystem"], r["package_name"]), set()).add(r["osv_id"])
        if r["fixed_in"]:
            by_pkg.setdefault(r["package_id"], []).append(r)
    await session.rollback()  # reading is done: hold no connection while OSV is asked
    targets = await upgrade.safe_targets(
        {
            (rs[0]["ecosystem"], rs[0]["package_name"]): upgrade.first_fix(rs)
            for rs in by_pkg.values()
        },
        known,
    )
    if service_id is not None:
        open_rows = [r for r in open_rows if r["service_id"] == service_id]
        by_pkg = {
            pid: kept
            for pid, rs in by_pkg.items()
            if (kept := [r for r in rs if r["service_id"] == service_id])
        }
    # element = (service, package, vuln): upgrading P in one service must not mark Q's rows fixed
    findings = {(r["service_id"], r["package_id"], r["vuln_id"]) for r in open_rows}
    steps = greedy_set_cover(
        findings,
        {pid: {(r["service_id"], pid, r["vuln_id"]) for r in rs} for pid, rs in by_pkg.items()},
    )
    plan = []
    for s in steps:
        fixed = set(s["vulns_fixed"])
        rs = [
            r
            for r in by_pkg[s["package"]]
            if (r["service_id"], r["package_id"], r["vuln_id"]) in fixed
        ]
        target = targets[(rs[0]["ecosystem"], rs[0]["package_name"])]
        plan.append(
            {
                "step": s["step"],
                "package": rs[0]["package_name"],
                "package_id": s["package"],
                "ecosystem": rs[0]["ecosystem"],
                "description": rs[0]["description"],
                "from_version": ", ".join(
                    sorted(
                        {r["version_string"] for r in rs},
                        key=lambda v: version_key(v, rs[0]["ecosystem"]),
                    )
                ),
                "to_version": target.version,
                "to_version_checked": target.checked,
                "to_version_vulns": list(target.vulns),
                "vulns_fixed": sorted({r["osv_id"] for r in rs}),
                "vuln_ids": sorted({r["vuln_id"] for r in rs}),
                "services_affected": sorted({r["service_name"] for r in rs}),
                "targets": [
                    {
                        "service_id": sid,
                        "name": name,
                        "can_open_pr": can,
                        "pr_url": None,
                        "pr_state": None,
                    }
                    for sid, (name, can) in sorted(_targets(rs).items())
                ],
                "new_coverage": s["new_coverage"],
                "cumulative_coverage_pct": s["cumulative_coverage_pct"],
                "total_findings": len(findings),
            }
        )
    return plan


async def saved_state(session: AsyncSession, team_id: int) -> dict[str, tuple[int, int, str]]:
    """ "Upgrade {package} {from}" -> (plan_id, action_seq, status) from the team's most recent saved plan.

    A saved action is identified by its description up to " -> ": plan rows keep no package id,
    action_seq is positional (it shifts whenever the greedy cover changes) and the version to go
    to changes with what OSV knows.
    """
    saved = await rows(
        session,
        "SELECT a.plan_id, a.action_seq, a.description, a.status FROM remediation_action a "
        "WHERE a.plan_id = (SELECT max(plan_id) FROM remediation_plan WHERE team_id = :t)",
        t=team_id,
    )
    return {
        str(a["description"]).split(" -> ", 1)[0]: (a["plan_id"], a["action_seq"], a["status"])
        for a in saved
    }


async def add_fix_prs(session: AsyncSession, team_id: int, steps: list[dict[str, Any]]) -> bool:
    """Put the saved fix pull request of each (service, package, version) on its plan target; an open
    one to another version counts too (fix-all leaves such a package out). False when the saved ones
    could not be read."""
    saved = await fix_pr.saved_prs(session, team_id)
    if saved is None:
        return False
    saved = [p for p in saved if p["state"] != "OUTDATED"]  # the plan offers a new one instead
    by_key = {(p["service_id"], p["package_id"], p["to_version"]): p for p in saved}
    opened = {(p["service_id"], p["package_id"]): p for p in saved if p["state"] == "OPEN"}
    for s in steps:
        for t in s["targets"]:
            key = (t["service_id"], s["package_id"])
            pr = by_key.get((*key, s["to_version"]))
            if not pr or pr["state"] != "OPEN":
                pr = opened.get(key) or pr
            if pr:
                t["pr_url"], t["pr_state"] = pr["url"], pr["state"]
    return True


async def drop_undeclared(session: AsyncSession, steps: list[dict[str, Any]]) -> bool:
    """Clear `can_open_pr` where the service's stored manifest does not declare the package: a
    lockfile ingested alone marks every package direct. The check is the edit the pull request
    would make. A deployment with nothing stored keeps the flag. False when Mongo is unreachable."""
    ids = list({t["service_id"] for s in steps for t in s["targets"] if t["can_open_pr"]})
    if not ids:
        return True
    latest = await rows(
        session,
        f"WITH {LATEST} SELECT service_id, deploy_seq FROM latest WHERE service_id = ANY(:ids)",
        ids=ids,
    )
    wanted = [{"service_id": r["service_id"], "deploy_seqs": r["deploy_seq"]} for r in latest]
    stored: dict[int, list[dict[str, Any]]] = {}
    try:
        fields = {"service_id": 1, "ecosystem": 1, "filename": 1, "raw_content": 1}
        async for d in raw_manifests().find({"$or": wanted}, fields):
            stored.setdefault(d["service_id"], []).append(d)
    except PyMongoError as e:
        log.warning("raw_store_unavailable", error=str(e))
        return False

    def declares(doc: dict[str, Any], step: dict[str, Any]) -> bool:
        name = doc.get("filename", "").lower()
        if doc["ecosystem"] != step["ecosystem"] or is_lockfile(step["ecosystem"], name):
            return False
        if "/" in name or name == "pyproject.toml":  # a fix PR edits neither
            return False
        try:
            bump = fix_pr.BUMP[step["ecosystem"]]
            return bump(doc["raw_content"], step["package"], step["to_version"]) is not None
        except (ValueError, AttributeError):  # not editable by hand-off, or not that format
            return False

    for s in steps:
        for t in s["targets"]:
            if t["can_open_pr"] and t["service_id"] in stored:
                t["can_open_pr"] = any(declares(d, s) for d in stored[t["service_id"]])
    return True


@router.get("/plan/{team_id}", response_model=Envelope[list[PlanStep]])
async def get_plan(
    team_id: BigId,
    request: Request,
    session: DbSession,
    member: CurrentMember,
    service_id: BigId | None = None,
) -> Response:
    complete = True

    async def build() -> str:
        nonlocal complete
        steps = await build_plan(session, team_id, member, service_id)
        # an answer OSV could not check is not worth keeping: the next request asks again
        complete = not settings.gate_live_lookup or all(s["to_version_checked"] for s in steps)
        # a saved plan covers the whole team, so its ticks do not belong to one service's steps
        saved = await saved_state(session, team_id) if service_id is None else {}
        complete = await add_fix_prs(session, team_id, steps) and complete
        complete = await drop_undeclared(session, steps) and complete
        for s in steps:
            s["plan_id"], s["action_seq"], s["action_status"] = saved.get(
                f"Upgrade {s['package']} {s['from_version']}",
                (None, None, None),
            )
        return json.dumps([{k: s[k] for k in PlanStep.model_fields} for s in steps])

    return await cached_json(request, build, member, ver="v8:", keep=lambda: complete)


@router.post("/plan", response_model=Envelope[PlanOut], status_code=201)
async def create_plan(
    body: PlanCreate, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    plan = await build_plan(session, body.team_id, member)
    row = RemediationPlan(
        team_id=body.team_id,
        title=body.title or f"Remediation plan ({len(plan)} steps)",
        coverage_pct=plan[-1]["cumulative_coverage_pct"] if plan else 0,
    )
    session.add(row)
    await session.flush()
    actions = [
        RemediationAction(
            plan_id=row.plan_id,
            action_seq=s["step"],
            description=f"Upgrade {s['package']} {s['from_version']} -> {s['to_version']} "
            f"(fixes {len(s['vuln_ids'])} vulnerabilities)",
        )
        for s in plan
    ]
    session.add_all(actions)
    await session.flush()
    for s in plan:
        await session.execute(
            text("INSERT INTO resolves (plan_id, action_seq, vuln_id) VALUES (:p, :q, :v)"),
            [{"p": row.plan_id, "q": s["step"], "v": v} for v in s["vuln_ids"]],
        )
    await session.commit()
    await cache.bump([row.team_id])
    return ok(
        {
            "plan_id": row.plan_id,
            "team_id": row.team_id,
            "title": row.title,
            "status": "DRAFT",
            "coverage_pct": row.coverage_pct,
            "actions": [
                {"action_seq": a.action_seq, "description": a.description, "status": "PENDING"}
                for a in actions
            ],
        }
    )


@router.post("/fix-pr", response_model=Envelope[FixPrOut], status_code=201)
async def open_fix_pr(
    body: FixPrCreate, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    """Open a pull request that raises one package in one service; team admins only."""
    return ok(await fix_pr.open_pr(session, member, body.service_id, body.package_id))


@router.post("/fix-pr/service", response_model=Envelope[FixAllOut], status_code=201)
async def open_service_fix_pr(
    body: FixAllCreate, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    """One pull request for every fixable package of one service; team admins only."""
    return ok(await fix_pr.open_service_pr(session, member, body.service_id))


@router.patch("/plan/{plan_id}/actions/{seq}", response_model=Envelope[ActionOut])
async def patch_action(
    plan_id: BigId, seq: SmallId, body: ActionPatch, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    updated = (
        await session.execute(
            update(RemediationAction)
            .where(
                RemediationAction.plan_id == plan_id,
                RemediationAction.action_seq == seq,
                RemediationAction.plan_id.in_(
                    select(RemediationPlan.plan_id).where(
                        RemediationPlan.team_id.in_(member.team_ids)
                    )
                ),
            )
            .values(status=body.status)
            .returning(
                RemediationAction.description,
                RemediationAction.status,
                select(RemediationPlan.team_id)
                .where(RemediationPlan.plan_id == plan_id)
                .scalar_subquery()
                .label("team_id"),
            )
        )
    ).first()
    if updated is None:
        raise HTTPException(404, "Action not found")
    await session.commit()
    await cache.bump([updated.team_id])
    return ok({"action_seq": seq, "description": updated.description, "status": updated.status})
