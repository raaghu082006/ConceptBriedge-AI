-- ConceptBridge AI SQLite Database Schema
-- Enforces referential integrity and preserves learning history.

PRAGMA foreign_keys = ON;

-- 1. Students
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email TEXT UNIQUE,
    password_hash TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);

CREATE INDEX IF NOT EXISTS idx_students_email ON students(email);

-- 2. Uploaded Documents (metadata and extracted text only; no binary blobs)
CREATE TABLE IF NOT EXISTS uploaded_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    filename TEXT NOT NULL CHECK (length(trim(filename)) > 0),
    file_path TEXT,
    file_size INTEGER NOT NULL DEFAULT 0 CHECK (file_size >= 0),
    page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
    extracted_text TEXT,
    raw_text TEXT,
    pages_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(pages_json)),
    pdf_title TEXT,
    pdf_author TEXT,
    pdf_creation_date TEXT,
    processed_page_count INTEGER NOT NULL DEFAULT 0 CHECK (processed_page_count >= 0),
    empty_page_count INTEGER NOT NULL DEFAULT 0 CHECK (empty_page_count >= 0),
    warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
    extraction_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (extraction_status IN ('pending', 'uploaded', 'processing', 'completed', 'failed', 'requires_ocr')),
    concept_extraction_status TEXT NOT NULL DEFAULT 'not_extracted'
        CHECK (concept_extraction_status IN ('not_extracted', 'processing', 'completed', 'failed', 'requires_ocr')),
    concept_extracted_at TEXT,
    concept_extraction_error TEXT,
    extracted_at TEXT,
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_uploaded_documents_student_id ON uploaded_documents(student_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_documents_status ON uploaded_documents(extraction_status);

-- 2b. Document Chunks (page-grounded text chunks for AI retrieval)
CREATE TABLE IF NOT EXISTS document_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    chunk_uid TEXT NOT NULL CHECK (length(trim(chunk_uid)) > 0),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    text_content TEXT NOT NULL CHECK (length(trim(text_content)) > 0),
    start_page INTEGER NOT NULL CHECK (start_page >= 1),
    end_page INTEGER NOT NULL CHECK (end_page >= start_page),
    char_count INTEGER NOT NULL CHECK (char_count > 0),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE CASCADE ON UPDATE CASCADE,
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id ON document_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_pages ON document_chunks(document_id, start_page, end_page);

-- 3. Extracted Concepts
CREATE TABLE IF NOT EXISTS extracted_concepts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    student_id INTEGER NOT NULL,
    concept_name TEXT NOT NULL CHECK (length(trim(concept_name)) > 0),
    description TEXT,
    detailed_explanation TEXT,
    importance TEXT,
    key_points TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(key_points)),
    examples TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(examples)),
    keywords TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(keywords)),
    difficulty TEXT NOT NULL DEFAULT 'medium'
        CHECK (difficulty IN ('beginner', 'easy', 'intermediate', 'medium', 'hard', 'advanced')),
    source_pages TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_pages)),
    related_concepts TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(related_concepts)),
    confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    source_evidence TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_evidence)),
    extraction_source TEXT NOT NULL DEFAULT 'gemini',
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    UNIQUE (document_id, concept_name)
);

CREATE INDEX IF NOT EXISTS idx_extracted_concepts_document_id ON extracted_concepts(document_id);
CREATE INDEX IF NOT EXISTS idx_extracted_concepts_student_id ON extracted_concepts(student_id);

-- 4. Quizzes
CREATE TABLE IF NOT EXISTS quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    document_id INTEGER,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    difficulty TEXT NOT NULL DEFAULT 'medium'
        CHECK (difficulty IN ('beginner', 'easy', 'intermediate', 'medium', 'hard', 'advanced', 'mixed')),
    total_questions INTEGER NOT NULL DEFAULT 0 CHECK (total_questions >= 0),
    status TEXT NOT NULL DEFAULT 'ready'
        CHECK (status IN ('draft', 'ready', 'partial', 'archived')),
    generation_source TEXT NOT NULL DEFAULT 'gemini',
    model_used TEXT,
    warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_quizzes_student_id ON quizzes(student_id);
CREATE INDEX IF NOT EXISTS idx_quizzes_document_id ON quizzes(document_id);

