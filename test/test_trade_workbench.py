from __future__ import annotations
import hashlib, json, sqlite3, zipfile
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from agent.business.trade_workbench_repository import SQLiteTradeWorkbenchRepository, TradeWorkbenchError
from agent.business.trade_workbench_service import TradeStageDrainer, TradeWorkbenchService
from agent.business.email_account_repository import EmailAccountRepository
from channels.trade_workbench_api import build_trade_workbench_router
from channels.web import WebChannel
from channels.email.smtp_sender import SmtpDeliveryError
from channels.email.trade_outreach_worker import TradeOutreachWorker
from bus import MessageBus


def make_service(tmp_path: Path):
    path=tmp_path/"business.db"; db=sqlite3.connect(path)
    db.execute("""CREATE TABLE products(id INTEGER PRIMARY KEY,sku TEXT UNIQUE,name_cn TEXT,name_en TEXT,category TEXT,
      specification TEXT,unit TEXT,moq INTEGER,price_usd REAL,inventory INTEGER,lead_time_days INTEGER,active INTEGER)""")
    db.execute("INSERT INTO products VALUES(1,'DEMO-1','演示产品','Demo Product','demo','Demo spec','pcs',100,1.25,1000,15,1)")
    db.commit();db.close(); repository=SQLiteTradeWorkbenchRepository(path)
    return repository,TradeWorkbenchService(repository,config_dir=Path(__file__).parents[1]/"data/config",artifact_root=tmp_path/"artifacts")


def test_skills_are_installed_and_demo_product_is_not_quote_safe(tmp_path):
    root=Path(__file__).parents[1]
    names=("product-loader","prospect-discovery","prospect-list-enrichment","company-research","prospect-scoring","decision-maker-finder","email-crafting","reply-classification","follow-up-planner","quotation-generator","trade-workflow-router")
    assert all((root/"skills"/name/"SKILL.md").is_file() for name in names)
    repository,service=make_service(tmp_path); campaign=service.create_campaign("demo")
    stage=service.run_stage(campaign["campaign_id"],"product_loader",{"sku":"DEMO-1","quantity":100})
    assert stage.result["safe_to_quote"] is False
    assert "authoritative_product_source" in stage.missing_inputs
    repository.close()


def test_discovery_without_whitelist_returns_tasks_not_prospects(tmp_path):
    repository,service=make_service(tmp_path); cid=service.create_campaign("discovery")["campaign_id"]
    stage=service.run_stage(cid,"prospect_discovery",{"product_keywords":["speaker"],"target_regions":["Germany"]})
    assert stage.status=="blocked_missing_input"
    assert stage.result["source_status"]=="search_tasks_only"
    assert stage.result["search_tasks"][0]["status"]=="task_only"
    repository.close()


def test_enrichment_research_scoring_and_contact_evidence(tmp_path):
    repository,service=make_service(tmp_path); cid=service.create_campaign("research")["campaign_id"]
    rows=[{"company_name":"Buyer GmbH","website":"https://www.buyer.example","country":"DE","source_url":"https://directory.example/a"},{"company":"Buyer GmbH","url":"https://buyer.example/","source_url":"https://directory.example/b"}]
    enriched=service.run_stage(cid,"prospect_list_enrichment",{"prospects":rows})
    assert enriched.result["unique_companies"]==1 and enriched.result["duplicate_rows"]==[2]
    prospect=enriched.result["ready_for_research"][0]
    pages=[{"url":"https://buyer.example/about","content":"We are a distributor of speakers. Purchasing Manager sales@buyer.example +49 30 1234567"}]
    research=service.run_stage(cid,"company_research",{"company_name":"Buyer GmbH","product_keywords":["speakers"],"pages":pages})
    assert research.result["evidence_status"]=="verified" and research.result["contact_email"]=="sales@buyer.example"
    score=service.run_stage(cid,"prospect_scoring",{"research":research.result,"market_match":True})
    assert sum(score.result["score_breakdown"].values())==score.result["score"]
    contacts=service.run_stage(cid,"decision_maker_finder",{"website":"https://buyer.example","pages":pages})
    assert contacts.result["contact_search"]["email_result"]=="found"
    assert contacts.result["candidates"][0]["source_url"]
    repository.close()


