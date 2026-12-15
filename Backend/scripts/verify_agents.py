"""Offline Groq simulation with real rollback-protected allocation services."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import func, select

from app import create_app
from app.core.exceptions import ConflictError
from app.extensions import db
from app.models import AgentExecution, Allocation, DonorProfile, User
from app.modules.agents import orchestrator
from app.modules.agents.llm import LLMError
from app.modules.agents.orchestrator import run_donation_workflow
from scripts import verify_allocation as verification
from scripts.verify_allocation import (
    actor,
    api,
    check,
    disposable_fixture_lifecycle,
    rollback_database,
    scenario,
    setup_fixtures,
)


class SyntheticClient:
    def __init__(self):
        self.requests = 0

    def complete(self, messages, *, tools):
        self.requests += 1
        if self.requests == 3:
            assert messages[-1]["role"] == "tool"
            raise LLMError("Synthetic provider failure.")
        name = "rank_candidates" if self.requests == 1 else "allocate_donation"
        return {
            "tool_calls": [
                {"id": f"call_{self.requests}", "name": name, "arguments": {}}
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", action="store_true")
    args = parser.parse_args()
    app = create_app(config_overrides={"LOG_LEVEL": "WARNING"})
    if args.concurrency:
        with app.app_context():
            if os.getenv(
                "FOODBRIDGE_DISPOSABLE_DB"
            ) != "1" or db.engine.url.database not in {
                "foodbridge_allocation_test",
                "foodbridge_ci",
            }:
                raise RuntimeError(
                    "Concurrency requires the marked disposable database."
                )
    with app.app_context(), rollback_database() as connection:
        fixture = setup_fixtures()
        verify_boundaries(connection, fixture)
        verify_authorization(app, connection, fixture)
        result = run_donation_workflow(
            actor(fixture["donor_user"]),
            fixture["donation_id"],
            client=SyntheticClient(),
        )
        assert result["status"] == "COMPLETED", result
        assert result["donation_status"] == "ALLOCATED"
        assert result["reason"] == "AWAITING_NGO_RESPONSES"
        assert result["error_category"] == "LLM_UNAVAILABLE"
        assert result["allocation_summary"]["remaining_meals"] == 5
        assert db.session.scalar(select(func.count()).select_from(AgentExecution)) >= 3
        before = db.session.scalar(select(func.count()).select_from(Allocation))
        abandoned_id = uuid4()
        db.session.add(
            AgentExecution(
                id=abandoned_id,
                workflow_id=abandoned_id,
                donation_id=fixture["donation_id"],
                initiating_user_id=fixture["donor_user"],
                agent_name="orchestrator",
                action="workflow",
                status="RUNNING",
            )
        )
        db.session.commit()
        resumed = run_donation_workflow(
            actor(fixture["donor_user"]),
            fixture["donation_id"],
            client=SyntheticClient(),
        )
        assert resumed["requests"] == 0
        assert db.session.scalar(select(func.count()).select_from(Allocation)) == before
        check(True, "Eight allocation and failure reconciliation assertions passed")
        recovered = db.session.get(AgentExecution, abandoned_id)
        check(
            recovered.status == "COMPLETED"
            and recovered.error_category == "ABANDONED_EXECUTION"
            and recovered.output_data["allocation_summary"]["allocation_count"] == 3,
            "Abandoned execution reconciles committed reservations without replay",
        )
    if args.concurrency:
        with app.app_context(), disposable_fixture_lifecycle():
            verify_concurrency(app)
    print(
        f"Agent verification groups/checks: {verification.passed} passed, {verification.failed} failed"
    )
    return int(bool(verification.failed))


def calls(*names):
    return {
        "usage": None,
        "tool_calls": [
            {"id": uuid4().hex, "name": name, "arguments": {}} for name in names
        ],
    }


class ResponseClient:
    def __init__(self, response):
        self.response = response

    def complete(self, messages, *, tools):
        assert not db.session().in_transaction()
        response = self.response()
        if messages[-1]["role"] == "tool":
            assistant_index = max(
                i for i, msg in enumerate(messages) if msg["role"] == "assistant"
            )
            assert [msg["tool_call_id"] for msg in messages[assistant_index + 1 :]] == [
                call["id"] for call in messages[assistant_index]["tool_calls"]
            ]
        return response


def verify_boundaries(connection, fixture):
    owner, donation = fixture["donor_user"], fixture["donation_id"]

    def run(response):
        with scenario(connection):
            return run_donation_workflow(
                actor(owner), donation, client=ResponseClient(response)
            )

    result = run(lambda: calls("inspect_donation", "inspect_supply"))
    check(
        (result["requests"], result["tool_executions"], result["reason"])
        == (4, 8, "REQUEST_LIMIT"),
        "Four requests, eight tools, and ordered multi-call messages",
    )
    result = run(lambda: calls(*(["inspect_donation"] * 9)))
    check(
        result["tool_executions"] == 0 and result["reason"] == "TOOL_LIMIT",
        "Oversized tool response is rejected before executing",
    )
    duplicate = calls("inspect_donation", "inspect_supply")
    duplicate["tool_calls"][1]["id"] = duplicate["tool_calls"][0]["id"]
    check(
        run(lambda: duplicate)["tool_executions"] == 0,
        "Duplicate IDs reject entire batch",
    )
    invalid = calls("inspect_donation")
    invalid["tool_calls"][0]["arguments"] = {"donation_id": str(uuid4())}
    check(
        run(lambda: invalid)["error_category"] == "VALIDATION_ERROR",
        "Cross-donation model arguments rejected",
    )
    check(
        run(lambda: {"usage": None, "tool_calls": {}})["status"] == "FAILED",
        "Malformed provider output fails safely",
    )
    check(
        run(lambda: calls("predict_urgency"))["status"] == "FAILED",
        "Lifecycle guard prevents urgency replay for a prioritized donation",
    )
    for message in ("Groq request timed out.", "Groq rate limit reached."):

        def fail(message=message):
            raise LLMError(message)

        result = run(fail)
        check(
            result["requests"] == 1 and result["error_category"] == "LLM_UNAVAILABLE",
            f"Single attempt on simulated provider failure ({message})",
        )
    with (
        scenario(connection),
        patch.object(orchestrator, "GroqClient") as sdk,
        patch.object(orchestrator, "monotonic", side_effect=[0, 85, 91, 91]),
    ):
        sdk.return_value.complete.return_value = calls("inspect_donation")
        result = run_donation_workflow(actor(owner), donation)
        config = sdk.call_args.args[0]
        check(
            config["GROQ_MAX_RETRIES"] == 0 and config["GROQ_TIMEOUT_SECONDS"] == 5,
            "Provider retries disabled and timeout follows remaining budget",
        )
        check(
            result["reason"] == "DURATION_LIMIT" and result["tool_executions"] == 0,
            "Elapsed duration prevents starting a tool after provider returns",
        )


def verify_authorization(app, connection, fixture):
    owner, donation = fixture["donor_user"], fixture["donation_id"]
    path = f"/api/v1/agents/donations/{donation}/process"
    with scenario(connection):
        client = app.test_client()
        for user, code in (
            (None, 401),
            (fixture["admin_user"], 403),
            (fixture["other_donor_user"], 404),
        ):
            api(client, "POST", path, user, code, {})
        api(client, "POST", "/api/v1/agents/donations/invalid/process", owner, 404, {})
        api(client, "POST", path, owner, 422, {"donation_id": str(uuid4())})
        profile = db.session.get(DonorProfile, fixture["donor_id"])
        profile.is_verified = False
        db.session.commit()
        api(client, "POST", path, owner, 403, {})
        db.session.get(User, owner).is_active = False
        db.session.commit()
        api(client, "POST", path, owner, 403, {})


def verify_concurrency(app):
    with app.app_context():
        fixture = setup_fixtures()
        owner, donation = fixture["donor_user"], fixture["donation_id"]
        stale_id = uuid4()
        db.session.add(
            AgentExecution(
                id=stale_id,
                workflow_id=stale_id,
                donation_id=donation,
                initiating_user_id=owner,
                agent_name="orchestrator",
                action="workflow",
                status="RUNNING",
            )
        )
        db.session.commit()
    entered, resume = Event(), Event()

    def pause_then_allocate():
        entered.set()
        assert resume.wait(10), "Concurrent test timed out"
        return calls("rank_candidates", "allocate_donation", "allocate_donation")

    def trigger(client):
        with app.app_context():
            return run_donation_workflow(actor(owner), donation, client=client)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(trigger, ResponseClient(pause_then_allocate))
        try:
            assert entered.wait(10), "First workflow did not reach provider boundary"
            second = pool.submit(
                trigger, ResponseClient(lambda: calls("allocate_donation"))
            )
            try:
                second.result(timeout=5)
            except ConflictError:
                check(
                    True,
                    "Independent concurrent trigger rejected while active worker awaits provider",
                )
            else:
                check(False, "Concurrent workflow must be rejected")
        finally:
            resume.set()
        result = first.result(timeout=15)
    with app.app_context():
        rows = db.session.scalars(
            select(AgentExecution).where(AgentExecution.donation_id == donation)
        ).all()
        allocations = db.session.scalars(
            select(Allocation).where(Allocation.donation_id == donation)
        ).all()
        check(
            all(row.status != "RUNNING" for row in rows),
            "No abandoned or duplicate active rows remain",
        )
        check(
            db.session.get(AgentExecution, stale_id).error_category
            == "ABANDONED_EXECUTION",
            "Abandoned row recovered before the new worker ran",
        )
        check(
            result["status"] == "COMPLETED"
            and result["actions"].count("allocate_donation") == 1
            and len(allocations) == len({row.ngo_id for row in allocations}) == 3,
            "One allocation batch committed despite overlapping trigger and repeated write",
        )
        check(
            all(row.status == "PENDING" for row in allocations),
            "No conflicting lifecycle changes",
        )
        data = json.dumps([row.output_data for row in rows])
        check(
            not any(
                marker in data
                for marker in ("@foodbridge.example", "password", "api_key")
            ),
            "Execution records omit fixture account data and credentials",
        )


if __name__ == "__main__":
    raise SystemExit(main())
