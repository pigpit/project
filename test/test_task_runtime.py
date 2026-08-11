import asyncio
import json
import sqlite3
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent.business.task_runtime_repository import (
    SQLiteTaskRuntimeRepository,
    TaskOwner,
    TaskRuntimeError,
    canonical_json,
    content_hash,
    now_utc,
)
from agent.business.task_runtime_service import (
    RFQ_QUOTE_FOLLOWUP_PLAN,
    TaskRuntimeService,
    extract_instruction_changes,
)
from agent.customer_identity.repository import CustomerIdentityRepository
from agent.customer_identity.service import CustomerIdentityService
from agent.customer_identity.session_cookie import CSRF_COOKIE
from bus import MessageBus
from channels.customer_portal import CustomerPortalChannel
from channels.task_runtime_api import create_workspace_task_router
from channels.web import WebChannel
from session.conversation import ConversationService
from session.customer_conversation import CustomerConversationRepository


class TestPasswordHasher:
    def hash(self, password: str) -> str:
        return "test$" + password[::-1]

    def verify(self, encoded: str, password: str) -> bool:
        return encoded == self.hash(password)


def run(awaitable):
    return asyncio.run(awaitable)


def runtime(tmp_path: Path):
    repository = SQLiteTaskRuntimeRepository(tmp_path / "task-runtime.db")
    service = TaskRuntimeService(repository, artifact_root=tmp_path / "artifacts")
    return repository, service


def inquiry(*, sku: str = "SP-2001", destination: str = "Hamburg",
            quantity: int = 500) -> str:
    return (
        "RFQ quotation\n"
        "Product: Portable Bluetooth Speaker\n"
        f"SKU: {sku}\n"
        f"Quantity: {quantity} pcs\n"
        f"Destination Port: {destination}\n"
        "Incoterm: CIF\n"
        "Payment Terms: 30% deposit and 70% before shipment\n"
        "Currency: USD\n"
        "Company: Nordlicht Trading GmbH\n"
        "Email: buyer@example.com"
    )


def pending_action(task: dict, step_key: str) -> dict:
    return next(item for item in task["human_actions"]
                if item["step_key"] == step_key and item["status"] == "pending")


def current_step(task: dict, step_key: str) -> dict:
    return next(item for item in task["steps"] if item["step_key"] == step_key)


def test_customer_rfq_text_and_product_or_sku_fields_are_extracted():
    natural = extract_instruction_changes(
        "计划采购 1,000 条 USB-C to USB-C 数据线，希望采用 CIF Hamburg，30 天内交货。"
    )
    assert natural["quantity"] == 1000
    assert natural["product_description"] == "USB-C to USB-C 数据线"
    assert natural["destination"] == "Hamburg"
    assert natural["incoterm"] == "CIF"

    structured = extract_instruction_changes(
        "product_or_sku: 100W USB-C to USB-C 数据线，1 米，黑色编织外皮\n"
        "quantity: 1000 pcs\n"
        "destination: Hamburg, Germany\n"
        "payment_terms: 30% T/T deposit, 70% before shipment"
    )
    assert structured["product_description"] == "100W USB-C to USB-C 数据线"
    assert structured["quantity"] == 1000
    assert structured["destination"] == "Hamburg"
    assert structured["payment_terms"] == "30% T/T deposit, 70% before shipment"


def test_waiting_input_instruction_reruns_blocked_step(tmp_path: Path):
    repository, service = runtime(tmp_path)
    customer = TaskOwner("tenant-a", "customer", "account-a", "account-a")
    task = run(service.create_task(
        customer, str(uuid.uuid4()), "RFQ quotation with details to follow"))
    assert task["status"] == "waiting_input"
    assert task["current_step_key"] == "inquiry_structuring"
    original_action = pending_action(task, "inquiry_structuring")

    task = run(service.add_instruction(
        task["task_id"], customer,
        "product_or_sku: 100W USB-C to USB-C 数据线，1 米，黑色编织外皮\n"
        "quantity: 1000 pcs\n"
        "destination: Hamburg, Germany"))

    assert task["active_plan_version"] == 2
    assert current_step(task, "inquiry_structuring")["status"] == "completed"
    assert task["current_step_key"] != "inquiry_structuring"
    assert next(item for item in task["human_actions"]
                if item["action_id"] == original_action["action_id"])["status"] == "superseded"
    assert task["context"]["product_description"] == "100W USB-C to USB-C 数据线"
    repository.close()