def test_no_evidence_is_capped_at_d_and_email_is_blocked(tmp_path):
    repository,service=make_service(tmp_path);cid=service.create_campaign("gate")["campaign_id"]
    score=service.run_stage(cid,"prospect_scoring",{"research":{"evidence_status":"no_evidence","red_flags":["thin"]},"market_match":True})
    assert score.result["priority"]=="D" and score.result["score"]<=39
    email=service.run_stage(cid,"email_crafting",{"score":score.result,"personalization_evidence":[]})
    assert email.status=="blocked_missing_input" and email.result["draft_status"]=="blocked_no_evidence"
    repository.close()


def test_email_approval_and_queue_are_separate_and_unsubscribe_blocks(tmp_path):
    repository,service=make_service(tmp_path);cid=service.create_campaign("mail")["campaign_id"]
    row={"company_name":"Buyer","website":"https://buyer.example","source_url":"https://buyer.example/contact","contact_email":"buyer@buyer.example"}
    prospect=service.run_stage(cid,"prospect_list_enrichment",{"prospects":[row]}).result["ready_for_research"][0]
    email=service.run_stage(cid,"email_crafting",{"prospect_id":prospect["prospect_id"],"company_name":"Buyer","score":{"priority":"A"},"personalization_evidence":[{"source_type":"official_website","source_ref":"https://buyer.example/products","excerpt":"Buyer distributes speakers"}],"product_value":"verified speaker specification","sender_signature":"Sales Team","opt_out_text":"Reply stop to opt out."})
    draft=email.result
    EmailAccountRepository(repository.connection).create({"account_id":"account","display_name":"Sales","provider":"qq","address":"sales@qq.com","secret_ref":"email-account/test","folder":"INBOX","inbound_enabled":True,"outbound_enabled":True,"poll_seconds":60,"sender_name":"Sales","allowed_senders":[],"allowed_recipients":["buyer@buyer.example"],"status":"healthy"},actor="test")
    with pytest.raises(TradeWorkbenchError,match="trade_draft_not_approved"):
        service.queue_outreach(draft["draft_id"],account_id="account",recipient="buyer@buyer.example",expected_hash=draft["content_hash"])
    approved=service.approve_outreach(draft["draft_id"],expected_hash=draft["content_hash"])
    assert approved["queue_required"] is True
    queued=service.queue_outreach(draft["draft_id"],account_id="account",recipient="buyer@buyer.example",expected_hash=draft["content_hash"])
    assert queued=={"command_id":queued["command_id"],"status":"pending","smtp_worker_started":False}
    class AcceptedSender:
        def send(self,delivery,account):return delivery["smtp_message_id"]
    accepted=TradeOutreachWorker(repository,AcceptedSender(),worker_id="mock-worker").run_once()
    assert accepted["status"]=="accepted"
    second=service.run_stage(cid,"email_crafting",{"prospect_id":prospect["prospect_id"],"company_name":"Buyer","score":{"priority":"A"},"personalization_evidence":[{"source_type":"official_website","source_ref":"https://buyer.example/products","excerpt":"Buyer distributes speakers"}],"product_value":"verified speaker specification","sender_signature":"Sales Team","opt_out_text":"Reply stop to opt out."}).result
    service.approve_outreach(second["draft_id"],expected_hash=second["content_hash"])
    service.queue_outreach(second["draft_id"],account_id="account",recipient="buyer@buyer.example",expected_hash=second["content_hash"])
    class UnknownSender:
        def send(self,delivery,account):raise SmtpDeliveryError("email_smtp_outcome_unknown",outcome_unknown=True)
    unknown=TradeOutreachWorker(repository,UnknownSender(),worker_id="mock-worker-2").run_once()
    assert unknown["status"]=="outcome_unknown" and repository.claim_outreach("mock-worker-3") is None
    service.run_stage(cid,"reply_classification",{"prospect_id":prospect["prospect_id"],"reply_text":"Please unsubscribe and do not contact me."})
    assert repository.connection.execute("SELECT do_not_contact FROM trade_prospect WHERE prospect_id=?",(prospect["prospect_id"],)).fetchone()[0]==1
    repository.close()


