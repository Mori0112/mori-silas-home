-- Call evidence extension, not a new owner. Old call JSON/digests stay exact.
-- NULL explicitly means historical unbound profile, not C1 or recent permission.
ALTER TABLE mind_context_calls ADD COLUMN profile_json TEXT
 CHECK(profile_json IS NULL OR (json_valid(profile_json)
 AND length(CAST(profile_json AS BLOB))<=4096
 AND json_extract(profile_json,'$.contract')='context-call-profile-v1'));
CREATE TRIGGER context_profile_required BEFORE INSERT ON mind_context_calls
WHEN json_extract(NEW.data_json,'$.policy')='complete-recent-suffix-profile-v2'
 AND (NEW.profile_json IS NULL
 OR json_extract(NEW.profile_json,'$.contract') IS NOT 'context-call-profile-v1'
 OR json_extract(NEW.profile_json,'$.read') IS NOT 'recent-conversation-disclosure-v1'
 OR json_extract(NEW.profile_json,'$.purpose') IS NOT 'recent-conversation')
BEGIN SELECT RAISE(ABORT,'Missing exact Context call profile'); END;
