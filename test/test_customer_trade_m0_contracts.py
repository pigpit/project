from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import json

import pytest
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from agent.business.trade_case_contracts import (
    ActorRole,
    ContractStatus,
    CUSTOMER_CASE_FIELDS,
    CUSTOMER_CONTRACT_FIELDS,
    CUSTOMER_DELIVERY_FIELDS,
    CUSTOMER_QUOTE_FIELDS,
    DeliveryStatus,
    IdempotencyReceipt,
    InquiryStatus,
    INTERNAL_ONLY_FIELDS,
    ProcessNodeStatus,
    QuoteStatus,
    TRADE_API_ROUTE_CONTRACT,
    TRADE_CASE_CONTRACT_VERSION,
    TRADE_ERROR_HTTP_STATUS,
    TRANSITION_RULES,
    TradeActor,
    TradeCaseState,
    TradeContractError,
    TradeErrorCode,
    TransitionAction,
    TransitionContext,
    apply_transition,
    canonical_sha256,
    check_idempotency,
    contract_etag,
    customer_projection,
    quote_etag,
)


SCHEMA_ROOT = Path(__file__).parents[1] / "doc" / "schema"
HASH_A = "a" * 64
HASH_B = "b" * 64
NOW = "2026-07-28T08:00:00Z"


def _field(value, status="human_confirmed"):
    return {"value": value, "status": status, "evidence": "customer form"}


def _valid_trade_case():
    return {
        "schema_version": TRADE_CASE_CONTRACT_VERSION,
        "trade_case_id": "case-1",
        "tenant_id": "tenant-1",
        "customer_account_id": "customer-1",
        "reference": "INQ-2026-0001",
        "inquiry": {
            "inquiry_version": 1,
            "status": "draft",
            "locale": "en",
            "customer": {
                "contact_name": _field("Alice"),
                "company": _field("Buyer Ltd"),
                "email": _field("alice@example.com"),
                "country": _field("DE"),
            },
            "items": [{
                "product": _field("Widget"),
                "specification": _field("Blue"),
                "quantity": _field("100"),
                "unit": _field("pcs"),
            }],
            "missing_fields": [],
            "pending_confirmations": [],
        },
        "quote_status": "not_started",
        "contract_status": "not_started",
        "delivery_status": "not_queued",
        "current_node": "inquiry_received",
        "node_status": "waiting_customer",
        "created_at": NOW,
        "updated_at": NOW,
        "version": 1,
    }


def _valid_contract_snapshot():
    return {
        "schema_version": TRADE_CASE_CONTRACT_VERSION,
        "contract_id": "contract-1",
        "contract_number": "NC-2026-0001",
        "contract_version": 1,
        "locale": "en",
        "source_quote": {
            "quote_id": "quote-1", "quote_version": 1,
            "content_hash": HASH_A, "calculation_hash": HASH_B,
            "accepted_decision_id": "decision-1",
        },
        "seller": {"legal_name": "Seller Ltd", "address": "Shanghai", "country": "CN"},
        "buyer": {
            "legal_name": "Buyer Ltd", "address": "Berlin", "country": "DE",
            "contact_email": "alice@example.com",
        },
        "items": [{
            "line_number": 1, "sku": "SKU-1", "description": "Widget",
            "specification": "Blue", "quantity": "100", "unit": "pcs",
            "unit_price": "1.25", "line_total": "125.00",
        }],
        "currency": "USD", "subtotal": "125.00", "discount": "0.00",
        "freight": "20.00", "total": "145.00", "incoterm": "CIF",
        "named_place": "Hamburg", "delivery_terms": "30 days",
        "payment_terms": "30% deposit, 70% before shipment",
        "template_version": "sales-contract.v1", "snapshot_hash": HASH_A,
        "artifacts": [{
            "artifact_id": "artifact-1", "contract_version": 1,
            "kind": "pdf_preview", "filename": "NC-2026-0001.pdf",
            "mime_type": "application/pdf", "size_bytes": 1024, "page_count": 2,
            "artifact_sha256": HASH_B, "renderer_version": "renderer.v1", "created_at": NOW,
        }],
        "created_at": NOW,
    }