def test_vertical_flow_uses_real_gates_and_customer_safe_projection(tmp_path: Path):
    repository, service = runtime(tmp_path)
    customer = TaskOwner("tenant-a", "customer", "account-a", "account-a")
    workspace = TaskOwner("tenant-a", "workspace", "operator-a")

    task = run(service.create_task(customer, str(uuid.uuid4()), inquiry()))

    assert task["status"] == "waiting_review"
    assert task["current_step_key"] == "internal_review"
    assert len(task["checkpoints"]) == 7
    assert current_step(task, "product_matching")["status"] == "completed"
    assert pending_action(task, "internal_review")["audience"] == "workspace"
    customer_view = service.customer_projection(task)
    serialized = json.dumps(customer_view, ensure_ascii=False)
    for forbidden_key in ("storage_path", "inventory", "output_hash", "context_json"):
        assert f'"{forbidden_key}":' not in serialized
    assert customer_view["artifacts"] == []
    assert all(action["step_key"] != "internal_review"
               for action in customer_view["human_actions"])

    task = run(service.resolve_action(
        task["task_id"], pending_action(task, "internal_review")["action_id"],
        workspace, "approve"))
    assert task["status"] == "waiting_review"
    assert task["current_step_key"] == "customer_confirmation"
    approved_view = service.customer_projection(task)
    assert len(approved_view["artifacts"]) == 1
    assert "storage_path" not in json.dumps(approved_view)

    task = run(service.resolve_action(
        task["task_id"], pending_action(task, "customer_confirmation")["action_id"],
        customer, "confirm"))
    assert task["status"] == "completed"
    assert current_step(task, "follow_up")["output"]["automatic_send"] is False
    assert repository.list_tasks(workspace)[0]["task_id"] == task["task_id"]
    with pytest.raises(TaskRuntimeError) as denied:
        repository.get_task(task["task_id"], TaskOwner(
            "tenant-a", "customer", "account-b", "account-b"))
    assert denied.value.status_code == 404
    repository.close()


def test_replanning_reuses_valid_checkpoints_and_revokes_stale_quote(tmp_path: Path):
    repository, service = runtime(tmp_path)
    customer = TaskOwner("tenant-a", "customer", "account-a", "account-a")
    workspace = TaskOwner("tenant-a", "workspace", "operator-a")
    task = run(service.create_task(customer, str(uuid.uuid4()), inquiry()))
    original_product_checkpoint = current_step(task, "product_matching")["checkpoint_id"]
    original_inventory_checkpoint = current_step(task, "inventory_check")["checkpoint_id"]

    task = run(service.resolve_action(
        task["task_id"], pending_action(task, "internal_review")["action_id"],
        workspace, "approve"))
    old_artifact = next(item for item in task["artifacts"] if item["approved"])

    task = run(service.add_instruction(
        task["task_id"], workspace, "目的地改为 Rotterdam",
        changes={"destination": "Rotterdam"}))
    assert task["active_plan_version"] == 2
    assert task["status"] == "waiting_review"
    assert task["current_step_key"] == "internal_review"
    assert task["plan"]["diff"]["reused"] == [
        "inquiry_structuring", "missing_information", "product_matching", "inventory_check"]
    assert task["plan"]["diff"]["rerun"] == [
        "commercial_terms", "quote_calculating", "quote_drafting", "internal_review",
        "customer_confirmation", "follow_up"]
    assert current_step(task, "product_matching")["checkpoint_id"] == original_product_checkpoint
    assert current_step(task, "inventory_check")["checkpoint_id"] == original_inventory_checkpoint
    stale = next(item for item in task["artifacts"] if item["artifact_id"] == old_artifact["artifact_id"])
    assert stale["approved"] is False
    assert stale["visibility"] == "internal"
    assert old_artifact["artifact_id"] not in {
        item["artifact_id"] for item in service.customer_projection(task)["artifacts"]}

    task = run(service.resolve_action(
        task["task_id"], pending_action(task, "internal_review")["action_id"],
        workspace, "approve"))
    customer_action_id = pending_action(task, "customer_confirmation")["action_id"]
    task = run(service.add_instruction(
        task["task_id"], workspace, "联系人改为 purchasing@example.com",
        changes={"contact": "purchasing@example.com"}))
    assert task["active_plan_version"] == 3
    assert task["status"] == "waiting_review"
    assert task["current_step_key"] == "customer_confirmation"
    assert task["plan"]["diff"]["rerun"] == ["follow_up"]
    assert pending_action(task, "customer_confirmation")["action_id"] == customer_action_id

    task = run(service.add_instruction(
        task["task_id"], workspace, "SKU 改为 BL-1001",
        changes={"sku": "BL-1001"}))
    assert task["active_plan_version"] == 4
    assert task["plan"]["diff"]["reused"] == [
        "inquiry_structuring", "missing_information"]
    assert task["plan"]["diff"]["rerun"][0] == "product_matching"
    assert current_step(task, "product_matching")["checkpoint_id"] != original_product_checkpoint
    assert task["status"] == "waiting_review"
    assert task["current_step_key"] == "internal_review"
    repository.close()


