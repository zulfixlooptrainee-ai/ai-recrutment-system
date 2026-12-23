CREATE TABLE IF NOT EXISTS recruitment.portal_users (
    id text PRIMARY KEY,
    email text UNIQUE NOT NULL,
    full_name text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('admin', 'candidate')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS recruitment.human_reviews (
    application_id text PRIMARY KEY REFERENCES recruitment.applications(id) ON DELETE CASCADE,
    reviewer_id text NOT NULL REFERENCES recruitment.portal_users(id),
    status text NOT NULL CHECK (status IN ('under_review','shortlisted','not_selected')),
    notes text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);