def test_quote_blocks_demo_then_versions_and_exports_authoritative_data(tmp_path):
    repository,service=make_service(tmp_path);cid=service.create_campaign("quote")["campaign_id"]
    blocked=service.run_stage(cid,"quotation_generator",{"buyer":"Buyer","sku":"DEMO-1","quantity":100,"incoterm":"FOB"})
    assert blocked.status=="blocked_missing_input" and "authoritative_product_source" in blocked.missing_inputs
    with repository.tx(immediate=True) as db:
        db.execute("INSERT INTO trade_product_profile(sku,product_size,packing_size,certifications_json,materials_json,applications_json,source_kind,source_ref,updated_at) VALUES('DEMO-1','10x10cm','50 pcs/carton','[]','[]','[]','authoritative','catalog-v1','2026-01-01T00:00:00Z')")
        db.execute("INSERT INTO trade_price_rule VALUES('rule-1','DEMO-1','100',NULL,'2.50','USD','FOB','30% T/T deposit','2026-01-01T00:00:00Z','2099-12-31T00:00:00Z','approved',1,'price-list-v1')")
    draft=service.run_stage(cid,"quotation_generator",{"quotation_number":"Q-1","buyer":"Buyer","buyer_country":"DE","seller":"Seller","sku":"DEMO-1","quantity":100,"incoterm":"FOB"})
    assert draft.status=="waiting_review" and draft.result["total_amount"]=="250.00"
    assert set(draft.result["export_outputs"])=={"json","html","excel"}
    stored=repository.get_quote_draft(draft.result["quote_draft_id"])
    assert stored["content_hash"]==draft.result["content_hash"]
    from agent.business.trade_workbench_repository import content_hash
    assert content_hash(stored["payload"])==stored["content_hash"]
    assert {item["kind"] for item in draft.result["artifacts"]}=={"json","html","excel"}
    for item in draft.result["artifacts"]:
        artifact=repository.get_artifact("quote",draft.result["quote_draft_id"],item["kind"])
        assert hashlib.sha256(Path(artifact["storage_path"]).read_bytes()).hexdigest()==item["sha256"]
    workbook=Path(draft.result["export_outputs"]["excel"])
    with zipfile.ZipFile(workbook) as archive:
        text=archive.read("xl/workbook.xml").decode()
        assert all(name in text for name in ("Quotation","Items","Terms","Review Notes"))
    approval=service.approve_quote(draft.result["quote_draft_id"],expected_hash=draft.result["content_hash"])
    assert approval["status"]=="approved" and not approval["published"] and not approval["sent"]
    repository.close()


def test_pause_resume_leases_and_drainer_recovery(tmp_path):
    repository,service=make_service(tmp_path);campaign=service.create_campaign("resume");cid=campaign["campaign_id"]
    paused=repository.pause(cid,expected_etag=campaign["etag"]);assert paused["paused"]
    with pytest.raises(TradeWorkbenchError,match="trade_campaign_paused"):service.run_stage(cid,"product_loader",{})
    resumed=repository.resume(cid,expected_etag=paused["etag"]);assert not resumed["paused"]
    job=repository.enqueue_job(cid,"product_loader",{"sku":"DEMO-1","quantity":100}); claimed=repository.claim_job("worker",lease_seconds=1)
    assert claimed.job_id==job.job_id
    repository.finish_job(job.job_id,"worker",status="retry_wait",error_code="simulated")
    repository.connection.execute("UPDATE trade_stage_job SET next_attempt_at='2000-01-01T00:00:00Z'")
    result=TradeStageDrainer(repository,service,worker_id="worker-2").drain_once(1)
    assert result[0]["stage"]=="product_loader"
    repository.close()