-- 5. Quiz Questions
CREATE TABLE IF NOT EXISTS quiz_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL,
    concept_id INTEGER,
    concept_name TEXT,
    question_text TEXT NOT NULL CHECK (length(trim(question_text)) > 0),
    question_type TEXT NOT NULL DEFAULT 'mcq'
        CHECK (question_type IN ('mcq', 'true_false', 'short_answer', 'fill_blank')),
    options TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(options)),
    correct_answer TEXT NOT NULL CHECK (length(trim(correct_answer)) > 0),
    explanation TEXT,
    difficulty TEXT NOT NULL DEFAULT 'medium'
        CHECK (difficulty IN ('beginner', 'easy', 'intermediate', 'medium', 'hard', 'advanced')),
    source_reference TEXT,
    source_evidence TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_evidence)),
    source_pages TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_pages)),
    confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_quiz_questions_quiz_id ON quiz_questions(quiz_id);
CREATE INDEX IF NOT EXISTS idx_quiz_questions_concept_id ON quiz_questions(concept_id);

-- 6. Quiz Attempts
CREATE TABLE IF NOT EXISTS quiz_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    quiz_id INTEGER NOT NULL,
    score INTEGER NOT NULL DEFAULT 0 CHECK (score >= 0),
    total_questions INTEGER NOT NULL DEFAULT 0 CHECK (total_questions >= 0),
    accuracy REAL NOT NULL DEFAULT 0.0 CHECK (accuracy >= 0.0 AND accuracy <= 100.0),
    started_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    submitted_at TEXT,
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'submitted', 'abandoned')),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_quiz_attempts_student_id ON quiz_attempts(student_id);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_quiz_id ON quiz_attempts(quiz_id);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_status ON quiz_attempts(status);

-- 7. Student Answers
CREATE TABLE IF NOT EXISTS student_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL,
    question_id INTEGER NOT NULL,
    selected_answer TEXT NOT NULL,
    is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
    answered_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (question_id) REFERENCES quiz_questions(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    UNIQUE (attempt_id, question_id)
);

CREATE INDEX IF NOT EXISTS idx_student_answers_attempt_id ON student_answers(attempt_id);
CREATE INDEX IF NOT EXISTS idx_student_answers_question_id ON student_answers(question_id);

-- 8. Concept Performance
CREATE TABLE IF NOT EXISTS concept_performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    concept_id INTEGER NOT NULL,
    total_attempts INTEGER NOT NULL DEFAULT 0 CHECK (total_attempts >= 0),
    correct_answers INTEGER NOT NULL DEFAULT 0 CHECK (correct_answers >= 0),
    incorrect_answers INTEGER NOT NULL DEFAULT 0 CHECK (incorrect_answers >= 0),
    accuracy REAL NOT NULL DEFAULT 0.0 CHECK (accuracy >= 0.0 AND accuracy <= 100.0),
    mastery_status TEXT NOT NULL DEFAULT 'not_started'
        CHECK (mastery_status IN ('not_started', 'weak', 'needs_review', 'developing', 'proficient', 'mastered')),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    UNIQUE (student_id, concept_id)
);

CREATE INDEX IF NOT EXISTS idx_concept_performance_student_id ON concept_performance(student_id);
CREATE INDEX IF NOT EXISTS idx_concept_performance_concept_id ON concept_performance(concept_id);
CREATE INDEX IF NOT EXISTS idx_concept_performance_mastery ON concept_performance(mastery_status);

-- 9. Practice Sessions
CREATE TABLE IF NOT EXISTS practice_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    concept_id INTEGER NOT NULL,
    total_questions INTEGER NOT NULL DEFAULT 0 CHECK (total_questions >= 0),
    correct_answers INTEGER NOT NULL DEFAULT 0 CHECK (correct_answers >= 0),
    accuracy REAL NOT NULL DEFAULT 0.0 CHECK (accuracy >= 0.0 AND accuracy <= 100.0),
    status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('in_progress', 'submitted')),
    difficulty TEXT NOT NULL DEFAULT 'intermediate',
    questions_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(questions_json)),
    feedback_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(feedback_json)),
    submitted_at TEXT,
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_practice_sessions_student_id ON practice_sessions(student_id);
CREATE INDEX IF NOT EXISTS idx_practice_sessions_concept_id ON practice_sessions(concept_id);

