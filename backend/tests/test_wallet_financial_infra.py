"""Comprehensive tests for SignalForge Wallet & Financial Infrastructure."""
import asyncio
import uuid
from fastapi.testclient import TestClient

from server import app, db
from services import ledger_service, wallet_service
from services.admin_auth import PRIMARY_ADMIN_EMAIL
from services.auth import create_access_token


def _create_user(client):
    email = f"wal-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Wallet Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200, r.text
    b = r.json()
    return email, b["user"]["id"], b["token"]


async def _cleanup_user(uid: str):
    for col in (
        "wallets",
        "accounts",
        "wallet_balances",
        "ledger_transactions",
        "deposits",
        "withdrawals",
        "payout_beneficiaries",
        "ai_trader_configs",
        "ai_trader_vaults",
        "ai_trader_transactions",
        "notifications",
        "audit_logs",
        "portfolios",
        "users",
    ):
        try:
            key = "id" if col == "users" else "user_id"
            await getattr(db, col).delete_many({key: uid})
        except Exception:
            pass
    try:
        # Remove ledger entries tied to system clearing rows created for this user's txns
        await db.ledger_entries.delete_many({"wallet_id": {"$in": [uid]}})
    except Exception:
        pass


def _cleanup_sync(uid: str, extra_ltx_ids=None, wd_ids=None):
    async def _run():
        try:
            wallets = await db.wallets.find({"user_id": uid}, {"_id": 0}).to_list(10)
            wids = [w["id"] for w in wallets if w.get("id")]
            ltxs = await db.ledger_transactions.find({"user_id": uid}, {"_id": 0}).to_list(100)
            ltx_ids = list({*(extra_ltx_ids or []), *(t["id"] for t in ltxs if t.get("id"))})
            if wids:
                await db.ledger_entries.delete_many({"wallet_id": {"$in": wids}})
            if ltx_ids:
                await db.ledger_entries.delete_many({"ledger_transaction_id": {"$in": ltx_ids}})
            if wd_ids:
                await db.withdrawals.delete_many({"id": {"$in": wd_ids}})
                await db.admin_audit_logs.delete_many({"target_id": {"$in": wd_ids}})
        except Exception:
            pass
        await _cleanup_user(uid)

    asyncio.run(_run())


def test_unauthenticated_guards_on_wallet_and_financial_admin_routes():
    client = TestClient(app)
    assert client.post("/api/withdrawals/request", json={"asset": "USDT", "amount": 20, "destination_address": "T" + "A" * 33, "network": "TRC20"}).status_code == 401
    assert client.get("/api/withdrawals/fake-id").status_code == 401
    assert client.get("/api/wallet/reconcile").status_code == 401
    assert client.post("/api/wallet/allocate-ai", json={"amount": 1000, "currency": "INR", "mode": "LIVE"}).status_code == 401
    assert client.post("/api/wallet/release-ai", json={"amount": 1000, "currency": "INR", "mode": "LIVE"}).status_code == 401
    assert client.get("/api/wallet/beneficiaries").status_code == 401
    assert client.get("/api/wallet/export?kind=ledger").status_code == 401
    assert client.get("/api/enterprise/admin/financial-overview").status_code == 401
    assert client.post("/api/enterprise/admin/withdrawals/fake-id/reject", json={"reason": "test"}).status_code == 401