def test_loopback_api_requires_csrf_idempotency_and_etag(tmp_path):
    repository,service=make_service(tmp_path);app=FastAPI();app.include_router(build_trade_workbench_router(service));client=TestClient(app)
    assert client.post("/api/trade/campaigns",json={"name":"x"}).status_code==403
    token=client.get("/api/trade/csrf").json()["csrf_token"];headers={"X-CSRF-Token":token,"Idempotency-Key":"create-1"}
    first=client.post("/api/trade/campaigns",json={"name":"x"},headers=headers);assert first.status_code==201
    assert client.post("/api/trade/campaigns",json={"name":"x"},headers=headers).json()==first.json()
    assert client.post("/api/trade/campaigns",json={"name":"changed"},headers=headers).status_code==409
    assert client.post("/api/trade/campaigns",json={"name":"origin"},headers={**headers,"Idempotency-Key":"origin","Origin":"http://testserver:9999"}).status_code==403
    detail=client.get(f"/api/trade/campaigns/{first.json()['campaign_id']}")
    assert client.post(f"/api/trade/campaigns/{first.json()['campaign_id']}/pause",json={},headers={**headers,"Idempotency-Key":"pause","If-Match":"bad"}).status_code==412
    assert client.post(f"/api/trade/campaigns/{first.json()['campaign_id']}/pause",json={},headers={**headers,"Idempotency-Key":"pause-2","If-Match":detail.headers["etag"]}).status_code==200
    repository.close()


def test_api_import_persisted_job_and_retry(tmp_path):
    repository,service=make_service(tmp_path);app=FastAPI();app.include_router(build_trade_workbench_router(service));client=TestClient(app)
    token=client.get("/api/trade/csrf").json()["csrf_token"]
    base={"X-CSRF-Token":token,"Idempotency-Key":"create"}
    campaign=client.post("/api/trade/campaigns",json={"name":"pipeline"},headers=base).json();cid=campaign["campaign_id"]
    raw=b"company_name,website,source_url\nBuyer,https://buyer.example,https://directory.example/a\n"
    imported=client.post(f"/api/trade/campaigns/{cid}/imports/prospects",content=raw,headers={"X-CSRF-Token":token,"Idempotency-Key":"import","X-Filename":"prospects.csv","Content-Type":"application/octet-stream"})
    assert imported.status_code==200 and imported.json()["original_unchanged"] is True
    stored=repository.latest_input(cid,"prospects");assert stored["payload"]["original_sha256"]==hashlib.sha256(raw).hexdigest()
    run=client.post(f"/api/trade/campaigns/{cid}/stages/prospect_list_enrichment/run",json={},headers={"X-CSRF-Token":token,"Idempotency-Key":"run"})
    assert run.status_code==200 and run.json()["stage_result"]["result"]["unique_companies"]==1
    assert repository.connection.execute("SELECT status FROM trade_stage_job WHERE job_id=?",(run.json()["job_id"],)).fetchone()[0]=="completed"
    retry=client.post(f"/api/trade/campaigns/{cid}/stages/prospect_list_enrichment/retry",json={},headers={"X-CSRF-Token":token,"Idempotency-Key":"retry"})
    assert retry.status_code==200
    repository.close()


def test_workbench_is_not_registered_on_public_web_and_non_loopback_workspace_refuses_start():
    public=WebChannel(MessageBus(),host="127.0.0.1",root_page="landing")
    public._app=FastAPI();public._register_routes()
    assert TestClient(public._app).get("/api/trade/input-status").status_code==404
    internal=WebChannel(MessageBus(),host="0.0.0.0",channel_name="workspace_web",root_page="workspace")
    with pytest.raises(ValueError,match="trade_workbench_requires_loopback"):
        internal._validate_workspace_bind()


def test_mysql_contract_and_workspace_surface_are_present():
    root=Path(__file__).parents[1]
    mysql=(root/"agent/business/migrations/006_trade_workbench.mysql.sql").read_text("utf-8")
    repository=(root/"agent/business/mysql_trade_workbench_repository.py").read_text("utf-8")
    assert "trade_stage_job" in mysql and "trade_artifact" in mysql and "FOR UPDATE SKIP LOCKED" in repository
    assert all(name in repository for name in ("def pause(","def resume(","def finish_job(","def idempotent(","def approve_quote_draft(","def queue_outreach_draft("))
    html=(root/"channels/web_ui/index.html").read_text("utf-8")
    assert 'data-view="trade"' in html and 'id="tradeView"' in html
    assert not (root/"agent/business/migrations/006_trade_case_workflow.sqlite.sql").exists()
    assert not (root/"agent/business/trade_case_repository.py").exists()
