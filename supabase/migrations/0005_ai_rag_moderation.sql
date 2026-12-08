-- ============================================================================
-- Migration 0005: AI Knowledge Base, RAG Chunks (pgvector), and Moderation
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.knowledge_sources (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL CHECK (source_type IN ('pdf', 'docx', 'post', 'announcement', 'community_discussion', 'resource')),
    source_id UUID NOT NULL,
    title TEXT NOT NULL,
    owner_id UUID NOT NULL REFERENCES public.users_profiles(id) ON DELETE CASCADE,
    visibility TEXT NOT NULL DEFAULT 'organization' CHECK (visibility IN ('organization', 'department', 'community', 'private')),
    department_id UUID,
    community_id UUID,
    status TEXT NOT NULL DEFAULT 'indexed' CHECK (status IN ('pending', 'indexed', 'failed', 'deleted')),
    last_indexed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, organization_id),
    UNIQUE (organization_id, source_type, source_id),
    FOREIGN KEY (department_id, organization_id) REFERENCES public.departments(id, organization_id) ON DELETE SET NULL,
    FOREIGN KEY (community_id, organization_id) REFERENCES public.communities(id, organization_id) ON DELETE CASCADE
);

CREATE TRIGGER trg_knowledge_sources_updated_at
    BEFORE UPDATE ON public.knowledge_sources
    FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE TABLE IF NOT EXISTS public.documents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    knowledge_source_id UUID NOT NULL,
    resource_id UUID,
    title TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'deleted')),
    chunk_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, organization_id),
    FOREIGN KEY (knowledge_source_id, organization_id) REFERENCES public.knowledge_sources(id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY (resource_id, organization_id) REFERENCES public.resources(id, organization_id) ON DELETE SET NULL
);

CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON public.documents
    FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE TABLE IF NOT EXISTS public.document_chunks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    knowledge_source_id UUID NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    visibility TEXT NOT NULL DEFAULT 'organization' CHECK (visibility IN ('organization', 'department', 'community', 'private')),
    department_id UUID,
    community_id UUID,
    owner_id UUID NOT NULL REFERENCES public.users_profiles(id) ON DELETE CASCADE,
    embedding VECTOR(384) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, organization_id),
    FOREIGN KEY (document_id, organization_id) REFERENCES public.documents(id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY (knowledge_source_id, organization_id) REFERENCES public.knowledge_sources(id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY (department_id, organization_id) REFERENCES public.departments(id, organization_id) ON DELETE SET NULL,
    FOREIGN KEY (community_id, organization_id) REFERENCES public.communities(id, organization_id) ON DELETE CASCADE
);

-- HNSW index for fast cosine similarity search filtered by tenant
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw
    ON public.document_chunks USING hnsw (embedding vector_cosine_ops)
    WHERE is_active = true;

CREATE INDEX IF NOT EXISTS idx_document_chunks_org_acl
    ON public.document_chunks(organization_id, visibility, department_id, community_id)
    WHERE is_active = true;

CREATE TABLE IF NOT EXISTS public.ai_conversations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.users_profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'New Assistant Thread',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, organization_id)
);

CREATE TRIGGER trg_ai_conversations_updated_at
    BEFORE UPDATE ON public.ai_conversations
    FOR EACH ROW EXECUTE FUNCTION app.set_updated_at();

CREATE TABLE IF NOT EXISTS public.ai_messages (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    ai_conversation_id UUID NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    model_used TEXT DEFAULT '',
    retrieval_latency_ms INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, organization_id),
    FOREIGN KEY (ai_conversation_id, organization_id) REFERENCES public.ai_conversations(id, organization_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS public.ai_citations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    ai_message_id UUID NOT NULL,
    chunk_id UUID NOT NULL,
    document_id UUID NOT NULL,
    source_title TEXT NOT NULL,
    similarity_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    rerank_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (ai_message_id, organization_id) REFERENCES public.ai_messages(id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY (chunk_id, organization_id) REFERENCES public.document_chunks(id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, organization_id) REFERENCES public.documents(id, organization_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS public.moderation_results (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL CHECK (target_type IN ('post', 'comment', 'message', 'resource')),
    target_id UUID NOT NULL,
    author_id UUID NOT NULL REFERENCES public.users_profiles(id) ON DELETE CASCADE,
    flagged BOOLEAN NOT NULL DEFAULT false,
    categories JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    rationale TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending_review' CHECK (status IN ('clean', 'pending_review', 'confirmed_violation', 'dismissed', 'appealed')),
    reviewed_by UUID REFERENCES public.users_profiles(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, organization_id)
);

CREATE TABLE IF NOT EXISTS public.moderation_appeals (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    moderation_result_id UUID NOT NULL,
    appellant_id UUID NOT NULL REFERENCES public.users_profiles(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'approved', 'rejected')),
    resolved_by UUID REFERENCES public.users_profiles(id) ON DELETE SET NULL,
    resolution_note TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ,
    FOREIGN KEY (moderation_result_id, organization_id) REFERENCES public.moderation_results(id, organization_id) ON DELETE CASCADE
);
