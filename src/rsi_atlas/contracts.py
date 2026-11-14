"""Atlas transport metadata; scientific protocols retain the upstream schema."""
from rsi_atlas.core.contracts import obj, TEXT, BOOL, PROTOCOL, CONFIG, METRICS, response_schema

TASK = obj({
    "schema": {"const": "rsi_atlas_task_v1"}, "task_id": TEXT, "title": TEXT,
    "version": TEXT, "synthetic": BOOL,
    "task_type": {"const": "generic_research"}, "source_note": TEXT,
})
IDENTITY = obj({
    "schema": {"const": "rsi_atlas_public_v1"}, "task_id": TEXT,
    "task_version": TEXT, "public_manifest_sha256": TEXT, "synthetic": BOOL,
})
SUBMISSION = obj({
    "schema": {"const": "rsi_atlas_submission_v1"}, "task_id": TEXT,
    "task_version": TEXT, "public_manifest_sha256": TEXT, "synthetic": BOOL,
})
SCHEMAS = {"task": TASK, "public-identity": IDENTITY, "submission-identity": SUBMISSION,
           "protocol": PROTOCOL, "config": CONFIG, "metrics": METRICS,
           **{name: response_schema(name) for name in ["audit", "pilot", "pilot_assess", "pilot_review", "evidence_score"]}}