-- 10. Study Plans
CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'completed', 'archived')),
    daily_minutes INTEGER NOT NULL DEFAULT 30 CHECK (daily_minutes > 0),
    duration_days INTEGER NOT NULL DEFAULT 7 CHECK (duration_days > 0),
    intensity TEXT NOT NULL DEFAULT 'Balanced'
        CHECK (intensity IN ('Light', 'Balanced', 'Intensive')),
    preferred_days_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(preferred_days_json)),
    start_date TEXT,
    end_date TEXT,
    is_starter_plan INTEGER NOT NULL DEFAULT 0 CHECK (is_starter_plan IN (0, 1)),
    ai_guidance TEXT,
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_study_plans_student_id ON study_plans(student_id);

-- 11. Study Plan Activities
CREATE TABLE IF NOT EXISTS study_plan_activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    study_plan_id INTEGER NOT NULL,
    concept_id INTEGER,
    concept_name TEXT,
    activity_title TEXT NOT NULL CHECK (length(trim(activity_title)) > 0),
    activity_type TEXT NOT NULL DEFAULT 'study'
        CHECK (activity_type IN ('concept_review', 'adaptive_explanation', 'practice_drill', 'quiz_check', 'revision', 'progress_review', 'starter_study', 'study')),
    description TEXT,
    priority TEXT NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    estimated_minutes INTEGER NOT NULL DEFAULT 30 CHECK (estimated_minutes > 0),
    scheduled_date TEXT,
    day_index INTEGER CHECK (day_index IS NULL OR day_index >= 1),
    sort_order INTEGER NOT NULL DEFAULT 0,
    recommended_resource TEXT,
    recommendation_reason TEXT,
    completion_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (completion_status IN ('pending', 'in_progress', 'completed', 'skipped')),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    completed_at TEXT,
    FOREIGN KEY (study_plan_id) REFERENCES study_plans(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_study_plan_activities_plan_id ON study_plan_activities(study_plan_id);
CREATE INDEX IF NOT EXISTS idx_study_plan_activities_concept_id ON study_plan_activities(concept_id);
CREATE INDEX IF NOT EXISTS idx_study_plan_activities_status ON study_plan_activities(completion_status);

-- 12. Learning Progress
CREATE TABLE IF NOT EXISTS learning_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    concept_id INTEGER,
    activity_type TEXT NOT NULL
        CHECK (activity_type IN ('quiz', 'practice', 'study_activity', 'explanation', 'assessment')),
    activity_reference_id INTEGER,
    accuracy REAL CHECK (accuracy IS NULL OR (accuracy >= 0.0 AND accuracy <= 100.0)),
    recorded_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_learning_progress_student_id ON learning_progress(student_id);
CREATE INDEX IF NOT EXISTS idx_learning_progress_concept_id ON learning_progress(concept_id);
CREATE INDEX IF NOT EXISTS idx_learning_progress_recorded_at ON learning_progress(recorded_at);

-- 13. Chat Conversations
CREATE TABLE IF NOT EXISTS chat_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    document_id INTEGER,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE SET NULL ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_conversations_student_id ON chat_conversations(student_id);

-- 14. Chat Messages
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    source_references_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_references_json)),
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (conversation_id) REFERENCES chat_conversations(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_conversation_id ON chat_messages(conversation_id);

-- 15. Chunk Embeddings (Phase 9 Hybrid Semantic Retrieval)
CREATE TABLE IF NOT EXISTS chunk_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chunk_id INTEGER NOT NULL UNIQUE,
    document_id INTEGER NOT NULL,
    student_id INTEGER NOT NULL,
    embedding_model TEXT NOT NULL CHECK (length(trim(embedding_model)) > 0),
    dimensions INTEGER NOT NULL CHECK (dimensions > 0),
    content_hash TEXT NOT NULL CHECK (length(trim(content_hash)) > 0),
    embedding_json TEXT NOT NULL CHECK (json_valid(embedding_json)),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (chunk_id) REFERENCES document_chunks(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_student_id ON chunk_embeddings(student_id);
CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_document_id ON chunk_embeddings(document_id);

-- 16. Revoked Auth Tokens (API Logout / Session Invalidation)
CREATE TABLE IF NOT EXISTS auth_revoked_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    jti TEXT NOT NULL UNIQUE CHECK (length(trim(jti)) > 0),
    student_id INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK (expires_at > 0),
    revoked_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_auth_revoked_tokens_jti ON auth_revoked_tokens(jti);

-- 17. Subjects (React Workspace Container Scoped to Student)
CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    category TEXT NOT NULL DEFAULT 'Independent Learning',
    level TEXT NOT NULL DEFAULT 'Undergraduate',
    description TEXT NOT NULL DEFAULT '',
    pedagogy_focus TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_subjects_student_id ON subjects(student_id);

-- 18. Subject Chapters (Mapped to Documents & Concepts)
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL,
    student_id INTEGER NOT NULL,
    document_id INTEGER,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    sort_order INTEGER NOT NULL DEFAULT 1,
    topics_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(topics_json)),
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE SET NULL ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chapters_subject_id ON chapters(subject_id);
CREATE INDEX IF NOT EXISTS idx_chapters_student_id ON chapters(student_id);

-- 19. Student Subscriptions & 15-Day Free Trial Tracking
CREATE TABLE IF NOT EXISTS student_subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL UNIQUE,
    plan_code TEXT NOT NULL DEFAULT 'free_trial'
        CHECK (plan_code IN ('free_trial', 'student_basic', 'student_pro', 'demo')),
    status TEXT NOT NULL DEFAULT 'trialing'
        CHECK (status IN ('trialing', 'active', 'cancelled', 'expired', 'demo')),
    trial_started_at TEXT,
    trial_expires_at TEXT,
    trial_consumed INTEGER NOT NULL DEFAULT 0 CHECK (trial_consumed IN (0, 1)),
    current_period_start TEXT,
    current_period_end TEXT,
    cancel_at_period_end INTEGER NOT NULL DEFAULT 0 CHECK (cancel_at_period_end IN (0, 1)),
    cancelled_at TEXT,
    cancellation_policy TEXT NOT NULL DEFAULT 'period_end'
        CHECK (cancellation_policy IN ('period_end', 'immediate')),
    provider TEXT NOT NULL DEFAULT 'system',
    provider_subscription_id TEXT,
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_student_subscriptions_student_id ON student_subscriptions(student_id);

-- 20. Canonical Email Trial Claims (Anti-Abuse Against Unlimited Repeated Free Trials)
CREATE TABLE IF NOT EXISTS trial_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_email TEXT NOT NULL UNIQUE CHECK (length(trim(canonical_email)) > 0),
    student_id INTEGER,
    claimed_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL ON UPDATE CASCADE
);