def test_double_entry_ledger_deposit_reversal_and_reconciliation():
    client = TestClient(app)
    _email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    ltx_ids = []
    try:
        async def _ops():
            dep = await ledger_service.post_deposit(db, uid, "USDT", 250.0, deposit_id=f"dep-{uid[:6]}")
            ltx_ids.append(dep["id"])
            entries = await db.ledger_entries.find({"ledger_transaction_id": dep["id"]}, {"_id": 0}).to_list(10)
            assert len(entries) == 2
            dirs = sorted(e["direction"] for e in entries)
            assert dirs == ["CREDIT", "DEBIT"]
            assert round(sum(e["amount"] for e in entries if e["direction"] == "CREDIT"), 6) == 250.0
            assert round(sum(e["amount"] for e in entries if e["direction"] == "DEBIT"), 6) == 250.0
            ltx_doc = await db.ledger_transactions.find_one({"id": dep["id"]}, {"_id": 0})
            assert ltx_doc["balanced"] is True

            # Append-only idempotent reversal
            rev1 = await ledger_service.post_reversal(db, uid, "USDT", 25.0, original_ref="ref-001", reason="fee refund")
            rev2 = await ledger_service.post_reversal(db, uid, "USDT", 25.0, original_ref="ref-001", reason="duplicate retry")
            ltx_ids.append(rev1["id"])
            assert rev1["id"] == rev2["id"]

            bal = await wallet_service.get_balance(db, uid, "USDT")
            assert abs(bal["available"] - 275.0) < 1e-6

            rec = await ledger_service.reconcile_user_ledger(db, uid)
            assert rec["balanced"] is True
            assert rec["discrepancies"] == []

        asyncio.run(_ops())

        r_rec = client.get("/api/wallet/reconcile", headers=hdr)
        assert r_rec.status_code == 200
        assert r_rec.json()["balanced"] is True

        r_csv = client.get("/api/wallet/export?kind=ledger", headers=hdr)
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers.get("content-type", "")
        assert "DEPOSIT" in r_csv.text
    finally:
        _cleanup_sync(uid, extra_ltx_ids=ltx_ids)


def test_crypto_withdrawal_safety_idempotency_and_admin_reject_release():
    client = TestClient(app)
    _email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    wd_ids = []
    ltx_ids = []
    admin_uid = None
    try:
        async def _seed():
            dep = await ledger_service.post_deposit(db, uid, "USDT", 100.0, deposit_id=f"seed-{uid[:6]}")
            ltx_ids.append(dep["id"])

        asyncio.run(_seed())

        # Invalid TRC20 address rejected 400
        bad_addr = client.post(
            "/api/withdrawals/request",
            headers=hdr,
            json={"asset": "USDT", "amount": 25, "destination_address": "0xNotATronAddress12345", "network": "TRC20"},
        )
        assert bad_addr.status_code == 400
        if bad_addr.json():
            pass

        # Below $10 USDT minimum rejected 400
        valid_trc = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
        too_small = client.post(
            "/api/withdrawals/request",
            headers=hdr,
            json={"asset": "USDT", "amount": 5, "destination_address": valid_trc, "network": "TRC20"},
        )
        assert too_small.status_code == 400

        # Valid request parks strictly at PENDING_REVIEW with tx_hash=None & locks funds
        idem_key = f"idem-wd-{uuid.uuid4().hex[:10]}"
        ok1 = client.post(
            "/api/withdrawals/request",
            headers={**hdr, "idempotency-key": idem_key},
            json={"asset": "USDT", "amount": 40, "destination_address": valid_trc, "network": "TRC20"},
        )
        assert ok1.status_code == 200, ok1.text
        res1 = ok1.json()["result"]
        assert res1["status"] == "PENDING_REVIEW"
        assert res1["tx_hash"] is None
        wd_id = res1["withdrawal_id"]
        wd_ids.append(wd_id)

        # Idempotent retry returns same withdrawal without double-locking
        ok2 = client.post(
            "/api/withdrawals/request",
            headers={**hdr, "idempotency-key": idem_key},
            json={"asset": "USDT", "amount": 40, "destination_address": valid_trc, "network": "TRC20"},
        )
        assert ok2.status_code == 200
        assert ok2.json()["result"]["withdrawal_id"] == wd_id

        async def _check_locked():
            bal = await wallet_service.get_balance(db, uid, "USDT")
            assert abs(bal["available"] - 60.0) < 1e-6
            assert abs(bal["locked"] - 40.0) < 1e-6

        asyncio.run(_check_locked())

        # Ordinary user blocked 403 from owner-only financial endpoints
        assert client.get("/api/enterprise/admin/financial-overview", headers=hdr).status_code == 403
        assert client.post(f"/api/enterprise/admin/withdrawals/{wd_id}/reject", headers=hdr, json={"reason": "hijack"}).status_code == 403

        # Admin financial overview + reject releases locked funds cleanly back to available
        async def _get_or_make_admin_hdr():
            nonlocal admin_uid
            doc = await db.users.find_one({"email": PRIMARY_ADMIN_EMAIL}, {"_id": 0})
            if not doc:
                admin_uid = f"tmp-admin-{uuid.uuid4().hex[:6]}"
                doc = {"id": admin_uid, "email": PRIMARY_ADMIN_EMAIL, "name": "Temp Admin"}
                await db.users.insert_one(dict(doc))
            return {"Authorization": f"Bearer {create_access_token(doc['id'], PRIMARY_ADMIN_EMAIL)}"}

        admin_hdr = asyncio.run(_get_or_make_admin_hdr())

        ov = client.get("/api/enterprise/admin/financial-overview", headers=admin_hdr)
        assert ov.status_code == 200, ov.text
        assert ov.json()["withdrawals"]["pending_review_count"] >= 1

        rej = client.post(
            f"/api/enterprise/admin/withdrawals/{wd_id}/reject",
            headers=admin_hdr,
            json={"reason": "Compliance review rejected"},
        )
        assert rej.status_code == 200, rej.text
        assert rej.json()["status"] == "REJECTED"

        async def _check_released():
            bal = await wallet_service.get_balance(db, uid, "USDT")
            assert abs(bal["available"] - 100.0) < 1e-6
            assert abs(bal["locked"] - 0.0) < 1e-6
            # Also clean up rejected validation attempts for this user
            wds = await db.withdrawals.find({"user_id": uid}, {"_id": 0}).to_list(20)
            for w in wds:
                if w.get("id") not in wd_ids:
                    wd_ids.append(w["id"])

        asyncio.run(_check_released())
    finally:
        if admin_uid:
            _cleanup_sync(admin_uid)
        _cleanup_sync(uid, extra_ltx_ids=ltx_ids, wd_ids=wd_ids)


