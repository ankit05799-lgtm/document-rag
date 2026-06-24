-- PostgreSQL initialization script for RAG System
-- Run automatically on container first start

-- Documents table: stores metadata about uploaded files
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename TEXT NOT NULL,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'markdown', 'text', 'code', 'docx', 'other')),
    file_size_bytes INTEGER,
    content_hash TEXT UNIQUE,  -- SHA-256 for deduplication
    storage_path TEXT NOT NULL,  -- local path or S3 key
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'soft_deleted')),
    error_message TEXT,  -- populated if status = 'failed'
    metadata JSONB DEFAULT '{}',  -- flexible: author, tags, source, language, etc.
    total_chunks INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE  -- NULL = active, set = soft deleted
);

-- Chunks table: text segments extracted from documents
CREATE TABLE IF NOT EXISTS chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,  -- 0-based position in document
    content TEXT NOT NULL,
    char_count INTEGER,
    token_count INTEGER,  -- approximate token count
    metadata JSONB DEFAULT '{}',  -- page number, heading, code language, etc.
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(document_id, chunk_index)
);

-- Query logs table: tracks all search queries for analytics and debugging
CREATE TABLE IF NOT EXISTS query_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_text TEXT NOT NULL,
    filters JSONB DEFAULT '{}',  -- metadata filters applied
    top_k INTEGER DEFAULT 10,
    results_count INTEGER,
    response_time_ms INTEGER,  -- total time for query + retrieval
    user_id TEXT,  -- which developer made the query
    session_id TEXT,
    llm_model TEXT,  -- which LLM was used for generation
    llm_response_time_ms INTEGER,
    total_tokens_used INTEGER,
    was_successful BOOLEAN DEFAULT TRUE,
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_file_type ON documents(file_type) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_metadata ON documents USING GIN(metadata);
CREATE INDEX IF NOT EXISTS idx_documents_created_at ON documents(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_query_logs_user ON query_logs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_query_logs_created ON query_logs(created_at DESC);

-- Trigger to auto-update updated_at on documents
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

DROP TRIGGER IF EXISTS update_documents_updated_at ON documents;
CREATE TRIGGER update_documents_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
