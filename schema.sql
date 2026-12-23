BEGIN;
CREATE SCHEMA IF NOT EXISTS recruitment;
SET search_path TO recruitment, public;
CREATE TABLE IF NOT EXISTS vacancies (
 id text PRIMARY KEY, title text NOT NULL, criteria jsonb NOT NULL CHECK(jsonb_typeof(criteria)='array' AND jsonb_array_length(criteria) BETWEEN 1 AND 20),
 metadata jsonb NOT NULL DEFAULT '{}', deadline timestamptz NOT NULL, hr_email text NOT NULL, interview_instructions text NOT NULL DEFAULT 'HR must confirm interview date, time, and venue before sending.', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS applications (
 id text PRIMARY KEY, vacancy_id text NOT NULL REFERENCES vacancies(id), candidate_id text NOT NULL, full_name text NOT NULL, email text NOT NULL,
 details jsonb NOT NULL DEFAULT '{}', cv_file_id text NOT NULL, portfolio_file_id text, work_file_id text, talent_consent_until timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(vacancy_id,candidate_id)
);
CREATE TABLE IF NOT EXISTS assessments (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, vacancy_id text NOT NULL REFERENCES vacancies(id), application_id text NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
 kind text NOT NULL CHECK(kind IN ('current','past')), state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','processing','done','review_error')),
 attempts int NOT NULL DEFAULT 0, lease_until timestamptz, evidence_score numeric, result jsonb, UNIQUE(vacancy_id,application_id,kind)
);
CREATE TABLE IF NOT EXISTS reports (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, vacancy_id text NOT NULL REFERENCES vacancies(id), kind text NOT NULL CHECK(kind IN ('current','past')),
 state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','sending','sent')), snapshot jsonb, gmail_message_id text, claimed_at timestamptz, UNIQUE(vacancy_id,kind)
);
CREATE TABLE IF NOT EXISTS drafts (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, report_id bigint NOT NULL REFERENCES reports(id), application_id text NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
 state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','creating','created')), gmail_draft_id text, claimed_at timestamptz, UNIQUE(report_id,application_id)
);
CREATE INDEX IF NOT EXISTS assessment_queue ON assessments(state,lease_until,id);
CREATE INDEX IF NOT EXISTS assessment_vacancy ON assessments(vacancy_id,kind,state);
CREATE OR REPLACE FUNCTION recruitment.seed_vacancy() RETURNS trigger LANGUAGE plpgsql SET search_path=recruitment,public AS $$ BEGIN
 INSERT INTO reports(vacancy_id,kind) VALUES(NEW.id,'past'),(NEW.id,'current');
 INSERT INTO assessments(vacancy_id,application_id,kind)
 SELECT NEW.id,p.id,'past' FROM (SELECT DISTINCT ON(candidate_id) id,candidate_id FROM applications WHERE vacancy_id<>NEW.id AND talent_consent_until>now() ORDER BY candidate_id,created_at DESC,id DESC) p;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS seed_vacancy_trigger ON vacancies;
CREATE TRIGGER seed_vacancy_trigger AFTER INSERT ON vacancies FOR EACH ROW EXECUTE FUNCTION recruitment.seed_vacancy();
CREATE OR REPLACE FUNCTION recruitment.check_application() RETURNS trigger LANGUAGE plpgsql SET search_path=recruitment,public AS $$ DECLARE d timestamptz; BEGIN
 SELECT deadline INTO d FROM vacancies WHERE id=NEW.vacancy_id FOR SHARE;
 IF d IS NULL OR clock_timestamp()>=d THEN RAISE EXCEPTION 'Vacancy unavailable or deadline passed'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS check_application_trigger ON applications;
CREATE TRIGGER check_application_trigger BEFORE INSERT ON applications FOR EACH ROW EXECUTE FUNCTION recruitment.check_application();
CREATE OR REPLACE FUNCTION recruitment.seed_application() RETURNS trigger LANGUAGE plpgsql SET search_path=recruitment,public AS $$ BEGIN
 INSERT INTO assessments(vacancy_id,application_id,kind) VALUES(NEW.vacancy_id,NEW.id,'current'); RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS seed_application_trigger ON applications;
CREATE TRIGGER seed_application_trigger AFTER INSERT ON applications FOR EACH ROW EXECUTE FUNCTION recruitment.seed_application();
CREATE OR REPLACE FUNCTION recruitment.claim_assessment() RETURNS TABLE(job jsonb) LANGUAGE plpgsql SET search_path=recruitment,public AS $$ DECLARE j bigint; BEGIN
 UPDATE assessments SET state='review_error',lease_until=NULL,result='{"error":"Assessment failed after three attempts; manual review required"}' WHERE state='processing' AND lease_until<now() AND attempts>=3;
 UPDATE assessments s SET state='review_error',lease_until=NULL,result='{"error":"Talent consent expired; do not contact"}' FROM applications a WHERE s.application_id=a.id AND s.kind='past' AND s.state IN ('pending','processing') AND (a.talent_consent_until IS NULL OR a.talent_consent_until<=now());
 SELECT s.id INTO j FROM assessments s WHERE s.state='pending' OR (s.state='processing' AND s.lease_until<now() AND s.attempts<3) ORDER BY (s.kind='current') DESC,s.id LIMIT 1 FOR UPDATE SKIP LOCKED;
 IF j IS NULL THEN RETURN; END IF;
 UPDATE assessments SET state='processing',attempts=attempts+1,lease_until=now()+interval '15 minutes' WHERE id=j;
 RETURN QUERY SELECT jsonb_build_object('job_id',s.id,'attempt',s.attempts,'criteria',v.criteria,'title',v.title,'details',a.details,'cv_file_id',a.cv_file_id,'portfolio_file_id',a.portfolio_file_id,'work_file_id',a.work_file_id) FROM assessments s JOIN applications a ON a.id=s.application_id JOIN vacancies v ON v.id=s.vacancy_id WHERE s.id=j;
END $$;
CREATE OR REPLACE FUNCTION recruitment.claim_report() RETURNS TABLE(report jsonb) LANGUAGE plpgsql SET search_path=recruitment,public AS $$ DECLARE r reports%ROWTYPE; payload jsonb; BEGIN
 SELECT x.* INTO r FROM reports x JOIN vacancies v ON v.id=x.vacancy_id WHERE x.state='pending' AND (x.kind='past' OR v.deadline<=now()) AND NOT EXISTS(SELECT 1 FROM assessments s WHERE s.vacancy_id=x.vacancy_id AND s.kind=x.kind AND s.state IN ('pending','processing')) ORDER BY (x.kind='current') DESC,x.id LIMIT 1 FOR UPDATE OF x SKIP LOCKED;
 IF NOT FOUND THEN RETURN; END IF;
 -- Lock vacancy before freezing deadline report; wait for in-flight application insert.
 PERFORM 1 FROM vacancies WHERE id=r.vacancy_id FOR UPDATE;
 IF EXISTS(SELECT 1 FROM assessments s WHERE s.vacancy_id=r.vacancy_id AND s.kind=r.kind AND s.state IN ('pending','processing')) THEN RETURN; END IF;
 SELECT jsonb_build_object('report_id',r.id,'kind',r.kind,'vacancy_id',v.id,'title',v.title,'hr_email',v.hr_email,'deadline',v.deadline,'interview_instructions',v.interview_instructions,
 'total',(SELECT count(*) FROM assessments s WHERE s.vacancy_id=v.id AND s.kind=r.kind),
 'manual_review_count',(SELECT count(*) FROM assessments s WHERE s.vacancy_id=v.id AND s.kind=r.kind AND s.state='review_error'),
 'candidates',COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY t.evidence_score DESC,t.application_id) FROM (SELECT a.id AS application_id,a.full_name,a.email,a.cv_file_id,s.evidence_score,s.result FROM assessments s JOIN applications a ON a.id=s.application_id WHERE s.vacancy_id=v.id AND s.kind=r.kind AND s.state='done' AND (r.kind='current' OR a.talent_consent_until>now()) ORDER BY s.evidence_score DESC,a.id LIMIT 10) t),'[]'::jsonb)) INTO payload FROM vacancies v WHERE v.id=r.vacancy_id;
 UPDATE reports SET state='sending',snapshot=payload,claimed_at=now() WHERE id=r.id;
 RETURN QUERY SELECT payload;