-- 21. Backend-Created Payment Orders (Razorpay / Sandbox)
CREATE TABLE IF NOT EXISTS payment_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    plan_code TEXT NOT NULL CHECK (plan_code IN ('student_basic', 'student_pro')),
    provider TEXT NOT NULL DEFAULT 'razorpay',
    provider_order_id TEXT NOT NULL UNIQUE,
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    status TEXT NOT NULL DEFAULT 'created' CHECK (status IN ('created', 'paid', 'failed', 'cancelled')),
    receipt TEXT NOT NULL,
    is_sandbox INTEGER NOT NULL DEFAULT 0 CHECK (is_sandbox IN (0, 1)),
    failure_reason TEXT,
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_payment_orders_student_id ON payment_orders(student_id);

-- 22. Verified Payment Transactions & Billing History
CREATE TABLE IF NOT EXISTS payment_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    order_id INTEGER NOT NULL,
    provider TEXT NOT NULL DEFAULT 'razorpay',
    provider_order_id TEXT NOT NULL,
    provider_payment_id TEXT NOT NULL UNIQUE,
    signature_verified INTEGER NOT NULL DEFAULT 0 CHECK (signature_verified IN (0, 1)),
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    status TEXT NOT NULL DEFAULT 'captured' CHECK (status IN ('captured', 'failed', 'refunded')),
    method TEXT NOT NULL DEFAULT 'online',
    failure_reason TEXT,
    raw_event_type TEXT NOT NULL DEFAULT 'checkout.verified',
    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (order_id) REFERENCES payment_orders(id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_payment_transactions_student_id ON payment_transactions(student_id);

-- 23. Idempotent Webhook Event Deduplication Log
CREATE TABLE IF NOT EXISTS payment_webhook_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE CHECK (length(trim(event_id)) > 0),
    event_type TEXT NOT NULL,
    provider_order_id TEXT,
    provider_payment_id TEXT,
    payload_hash TEXT NOT NULL,
    processed_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);