def test_beneficiaries_validation_crud_and_summary_balance_separation():
    client = TestClient(app)
    _email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    try:
        # Invalid IFSC rejected 400
        bad_ifsc = client.post(
            "/api/wallet/beneficiaries",
            headers=hdr,
            json={"mode": "BANK", "label": "Primary", "account_holder": "Alice Doe", "bank_account": "123456789012", "ifsc": "BADIFSC"},
        )
        assert bad_ifsc.status_code == 400

        # Valid UPI saved, listed, deleted
        good_upi = client.post(
            "/api/wallet/beneficiaries",
            headers=hdr,
            json={"mode": "UPI", "label": "Personal UPI", "account_holder": "Alice Doe", "upi_id": "alice.doe@okhdfcbank"},
        )
        assert good_upi.status_code == 200, good_upi.text
        bid = good_upi.json()["beneficiary"]["id"]

        listed = client.get("/api/wallet/beneficiaries", headers=hdr)
        assert listed.status_code == 200
        assert any(b["id"] == bid for b in listed.json()["beneficiaries"])

        deleted = client.delete(f"/api/wallet/beneficiaries/{bid}", headers=hdr)
        assert deleted.status_code == 200

        # Summary strictly separates ai_capital, exchange_summary, and paper_trading_separate
        s = client.get("/api/wallet/summary", headers=hdr)
        assert s.status_code == 200
        body = s.json()
        assert "ai_capital" in body and body["ai_capital"]["mode"] == "LIVE"
        assert "exchange_summary" in body
        assert "paper_trading_separate" in body and body["paper_trading_separate"]["is_simulated"] is True
        assert "inr_available_equiv" in body
    finally:
        _cleanup_sync(uid)