END $$;
CREATE OR REPLACE FUNCTION recruitment.finish_report(p_id bigint,p_message text) RETURNS TABLE(report_id bigint) LANGUAGE plpgsql SET search_path=recruitment,public AS $$ DECLARE r reports%ROWTYPE; BEGIN
 UPDATE reports SET state='sent',gmail_message_id=p_message WHERE id=p_id AND state='sending' RETURNING * INTO r;
 IF NOT FOUND THEN RETURN; END IF;
 IF r.kind='current' THEN INSERT INTO drafts(report_id,application_id) SELECT r.id,c->>'application_id' FROM jsonb_array_elements(r.snapshot->'candidates') c ON CONFLICT DO NOTHING; END IF;
 RETURN QUERY SELECT r.id;
END $$;
CREATE OR REPLACE FUNCTION recruitment.claim_draft() RETURNS TABLE(draft jsonb) LANGUAGE plpgsql SET search_path=recruitment,public AS $$ DECLARE d drafts%ROWTYPE; BEGIN
 SELECT x.* INTO d FROM drafts x WHERE state='pending' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED;
 IF NOT FOUND THEN RETURN; END IF;
 UPDATE drafts SET state='creating',claimed_at=now() WHERE id=d.id;
 RETURN QUERY SELECT jsonb_build_object('draft_id',d.id,'name',a.full_name,'email',a.email,'title',v.title,'interview_instructions',v.interview_instructions) FROM applications a JOIN reports r ON r.id=d.report_id JOIN vacancies v ON v.id=r.vacancy_id WHERE a.id=d.application_id;
END $$;
CREATE OR REPLACE VIEW recruitment.provisional_shortlist AS
 SELECT * FROM (SELECT s.vacancy_id,s.kind,s.application_id,a.candidate_id,a.full_name,s.evidence_score,s.result,
 row_number() OVER(PARTITION BY s.vacancy_id,s.kind ORDER BY s.evidence_score DESC,s.application_id) AS position
 FROM assessments s JOIN applications a ON a.id=s.application_id
 WHERE s.state='done' AND (s.kind='current' OR a.talent_consent_until>now())) ranked WHERE position<=10;
COMMIT;