def test_state_machine_idempotency_pause_retry_and_cancel(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    conversation_id = str(uuid.uuid4())
    task = run(service.create_task(
        owner, conversation_id, inquiry(), run=False, idempotency_key="create-1"))
    duplicate = run(service.create_task(
        owner, conversation_id, inquiry(), run=False, idempotency_key="create-1"))
    assert duplicate["task_id"] == task["task_id"]
    assert [event.type for event in repository.events(task["task_id"])].count("task.created") == 1

    with pytest.raises(TaskRuntimeError) as invalid_resume:
        run(service.command(task["task_id"], "resume", owner, task["etag"],
                            idempotency_key="resume-invalid"))
    assert invalid_resume.value.code == "task_not_resumable"

    paused = run(service.command(task["task_id"], "pause", owner, task["etag"],
                                 idempotency_key="pause-1"))
    assert paused["status"] == "paused"
    duplicate_pause = run(service.command(
        task["task_id"], "pause", owner, task["etag"], idempotency_key="pause-1"))
    assert duplicate_pause["status"] == "paused"
    assert [event.type for event in repository.events(task["task_id"])].count("task.paused") == 1

    resumed = run(service.command(
        task["task_id"], "resume", owner, paused["etag"], idempotency_key="resume-1"))
    assert resumed["status"] == "waiting_review"
    with pytest.raises(TaskRuntimeError) as waiting_pause:
        run(service.command(resumed["task_id"], "pause", owner, resumed["etag"],
                            idempotency_key="pause-waiting"))
    assert waiting_pause.value.code == "task_not_pausable"

    checkpoint_ids = {item["checkpoint_id"] for item in resumed["checkpoints"]}
    cancelled = run(service.command(
        resumed["task_id"], "cancel", owner, resumed["etag"],
        idempotency_key="cancel-1"))
    assert cancelled["status"] == "cancelled"
    assert checkpoint_ids == {item["checkpoint_id"] for item in cancelled["checkpoints"]}
    assert all(item["valid"] for item in cancelled["checkpoints"])
    repository.close()


def test_illegal_transition_and_unknown_idempotency_outcome_fail_closed(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    task = run(service.create_task(
        owner, str(uuid.uuid4()), inquiry(), run=False,
        idempotency_key="create-transition-guard"))

    with pytest.raises(TaskRuntimeError) as illegal:
        repository._assert_transition("queued", "completed")
    assert illegal.value.code == "task_transition_invalid"

    scope = service._scope(owner, "command:pause", task["task_id"])
    payload = {"command": "pause", "etag": task["etag"]}
    with repository.tx(immediate=True) as db:
        db.execute(
            "INSERT INTO task_idempotency VALUES(?,?,?,?,?)",
            (scope, "pause-outcome-unknown", content_hash(payload),
             canonical_json({"__task_runtime_pending__": True}), now_utc()),
        )

    with pytest.raises(TaskRuntimeError) as unknown:
        run(service.command(
            task["task_id"], "pause", owner, task["etag"],
            idempotency_key="pause-outcome-unknown"))
    assert unknown.value.code == "task_idempotency_outcome_unknown"
    assert repository.get_task(task["task_id"], owner)["status"] == "queued"
    repository.close()


def test_pause_requested_during_running_step_stops_at_safe_checkpoint(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    task = run(service.create_task(owner, str(uuid.uuid4()), inquiry(), run=False))

    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        original = service._execute_step

        async def controlled(claim):
            started.set()
            await release.wait()
            return repository.complete_step(claim, service.worker_id, {"safe_boundary": True})

        service._execute_step = controlled
        runner = asyncio.create_task(service.run_ready(task_id=task["task_id"], max_steps=1))
        await started.wait()
        running = repository.get_task(task["task_id"], owner)
        assert running["status"] == "running"
        requested = await service.command(
            task["task_id"], "pause", owner, running["etag"],
            idempotency_key="pause-during-running")
        assert requested["status"] == "pause_requested"
        release.set()
        await runner
        service._execute_step = original

    run(scenario())
    paused = repository.get_task(task["task_id"], owner)
    assert paused["status"] == "paused"
    first = current_step(paused, "inquiry_structuring")
    assert first["status"] == "completed"
    assert first["checkpoint_id"]
    repository.close()


def test_retry_limit_transitions_to_failed(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    task = run(service.create_task(owner, str(uuid.uuid4()), inquiry(), run=False))

    async def always_fail(_claim):
        raise RuntimeError("deterministic failure")

    service._execute_step = always_fail
    outcomes = run(service.run_ready(task_id=task["task_id"], max_steps=10))
    failed = repository.get_task(task["task_id"], owner)
    assert failed["status"] == "failed"
    assert current_step(failed, "inquiry_structuring")["attempt_count"] == 3
    assert [item["status"] for item in outcomes] == ["retry_wait", "retry_wait", "failed"]
    repository.close()


def test_stale_lease_is_recovered_after_repository_restart(tmp_path: Path):
    database = tmp_path / "restart.db"
    repository = SQLiteTaskRuntimeRepository(database)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    task = repository.create_task(
        owner, str(uuid.uuid4()), "Restart recovery", {}, RFQ_QUOTE_FOLLOWUP_PLAN)
    first = repository.claim_step("worker-a", lease_seconds=60, task_id=task["task_id"])
    assert first is not None
    with repository.tx(immediate=True) as db:
        db.execute("UPDATE task_step SET lease_until='2000-01-01T00:00:00Z' WHERE step_id=?",
                   (first.step_id,))
    repository.close()

    recovered = SQLiteTaskRuntimeRepository(database)
    second = recovered.claim_step("worker-b", lease_seconds=60, task_id=task["task_id"])
    assert second is not None
    assert second.attempt_no == 2
    attempts = recovered.connection.execute(
        "SELECT attempt_no,status,error_code FROM task_step_attempt WHERE step_id=? ORDER BY attempt_no",
        (first.step_id,)).fetchall()
    assert [(row["attempt_no"], row["status"]) for row in attempts] == [
        (1, "lease_expired"), (2, "running")]
    assert attempts[0]["error_code"] == "task_step_lease_expired"
    recovered.close()


def test_targeted_run_does_not_execute_another_ready_task(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    first = run(service.create_task(owner, str(uuid.uuid4()), inquiry(), run=False))
    second = run(service.create_task(owner, str(uuid.uuid4()), inquiry(), run=False))

    outcomes = run(service.run_ready(task_id=first["task_id"], max_steps=1))

    assert outcomes[0]["task_id"] == first["task_id"]
    assert current_step(repository.get_task(first["task_id"]), "inquiry_structuring")["status"] == "completed"
    untouched = repository.get_task(second["task_id"])
    assert all(step["status"] == "pending" for step in untouched["steps"])
    repository.close()


def test_workspace_rest_idempotency_events_and_artifact_hash(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    app = FastAPI()
    app.include_router(create_workspace_task_router(service, owner))
    client = TestClient(app)
    payload = {"conversation_id": str(uuid.uuid4()), "content": inquiry(), "changes": {}}

    assert client.post("/api/tasks", json=payload).status_code == 400
    created = client.post("/api/tasks", json=payload, headers={"Idempotency-Key": "create-api-1"})
    assert created.status_code == 201
    duplicate = client.post("/api/tasks", json=payload, headers={"Idempotency-Key": "create-api-1"})
    assert duplicate.status_code == 201
    assert duplicate.json()["task_id"] == created.json()["task_id"]
    conflict_payload = {**payload, "content": inquiry(destination="Rotterdam")}
    conflict = client.post("/api/tasks", json=conflict_payload,
                           headers={"Idempotency-Key": "create-api-1"})
    assert conflict.status_code == 409
    assert conflict.json()["detail"] == "task_idempotency_conflict"

    task_id = created.json()["task_id"]
    events = client.get(f"/api/tasks/{task_id}/events?after_sequence=1").json()["items"]
    assert events and all(item["sequence"] > 1 for item in events)
    artifact = created.json()["artifacts"][0]
    download = client.get(f"/api/tasks/{task_id}/artifacts/{artifact['artifact_id']}")
    assert download.status_code == 200
    Path(artifact["storage_path"]).write_text("tampered", encoding="utf-8")
    tampered = client.get(f"/api/tasks/{task_id}/artifacts/{artifact['artifact_id']}")
    assert tampered.status_code == 409
    assert tampered.json()["detail"] == "task_artifact_hash_mismatch"
    repository.close()


def build_customer_channel(tmp_path: Path, service: TaskRuntimeService):
    identity_connection = sqlite3.connect(":memory:", check_same_thread=False)
    data_connection = sqlite3.connect(":memory:", check_same_thread=False)
    identity = CustomerIdentityService(
        CustomerIdentityRepository(identity_connection), TestPasswordHasher(),
        registration_enabled=True, tenant_id="tenant-a")
    conversations = CustomerConversationRepository(
        data_connection, cursor_secret=b"task-runtime-cursor-secret-long-enough")
    channel = CustomerPortalChannel(
        MessageBus(), host="127.0.0.1", port=8766,
        identity_service=identity, conversation_repository=conversations,
        task_runtime_service=service)
    return channel


def register_login(client: TestClient, email: str):
    client.get("/api/customer/auth/session")
    csrf = client.cookies.get(CSRF_COOKIE)
    payload = {"email": email, "password": "correct horse battery", "locale": "en"}
    assert client.post("/api/customer/auth/register", json=payload,
                       headers={"X-CSRF-Token": csrf}).status_code == 201
    assert client.post("/api/customer/auth/login", json=payload,
                       headers={"X-CSRF-Token": csrf}).status_code == 200
    return client.cookies.get(CSRF_COOKIE)


def test_customer_api_filters_accounts_and_validates_conversation_binding(tmp_path: Path):
    repository, service = runtime(tmp_path)
    channel = build_customer_channel(tmp_path, service)
    app = channel.create_app()
    with TestClient(app) as customer_a:
        csrf_a = register_login(customer_a, "a@example.com")
        conversation = customer_a.post(
            "/api/customer/conversations", json={"title": "A RFQ"},
            headers={"X-CSRF-Token": csrf_a}).json()
        created = customer_a.post(
            "/api/customer/tasks", json={
                "conversation_id": conversation["conversation_id"],
                "content": inquiry(), "changes": {}},
            headers={"X-CSRF-Token": csrf_a, "Idempotency-Key": "customer-create-a"})
        assert created.status_code == 201
        task = created.json()
        serialized = json.dumps(task, ensure_ascii=False)
        for forbidden_key in ("storage_path", "inventory", "output", "checkpoints", "instructions"):
            assert f'"{forbidden_key}":' not in serialized
        task_id = task["task_id"]
        internal = repository.get_task(task_id, TaskOwner("tenant-a", "workspace", "operator-a"))
        internal = run(service.resolve_action(
            task_id, pending_action(internal, "internal_review")["action_id"],
            TaskOwner("tenant-a", "workspace", "operator-a"), "approve"))
        approved = customer_a.get(f"/api/customer/tasks/{task_id}").json()
        artifact_id = approved["artifacts"][0]["artifact_id"]
        assert customer_a.get(
            f"/api/customer/tasks/{task_id}/artifacts/{artifact_id}").status_code == 200

    with TestClient(app) as customer_b:
        csrf_b = register_login(customer_b, "b@example.com")
        assert customer_b.get(f"/api/customer/tasks/{task_id}").status_code == 404
        assert customer_b.get(
            f"/api/customer/tasks/{task_id}/artifacts/{artifact_id}").status_code == 404
        forged = customer_b.post(
            "/api/customer/tasks", json={
                "conversation_id": conversation["conversation_id"],
                "content": inquiry(), "changes": {}},
            headers={"X-CSRF-Token": csrf_b, "Idempotency-Key": "customer-forged"})
        assert forged.status_code == 404
        assert forged.json()["detail"] == "customer_resource_not_found"

    workspace = TaskOwner("tenant-a", "workspace", "operator-a")
    assert task_id in {item["task_id"] for item in repository.list_tasks(workspace)}
    assert repository.list_tasks(TaskOwner("tenant-b", "workspace", "operator-b")) == []
    repository.close()


def test_task_bound_websocket_message_bypasses_legacy_agent(tmp_path: Path):
    repository, service = runtime(tmp_path)
    owner = TaskOwner("tenant-a", "workspace", "operator-a")
    conversations = ConversationService(tmp_path / "sessions")
    conversation = conversations.create("Task chat")
    channel = WebChannel(
        MessageBus(), conversation_service=conversations,
        task_runtime_service=service, workspace_task_owner=owner,
        channel_name="workspace_web", root_page="workspace")
    channel._app = FastAPI()
    channel._register_routes()

    with TestClient(channel._app).websocket_connect("/ws") as websocket:
        websocket.send_json({"type":"conversation.bind","protocol_version":2,
                             "conversation_id":conversation.conversation_id})
        initial = [websocket.receive_json() for _ in range(3)]
        assert [item["type"] for item in initial] == [
            "conversation.bound", "workflow.snapshot", "task.snapshot"]
        websocket.send_json({
            "type":"chat.message", "protocol_version":2,
            "conversation_id":conversation.conversation_id,
            "request_id":str(uuid.uuid4()), "language":"en", "content":inquiry(),
        })
        received = []
        for _ in range(40):
            item = websocket.receive_json()
            received.append(item)
            if item.get("type") == "assistant.message":
                break
        assert any(item.get("type") == "task.snapshot" for item in received)
        assert received[-1]["type"] == "assistant.message"
        assert "trade task has been created" in received[-1]["content"].lower()

    assert channel.bus.inbound_queue.empty()
    messages, total = conversations.messages(conversation.conversation_id)
    assert total == 2
    assert [item["role"] for item in messages] == ["user", "assistant"]
    assert len(repository.list_tasks(owner, conversation.conversation_id)) == 1
    repository.close()


def test_mysql_migration_and_adapter_contract_are_present():
    migration = Path("agent/business/migrations/007_task_runtime.mysql.sql").read_text("utf-8")
    for table in (
        "task_instance", "task_plan_revision", "task_step", "task_step_attempt",
        "task_checkpoint", "task_instruction", "task_human_action", "task_artifact",
        "task_event", "task_resume_outbox", "task_idempotency"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
    adapter = Path("agent/business/mysql_task_runtime_repository.py").read_text("utf-8")
    assert "task_runtime_mysql_migration_incomplete" in adapter
    assert "REQUIRED_COLUMNS" in adapter