def _valid_customer_projection():
    return {
        "schema_version": TRADE_CASE_CONTRACT_VERSION,
        "trade_case_id": "case-1", "reference": "INQ-2026-0001",
        "inquiry_summary": "100 blue widgets", "current_node": "waiting_customer_quote_decision",
        "node_status": "waiting_customer", "waiting_on": "customer", "waiting_since": NOW,
        "updated_at": NOW,
        "quote": {
            "quote_id": "quote-1", "quote_version": 1, "content_hash": HASH_A,
            "calculation_hash": HASH_B, "currency": "USD",
            "items": [{
                "sku": "SKU-1", "description": "Widget", "quantity": "100",
                "unit": "pcs", "unit_price": "1.25", "line_total": "125.00",
            }],
            "subtotal": "125.00", "discount": "0.00", "freight": "20.00",
            "total": "145.00", "valid_until": "2026-08-12", "published_at": NOW,
            "customer_decision": "pending",
        },
        "contract": None,
        "delivery": None,
        "events": [{
            "sequence": 1, "node": "waiting_customer_quote_decision",
            "node_status": "waiting_customer", "occurred_at": NOW,
            "message_key": "quote.ready",
        }],
    }


def _schema_payloads():
    return {
        "trade_case_v1.schema.json": _valid_trade_case(),
        "quote_approval_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "quote_id": "quote-1",
            "quote_version": 1, "content_hash": HASH_A, "calculation_hash": HASH_B,
            "etag": quote_etag("quote-1", 1, HASH_A, HASH_B), "action": "approve",
        },
        "customer_quote_decision_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "quote_id": "quote-1",
            "quote_version": 1, "content_hash": HASH_A, "calculation_hash": HASH_B,
            "action": "accept",
        },
        "trade_process_event_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "event_id": "event-1",
            "trade_case_id": "case-1", "tenant_id": "tenant-1",
            "customer_account_id": "customer-1", "sequence": 1,
            "event_type": "trade.inquiry.submitted", "node": "requirements_reviewing",
            "node_status": "queued", "occurred_at": NOW,
            "public_data": {"message_key": "inquiry.received"},
        },
        "customer_trade_projection_v1.schema.json": _valid_customer_projection(),
        "contract_snapshot_v1.schema.json": _valid_contract_snapshot(),
        "contract_approval_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "contract_id": "contract-1",
            "contract_version": 1, "artifact_id": "artifact-1",
            "artifact_sha256": HASH_B,
            "etag": contract_etag("contract-1", 1, HASH_B), "action": "approve",
        },
        "contract_email_command_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "contract_id": "contract-1",
            "contract_version": 1, "contract_approval_id": "approval-1",
            "artifact_id": "artifact-1", "artifact_sha256": HASH_B,
            "recipient_verification_id": "verified-email-1", "recipient_email": "alice@example.com",
            "outbound_account_id": "mailbox-1", "subject_template_version": "contract-email.v1",
        },
        "signature_receipt_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "contract_id": "contract-1",
            "contract_version": 1, "issued_artifact_sha256": HASH_B,
            "signed_artifact_id": "signed-1", "signed_artifact_sha256": HASH_A,
            "source": "customer_upload", "received_at": NOW,
        },
        "signature_decision_v1.schema.json": {
            "schema_version": TRADE_CASE_CONTRACT_VERSION, "contract_id": "contract-1",
            "contract_version": 1, "signed_artifact_id": "signed-1",
            "signed_artifact_sha256": HASH_A, "action": "confirm_signature",
        },
    }


