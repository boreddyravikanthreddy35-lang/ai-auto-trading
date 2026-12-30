-- Migration 003: DigiLocker OAuth 2.0 / OIDC & Provider-Verified KYC Compliance Schema
-- Additive & idempotent: preserves all existing tables and user data.
-- Never stores DigiLocker passwords, Aadhaar OTPs, raw 12-digit Aadhaar numbers, or raw PDFs.

CREATE TABLE IF NOT EXISTS public.kyc_verification_profiles (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    trading_account_id TEXT NOT NULL,
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    mobile_verified BOOLEAN NOT NULL DEFAULT FALSE,
    digilocker_verified BOOLEAN NOT NULL DEFAULT FALSE,
    digilocker_environment TEXT NOT NULL DEFAULT 'sandbox',
    pan_verified BOOLEAN NOT NULL DEFAULT FALSE,
    pan_masked TEXT,
    liveness_verified BOOLEAN NOT NULL DEFAULT FALSE,
    compliance_status TEXT NOT NULL DEFAULT 'KYC_PENDING',
    provider_name TEXT,
    last_failure_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.kyc_verification_requests (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    environment TEXT NOT NULL DEFAULT 'sandbox',
    step_key TEXT NOT NULL,
    state_hash TEXT NOT NULL,
    nonce_hash TEXT,
    code_challenge TEXT,
    code_verifier_enc TEXT,
    redirect_uri TEXT,
    status TEXT NOT NULL DEFAULT 'INITIATED',
    failure_reason TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kyc_req_user ON public.kyc_verification_requests(user_id);
CREATE INDEX IF NOT EXISTS idx_kyc_req_state ON public.kyc_verification_requests(state_hash);

CREATE TABLE IF NOT EXISTS public.kyc_provider_configs (
    provider_key TEXT PRIMARY KEY,
    provider_name TEXT NOT NULL,
    environment TEXT NOT NULL DEFAULT 'sandbox',
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    approval_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
    notes TEXT,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.kyc_document_references (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    request_id UUID,
    provider TEXT NOT NULL,
    environment TEXT NOT NULL DEFAULT 'sandbox',
    doc_type TEXT NOT NULL,
    doc_uri TEXT NOT NULL,
    issuer TEXT,
    doc_name TEXT,
    issue_date TEXT,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kyc_doc_user ON public.kyc_document_references(user_id);

CREATE TABLE IF NOT EXISTS public.kyc_consent_records (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    purpose TEXT NOT NULL,
    scope TEXT NOT NULL,
    policy_version TEXT,
    ip_address TEXT,
    user_agent TEXT,
    consented_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kyc_consent_user ON public.kyc_consent_records(user_id);

CREATE TABLE IF NOT EXISTS public.kyc_status_history (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    step_key TEXT,
    actor_type TEXT NOT NULL DEFAULT 'SYSTEM',
    actor_id TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kyc_hist_user ON public.kyc_status_history(user_id);

CREATE TABLE IF NOT EXISTS public.kyc_compliance_reviews (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    trading_account_id TEXT,
    reviewer_id TEXT NOT NULL,
    reviewer_email TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT,
    missing_requirements JSONB NOT NULL DEFAULT '[]'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kyc_rev_user ON public.kyc_compliance_reviews(user_id);

CREATE TABLE IF NOT EXISTS public.kyc_audit_logs (
    id UUID PRIMARY KEY,
    user_id TEXT,
    actor_id TEXT,
    actor_email TEXT,
    event_type TEXT NOT NULL,
    environment TEXT NOT NULL DEFAULT 'sandbox',
    metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kyc_audit_user ON public.kyc_audit_logs(user_id);

CREATE TABLE IF NOT EXISTS public.kyc_webhook_events (
    event_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    event_type TEXT,
    signature_verified BOOLEAN NOT NULL DEFAULT FALSE,
    payload_sha256 TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Row Level Security (strict ownership for user-readable tables; service_role for sensitive backend tables)
ALTER TABLE public.kyc_verification_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_verification_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_provider_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_document_references ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_consent_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_status_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_compliance_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kyc_webhook_events ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS kyc_profiles_self_select ON public.kyc_verification_profiles;
CREATE POLICY kyc_profiles_self_select ON public.kyc_verification_profiles
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS kyc_docs_self_select ON public.kyc_document_references;
CREATE POLICY kyc_docs_self_select ON public.kyc_document_references
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS kyc_consent_self_select ON public.kyc_consent_records;
CREATE POLICY kyc_consent_self_select ON public.kyc_consent_records
    FOR SELECT USING (auth.uid()::text = user_id);

DROP POLICY IF EXISTS kyc_history_self_select ON public.kyc_status_history;
CREATE POLICY kyc_history_self_select ON public.kyc_status_history
    FOR SELECT USING (auth.uid()::text = user_id);