def test_ai_capital_allocation_release_and_no_overdraw():
    client = TestClient(app)
    _email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    ltx_ids = []
    try:
        async def _seed():
            dep = await ledger_service.post_deposit(db, uid, "USDT", 50.0, deposit_id=f"cap-{uid[:6]}")
            ltx_ids.append(dep["id"])

        asyncio.run(_seed())

        # Unverified user blocked 403 from LIVE AI capital allocation until Trading Account KYC approved
        unverified_alloc = client.post("/api/wallet/allocate-ai", headers=hdr, json={"amount": 20, "currency": "USDT", "mode": "LIVE", "user_confirmed": True})
        assert unverified_alloc.status_code == 403

        # Approve KYC for this test user to verify post-KYC allocation ledger math
        async def _approve_test_kyc():
            from services import crypto_vault
            await db.trading_accounts.insert_one({
                "id": f"ta-{uid[:6]}",
                "user_id": uid,
                "trading_account_id": f"SF-CTA-TEST-{uid[:6].upper()}",
                "pan_encrypted": crypto_vault.encrypt_secret("ABCDE1234F"),
                "residential_address": {"line1": "1 Test St", "city": "Hyd", "state": "TS", "pincode": "500001"},
                "terms_accepted": True,
                "email_verified": True,
                "mobile_verified": True,
                "digilocker_verified": True,
                "digilocker_environment": "production",
                "pan_verified": True,
                "liveness_verified": True,
                "kyc_status": "KYC_APPROVED",
            })

        asyncio.run(_approve_test_kyc())

        # Over-allocation rejected (exceeds $50 USDT balance)
        over = client.post("/api/wallet/allocate-ai", headers=hdr, json={"amount": 100, "currency": "USDT", "mode": "LIVE", "user_confirmed": True})
        assert over.status_code == 400

        # Missing explicit confirmation rejected 400
        no_conf = client.post("/api/wallet/allocate-ai", headers=hdr, json={"amount": 20, "currency": "USDT", "mode": "LIVE", "user_confirmed": False})
        assert no_conf.status_code == 400

        # Valid allocation with explicit confirmation locks $20 USDT & posts AI_ALLOCATION ledger pair
        ok_alloc = client.post("/api/wallet/allocate-ai", headers=hdr, json={"amount": 20, "currency": "USDT", "mode": "LIVE", "user_confirmed": True})
        assert ok_alloc.status_code == 200, ok_alloc.text

        # Second $40 allocation rejected (only $30 USDT left available — no double allocation!)
        dup_over = client.post("/api/wallet/allocate-ai", headers=hdr, json={"amount": 40, "currency": "USDT", "mode": "LIVE", "user_confirmed": True})
        assert dup_over.status_code == 400

        # Release $15 uninvested back to wallet
        ok_rel = client.post("/api/wallet/release-ai", headers=hdr, json={"amount": 15, "currency": "USDT", "mode": "LIVE"})
        assert ok_rel.status_code == 200, ok_rel.text

        # Verify payment config is strictly administrator-controlled (no AI payment control)
        pc = client.get("/api/payment/config")
        assert pc.status_code == 200
        assert pc.json()["configured_by"] == "platform_administrator"
        assert pc.json()["ai_payment_control"] == "disabled"

        # Verify allocation authorization audit record & ledger reconciliation stays balanced
        auths = client.get("/api/wallet/allocation-authorizations", headers=hdr)
        assert auths.status_code == 200
        assert len(auths.json()["authorizations"]) == 1

        rec = client.get("/api/wallet/reconcile", headers=hdr)
        assert rec.status_code == 200
        assert rec.json()["balanced"] is True

        # Verify crypto withdrawal allowlist enforcement
        wl_addr = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
        wl_other = "TVj7RNVHy6thbM7BWdSe9G6gXwKhjhdNZS"
        wl_add = client.post("/api/wallet/withdrawal-allowlist", headers=hdr, json={"network": "TRC20", "label": "My Vault", "address": wl_addr})
        assert wl_add.status_code == 200, wl_add.text
        wl_id = wl_add.json()["entry"]["id"]

        blocked = client.post("/api/withdrawals/request", headers=hdr, json={"asset": "USDT", "amount": 15, "destination_address": wl_other, "network": "TRC20"})
        assert blocked.status_code == 400
        assert "allowlist" in blocked.text.lower()
        client.delete(f"/api/wallet/withdrawal-allowlist/{wl_id}", headers=hdr)

        async def _check_bal():
            bal = await wallet_service.get_balance(db, uid, "USDT")
            assert abs(bal["available"] - 45.0) < 1e-4
            assert abs(bal["locked"] - 5.0) < 1e-4
            await db.allocation_authorizations.delete_many({"user_id": uid})
            await db.withdrawal_allowlist.delete_many({"user_id": uid})
            await db.trading_accounts.delete_many({"user_id": uid})

        asyncio.run(_check_bal())
    finally:
        _cleanup_sync(uid, extra_ltx_ids=ltx_ids)