def _load_schema(name: str):
    return json.loads((SCHEMA_ROOT / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("schema_name,payload", _schema_payloads().items())
def test_all_v1_schemas_are_valid_and_accept_representative_payloads(schema_name, payload):
    schema = _load_schema(schema_name)
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)
    assert schema["additionalProperties"] is False


def test_schemas_fail_closed_for_unknown_fields_invalid_hash_money_and_email():
    payload = _valid_trade_case()
    payload["storage_path"] = "C:/private/contract.pdf"
    with pytest.raises(ValidationError):
        Draft202012Validator(_load_schema("trade_case_v1.schema.json")).validate(payload)

    contract = _valid_contract_snapshot()
    contract["total"] = 145.0
    with pytest.raises(ValidationError):
        Draft202012Validator(_load_schema("contract_snapshot_v1.schema.json")).validate(contract)

    email = _schema_payloads()["contract_email_command_v1.schema.json"]
    email["artifact_sha256"] = "not-a-hash"
    with pytest.raises(ValidationError):
        Draft202012Validator(_load_schema("contract_email_command_v1.schema.json")).validate(email)

    email = _schema_payloads()["contract_email_command_v1.schema.json"]
    email["recipient_email"] = "not-an-email"
    with pytest.raises(ValidationError):
        Draft202012Validator(
            _load_schema("contract_email_command_v1.schema.json"),
            format_checker=FormatChecker(),
        ).validate(email)


def test_contract_vocabulary_is_exact_and_errors_have_stable_http_statuses():
    assert TRADE_CASE_CONTRACT_VERSION == "trade-case.v1"
    assert {item.value for item in InquiryStatus} == {
        "draft", "ai_processing", "customer_action_required", "ready_for_quote", "cancelled"
    }
    assert {item.value for item in ProcessNodeStatus} == {
        "queued", "running", "waiting_customer", "waiting_staff", "completed", "failed", "cancelled"
    }
    assert set(TRADE_ERROR_HTTP_STATUS) == set(TradeErrorCode)
    assert TRADE_ERROR_HTTP_STATUS[TradeErrorCode.CASE_NOT_FOUND] == 404
    assert TRADE_ERROR_HTTP_STATUS[TradeErrorCode.VERSION_CONFLICT] == 412


def _context(**changes):
    return replace(TransitionContext(
        tenant_id="tenant-1", customer_account_id="customer-1",
        quote_approval_recorded=True, contract_approval_recorded=True,
        recipient_verified=True,
    ), **changes)


def _actor(role: ActorRole, **changes):
    return replace(TradeActor(
        actor_id=f"actor-{role.value}", tenant_id="tenant-1",
        customer_account_id="customer-1" if role == ActorRole.CUSTOMER else None,
        roles=frozenset({role}),
    ), **changes)


@pytest.mark.parametrize("rule", TRANSITION_RULES)
def test_every_declared_transition_is_authorized_only_by_its_declared_roles(rule):
    state = replace(TradeCaseState(), **dict(rule.conditions))
    role = sorted(rule.allowed_roles, key=lambda item: item.value)[0]
    result = apply_transition(state, rule.action, _actor(role), _context())
    for field_name, expected in rule.updates:
        assert getattr(result, field_name) == expected


@pytest.mark.parametrize("action", list(TransitionAction))
def test_every_undeclared_transition_from_new_case_fails(action):
    state = TradeCaseState()
    if any(rule.action == action and all(getattr(state, name) == value for name, value in rule.conditions)
           for rule in TRANSITION_RULES):
        return
    with pytest.raises(TradeContractError) as exc:
        apply_transition(state, action, _actor(ActorRole.SYSTEM_WORKER), _context())
    assert exc.value.code == TradeErrorCode.INVALID_TRANSITION


def test_pending_confirmation_blocks_quote_review_and_waiting_never_auto_approves():
    draft = replace(TradeCaseState(), inquiry=InquiryStatus.READY_FOR_QUOTE,
                    quote=QuoteStatus.INTERNAL_DRAFT)
    with pytest.raises(TradeContractError) as exc:
        apply_transition(draft, TransitionAction.SUBMIT_QUOTE_REVIEW,
                         _actor(ActorRole.SYSTEM_WORKER),
                         _context(pending_confirmations=("items[0].quantity",)))
    assert exc.value.code == TradeErrorCode.QUOTE_FIELDS_PENDING_CONFIRMATION

    waiting = replace(draft, quote=QuoteStatus.PENDING_APPROVAL,
                      process_status=ProcessNodeStatus.WAITING_STAFF)
    reminded = apply_transition(waiting, TransitionAction.RECORD_QUOTE_REMINDER,
                                _actor(ActorRole.TRADE_REVIEWER), _context())
    breached = apply_transition(reminded, TransitionAction.RECORD_QUOTE_SLA_BREACH,
                                _actor(ActorRole.SYSTEM_WORKER), _context())
    assert breached.quote == QuoteStatus.PENDING_APPROVAL
    assert breached.process_status == ProcessNodeStatus.WAITING_STAFF


@pytest.mark.parametrize("changes,code", [
    ({"quote_version_matches": False}, TradeErrorCode.QUOTE_NOT_CURRENT),
    ({"quote_hashes_match": False}, TradeErrorCode.QUOTE_HASH_MISMATCH),
    ({"quote_snapshot_fresh": False}, TradeErrorCode.QUOTE_SNAPSHOT_STALE),
])
def test_quote_approval_rejects_stale_version_hash_or_business_snapshot(changes, code):
    state = replace(TradeCaseState(), quote=QuoteStatus.PENDING_APPROVAL)
    with pytest.raises(TradeContractError) as exc:
        apply_transition(state, TransitionAction.APPROVE_QUOTE,
                         _actor(ActorRole.TRADE_REVIEWER), _context(**changes))
    assert exc.value.code == code


def test_quote_approval_and_worker_publication_are_separate_gates():
    state = replace(TradeCaseState(), quote=QuoteStatus.PENDING_APPROVAL)
    approved = apply_transition(state, TransitionAction.APPROVE_QUOTE,
                                _actor(ActorRole.TRADE_REVIEWER), _context())
    assert approved.quote == QuoteStatus.APPROVED_PENDING_PUBLICATION
    with pytest.raises(TradeContractError) as duplicate:
        apply_transition(approved, TransitionAction.APPROVE_QUOTE,
                         _actor(ActorRole.TRADE_REVIEWER), _context())
    assert duplicate.value.code == TradeErrorCode.INVALID_TRANSITION
    with pytest.raises(TradeContractError) as exc:
        apply_transition(approved, TransitionAction.PUBLISH_QUOTE,
                         _actor(ActorRole.SYSTEM_WORKER),
                         _context(quote_approval_recorded=False))
    assert exc.value.code == TradeErrorCode.QUOTE_NOT_APPROVED
    published = apply_transition(approved, TransitionAction.PUBLISH_QUOTE,
                                 _actor(ActorRole.SYSTEM_WORKER), _context())
    assert published.quote == QuoteStatus.PUBLISHED


def test_customer_binding_scope_role_and_ai_fail_closed():
    published = replace(TradeCaseState(), quote=QuoteStatus.PUBLISHED)
    with pytest.raises(TradeContractError) as exc:
        apply_transition(published, TransitionAction.CUSTOMER_ACCEPT_QUOTE,
                         _actor(ActorRole.CUSTOMER),
                         _context(customer_quote_binding_matches=False))
    assert exc.value.code == TradeErrorCode.CUSTOMER_QUOTE_BINDING_MISMATCH

    wrong_customer = _actor(ActorRole.CUSTOMER, customer_account_id="customer-2")
    with pytest.raises(TradeContractError) as exc:
        apply_transition(published, TransitionAction.CUSTOMER_ACCEPT_QUOTE,
                         wrong_customer, _context())
    assert exc.value.code == TradeErrorCode.CASE_NOT_FOUND

    pending = replace(TradeCaseState(), quote=QuoteStatus.PENDING_APPROVAL)
    wrong_tenant_reviewer = _actor(ActorRole.TRADE_REVIEWER, tenant_id="tenant-2")
    with pytest.raises(TradeContractError) as exc:
        apply_transition(pending, TransitionAction.APPROVE_QUOTE,
                         wrong_tenant_reviewer, _context())
    assert exc.value.code == TradeErrorCode.CASE_NOT_FOUND

    with pytest.raises(TradeContractError) as exc:
        apply_transition(pending, TransitionAction.APPROVE_QUOTE,
                         _actor(ActorRole.TRADE_VIEWER), _context())
    assert exc.value.code == TradeErrorCode.FORBIDDEN

    ai = _actor(ActorRole.TRADE_REVIEWER, is_ai=True)
    with pytest.raises(TradeContractError) as exc:
        apply_transition(pending, TransitionAction.APPROVE_QUOTE, ai, _context())
    assert exc.value.code == TradeErrorCode.FORBIDDEN


def test_one_account_may_hold_both_distinct_approval_roles():
    actor = TradeActor("dual-reviewer", "tenant-1",
                       frozenset({ActorRole.TRADE_REVIEWER, ActorRole.CONTRACT_APPROVER}))
    quote = apply_transition(replace(TradeCaseState(), quote=QuoteStatus.PENDING_APPROVAL),
                             TransitionAction.APPROVE_QUOTE, actor, _context())
    contract = apply_transition(replace(TradeCaseState(), contract=ContractStatus.PENDING_APPROVAL),
                                TransitionAction.APPROVE_CONTRACT, actor, _context())
    assert quote.quote == QuoteStatus.APPROVED_PENDING_PUBLICATION
    assert contract.contract == ContractStatus.APPROVED_WAITING_EMAIL


def test_contract_approval_and_email_queue_are_separate_hash_bound_actions():
    pending = replace(TradeCaseState(), contract=ContractStatus.PENDING_APPROVAL)
    approved = apply_transition(pending, TransitionAction.APPROVE_CONTRACT,
                                _actor(ActorRole.CONTRACT_APPROVER), _context())
    assert approved.contract == ContractStatus.APPROVED_WAITING_EMAIL
    assert approved.delivery == DeliveryStatus.NOT_QUEUED

    for context_changes, code in [
        ({"contract_approval_recorded": False}, TradeErrorCode.CONTRACT_NOT_APPROVED),
        ({"contract_version_matches": False}, TradeErrorCode.CONTRACT_NOT_CURRENT),
        ({"artifact_hash_matches": False}, TradeErrorCode.CONTRACT_ARTIFACT_MISMATCH),
        ({"recipient_verified": False}, TradeErrorCode.RECIPIENT_NOT_VERIFIED),
    ]:
        with pytest.raises(TradeContractError) as exc:
            apply_transition(approved, TransitionAction.QUEUE_CONTRACT_EMAIL,
                             _actor(ActorRole.CONTRACT_APPROVER), _context(**context_changes))
        assert exc.value.code == code
    queued = apply_transition(approved, TransitionAction.QUEUE_CONTRACT_EMAIL,
                              _actor(ActorRole.CONTRACT_APPROVER), _context())
    assert queued.delivery == DeliveryStatus.PENDING


def test_outcome_unknown_never_auto_retries_or_becomes_accepted():
    unknown = replace(TradeCaseState(), delivery=DeliveryStatus.OUTCOME_UNKNOWN)
    for action in (TransitionAction.CLAIM_CONTRACT_EMAIL, TransitionAction.RECORD_EMAIL_RETRY):
        with pytest.raises(TradeContractError) as exc:
            apply_transition(unknown, action, _actor(ActorRole.SYSTEM_WORKER), _context())
        assert exc.value.code == TradeErrorCode.DELIVERY_OUTCOME_UNKNOWN
    with pytest.raises(TradeContractError):
        apply_transition(unknown, TransitionAction.RECORD_SMTP_ACCEPTED,
                         _actor(ActorRole.SYSTEM_WORKER), _context())


def test_smtp_acceptance_signature_receipt_confirmation_and_effective_are_distinct():
    sending = replace(TradeCaseState(), contract=ContractStatus.APPROVED_WAITING_EMAIL,
                      delivery=DeliveryStatus.SENDING)
    issued = apply_transition(sending, TransitionAction.RECORD_SMTP_ACCEPTED,
                              _actor(ActorRole.SYSTEM_WORKER), _context())
    assert issued.delivery == DeliveryStatus.ACCEPTED
    assert issued.contract == ContractStatus.ISSUED_UNSIGNED

    received = apply_transition(issued, TransitionAction.RECEIVE_SIGNED_COPY,
                                _actor(ActorRole.CUSTOMER), _context())
    assert received.contract == ContractStatus.SIGNED_COPY_RECEIVED
    confirmed = apply_transition(received, TransitionAction.CONFIRM_SIGNATURE,
                                 _actor(ActorRole.CONTRACT_APPROVER), _context())
    assert confirmed.contract == ContractStatus.SIGNATURE_CONFIRMED
    assert confirmed.process_status != ProcessNodeStatus.COMPLETED
    effective = apply_transition(confirmed, TransitionAction.MARK_EFFECTIVE,
                                 _actor(ActorRole.CONTRACT_APPROVER), _context())
    assert effective.contract == ContractStatus.EFFECTIVE
    assert effective.process_status == ProcessNodeStatus.COMPLETED


def test_customer_projection_hides_unapproved_quote_and_internal_fields():
    internal = {
        "schema_version": TRADE_CASE_CONTRACT_VERSION, "trade_case_id": "case-1",
        "reference": "INQ-1", "inquiry_summary": "Widgets", "current_node": "quote_drafting",
        "node_status": "running", "waiting_on": "system", "updated_at": NOW, "events": [],
        "quote": {
            "quote_id": "quote-1", "quote_version": 1, "content_hash": HASH_A,
            "calculation_hash": HASH_B, "currency": "USD", "items": [],
            "total": "100.00", "cost_price": "45.00", "exact_inventory": 123,
        },
        "internal_quote_draft": {"total": "100.00"}, "review_comment": "private",
        "raw_error": "stack trace", "storage_path": "C:/secret.pdf",
    }
    draft_projection = customer_projection(internal, QuoteStatus.INTERNAL_DRAFT)
    assert "quote" not in draft_projection
    assert not (set(draft_projection) & INTERNAL_ONLY_FIELDS)

    published_projection = customer_projection(internal, QuoteStatus.PUBLISHED)
    assert published_projection["quote"]["total"] == "100.00"
    assert set(published_projection) <= CUSTOMER_CASE_FIELDS
    assert set(published_projection["quote"]) <= CUSTOMER_QUOTE_FIELDS
    assert not (set(published_projection["quote"]) & INTERNAL_ONLY_FIELDS)
    assert CUSTOMER_CONTRACT_FIELDS and CUSTOMER_DELIVERY_FIELDS


def test_route_contract_requires_idempotency_and_etag_for_sensitive_writes():
    assert len({(route.method, route.path) for route in TRADE_API_ROUTE_CONTRACT}) == len(TRADE_API_ROUTE_CONTRACT)
    writes = [route for route in TRADE_API_ROUTE_CONTRACT if route.method in {"POST", "PATCH", "PUT", "DELETE"}]
    assert writes and all(route.idempotency_required for route in writes)
    version_sensitive = [route for route in writes if route.path != "/api/customer/trade-cases"]
    assert all(route.if_match_required for route in version_sensitive)
    assert not any("approve-and-email" in route.path for route in TRADE_API_ROUTE_CONTRACT)


def test_hash_etag_and_idempotency_contract_are_deterministic_and_conflict_safe():
    first = {"text": "e\u0301", "amount": "10.00", "nested": {"b": 2, "a": 1}}
    second = {"nested": {"a": 1, "b": 2}, "amount": "10.00", "text": "é"}
    assert canonical_sha256(first) == canonical_sha256(second)
    assert quote_etag("q1", 2, HASH_A, HASH_B) == f'"quote:q1:2:{HASH_A}:{HASH_B}"'
    assert contract_etag("c1", 3, HASH_A) == f'"contract:c1:3:{HASH_A}"'

    payload = {"action": "approve", "quote_version": 1}
    receipt = IdempotencyReceipt("key-1", canonical_sha256(payload), "approval-1")
    assert check_idempotency(receipt, "key-1", payload) is True
    assert check_idempotency(None, "key-2", payload) is False
    with pytest.raises(TradeContractError) as exc:
        check_idempotency(receipt, "key-1", {**payload, "quote_version": 2})
    assert exc.value.code == TradeErrorCode.IDEMPOTENCY_CONFLICT