def test_custody_blocks_fake_deposit_addresses_and_confirmation_gate():
    from services import custody_service
    client = TestClient(app)
    assert client.get("/api/custody/deposit-address?asset=BTC&network=BTC").status_code == 401
    assert client.get("/api/custody/status").status_code == 401
    assert client.get("/api/custody/overview").status_code == 401
    assert client.post("/api/custody/deposit/simulate-blockchain", json={"user_id": "u", "amount": 10}).status_code == 410

    _email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    tx_hashes = []
    ltx_ids = []
    try:
        # Incompatible network blocked
        bad_net = client.get("/api/custody/deposit-address?asset=BTC&network=TRC20", headers=hdr)
        assert bad_net.status_code == 400
        assert "incompatible network" in bad_net.text.lower()

        # Valid pair blocked 503 without licensed custody provider (no fake sha256 bc1q address!)
        no_prov = client.get("/api/custody/deposit-address?asset=BTC&network=BTC", headers=hdr)
        assert no_prov.status_code == 503

        # Non-admin blocked 403 from custody overview; admin gets real liabilities (never 15.5 BTC placeholder)
        assert client.get("/api/custody/overview", headers=hdr).status_code == 403
        adm_hdr = {"Authorization": f"Bearer {create_access_token('cust-adm', PRIMARY_ADMIN_EMAIL)}"}
        ov = client.get("/api/custody/overview", headers=adm_hdr)
        assert ov.status_code == 200
        assert ov.json()["custody_provider"]["configured"] is False

        # Confirmation gate for BTC: 1 confirmation waits, 3 confirmations credits
        h1 = f"btc-tx-{uuid.uuid4().hex[:10]}"
        tx_hashes.append(h1)

        async def _confirm_checks():
            pending = await custody_service.process_blockchain_deposit(db, h1, uid, "BTC", "BTC", 0.05, "bc1qsrc", "bc1qdst", confirmations=1)
            assert pending["status"] == "pending_confirmations"
            credited = await custody_service.process_blockchain_deposit(db, h1, uid, "BTC", "BTC", 0.05, "bc1qsrc", "bc1qdst", confirmations=3)
            assert credited["status"] == "confirmed_and_credited"
            ltx_ids.append(credited["ledger_tx_id"])

        asyncio.run(_confirm_checks())
    finally:
        async def _clean_bc():
            if tx_hashes:
                await db.blockchain_transactions.delete_many({"tx_hash": {"$in": tx_hashes}})
        asyncio.run(_clean_bc())
        _cleanup_sync(uid, extra_ltx_ids=ltx_ids)


def test_auto_trader_wallet_security_and_wallet_summary_pnl():
    """Ensure AI Auto Trader strictly requires funded wallet / confirmation and /wallet/summary reports live + separated paper P&L."""
    from unittest.mock import AsyncMock, patch
    from services import crypto_vault

    client = TestClient(app)
    # 1. Unauthenticated auto-trader mutations must be rejected 401
    assert client.post("/api/auto-trader/allocate", json={"amount": 20, "currency": "USDT", "mode": "LIVE", "user_confirmed": True}).status_code == 401

    _email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    ltx_ids = []
    try:
        async def _setup():
            await db.trading_accounts.insert_one({
                "id": f"ta-sec-{uid[:6]}",
                "user_id": uid,
                "trading_account_id": f"SF-CTA-SEC-{uid[:6].upper()}",
                "pan_encrypted": crypto_vault.encrypt_secret("ABCDE1234F"),
                "residential_address": {"line1": "1 Test St", "city": "Hyd", "state": "TS", "pincode": "500001"},
                "terms_accepted": True,
                "email_verified": True,
                "mobile_verified": True,
                "digilocker_verified": True,
                "digilocker_environment": "production",
                "pan_verified": True,
                "liveness_verified": True,
                "kyc_status": "KYC_APPROVED",
            })

        asyncio.run(_setup())

        # 2. Missing explicit confirmation blocked 400
        no_conf = client.post("/api/auto-trader/allocate", headers=hdr, json={"amount": 20, "currency": "USDT", "mode": "LIVE"})
        assert no_conf.status_code == 400

        # 3. With $0 wallet balance, LIVE allocation MUST fail cleanly (cannot allocate without gateway-funded wallet!)
        no_funds = client.post(
            "/api/auto-trader/allocate",
            headers=hdr,
            json={"amount": 20, "currency": "USDT", "mode": "LIVE", "user_confirmed": True},
        )
        assert no_funds.status_code == 400
        assert "wallet" in no_funds.text.lower()

        # 4. Fund wallet via ledger deposit & allocate $25 LIVE -> succeeds cleanly
        async def _seed_and_open_positions():
            dep = await ledger_service.post_deposit(db, uid, "USDT", 100.0, deposit_id=f"sec-{uid[:6]}")
            ltx_ids.append(dep["id"])

        asyncio.run(_seed_and_open_positions())

        ok_live = client.post(
            "/api/auto-trader/allocate",
            headers=hdr,
            json={"amount": 25, "currency": "USDT", "mode": "LIVE", "user_confirmed": True},
        )
        assert ok_live.status_code == 200, ok_live.text

        # 5. PAPER allocation must deduct from isolated portfolios.cash (never exceed Paper cash!)
        ok_paper = client.post(
            "/api/auto-trader/allocate",
            headers=hdr,
            json={"amount": 200, "currency": "USDT", "mode": "PAPER", "user_confirmed": True},
        )
        assert ok_paper.status_code == 200, ok_paper.text
        over_paper = client.post(
            "/api/auto-trader/allocate",
            headers=hdr,
            json={"amount": 2_000_000, "currency": "USDT", "mode": "PAPER", "user_confirmed": True},
        )
        assert over_paper.status_code == 400

        # 6. Inject separated LIVE & PAPER realized/unrealized positions and verify /api/wallet/summary
        async def _seed_positions():
            await db.ai_trader_vaults.update_one(
                {"user_id": uid, "mode": "LIVE"},
                {"$set": {"realized_pnl_usdt": 12.5, "profit_vault_usdt": 12.5}},
            )
            await db.ai_trader_positions.insert_one({
                "id": f"pos-live-{uid[:6]}",
                "user_id": uid,
                "mode": "LIVE",
                "symbol": "BTCUSDT",
                "quantity": 0.001,
                "average_entry_price": 80000.0,
                "total_invested_usdt": 80.0,
                "status": "OPEN",
            })
            await db.ai_trader_vaults.update_one(
                {"user_id": uid, "mode": "PAPER"},
                {"$set": {"realized_pnl_usdt": 45.0, "profit_vault_usdt": 45.0}},
            )
            await db.ai_trader_positions.insert_one({
                "id": f"pos-pap-{uid[:6]}",
                "user_id": uid,
                "mode": "PAPER",
                "symbol": "BTCUSDT",
                "quantity": 0.01,
                "average_entry_price": 80000.0,
                "total_invested_usdt": 800.0,
                "status": "OPEN",
            })

        asyncio.run(_seed_positions())

        with patch("api.wallet.ticker_24hr", AsyncMock(return_value=([{"symbol": "BTCUSDT", "lastPrice": "90000.0"}], "mock"))):
            sm = client.get("/api/wallet/summary", headers=hdr)
        assert sm.status_code == 200, sm.text
        d = sm.json()
        # Live realized ($12.50) & Live unrealized ((90k-80k)*0.001 = $10.00) must NEVER include PAPER ($45 + $100)
        assert abs(d["total_realized_pnl"] - 12.5) < 1e-3
        assert abs(d["total_unrealized_pnl"] - 10.0) < 1e-3
        assert abs(d["ai_capital"]["realized_pnl_usdt"] - 12.5) < 1e-3
        assert abs(d["ai_capital"]["unrealized_pnl_usdt"] - 10.0) < 1e-3
        assert abs(d["paper_trading_separate"]["realized_pnl_usdt"] - 45.0) < 1e-3
        assert abs(d["paper_trading_separate"]["unrealized_pnl_usdt"] - 100.0) < 1e-3
    finally:
        async def _clean_extra():
            await db.ai_trader_positions.delete_many({"user_id": uid})
            await db.allocation_authorizations.delete_many({"user_id": uid})
            await db.trading_accounts.delete_many({"user_id": uid})
        asyncio.run(_clean_extra())
        _cleanup_sync(uid, extra_ltx_ids=ltx_ids)



