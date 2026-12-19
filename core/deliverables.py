"""Check the exact bytes under review before approval, revision, or local export."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

from core.execution import manifest, manifest_hash
from core.runtime_paths import CouncilError, contained
from core.state import valid_evidence


def _test_log(evidence):
    log = Path(evidence["patch"]).parent / "tests.log"
    if not log.is_file() or log.is_symlink():
        raise CouncilError("Missing deliverable test log")
    data = log.read_bytes()
    if hashlib.sha256(data).hexdigest() != evidence.get("tests_sha256"):
        raise CouncilError("Test log changed after review")
    return data


def verify_files(state, job):
    evidence = job["result"]
    if job["state"] not in ("review", "done") or not valid_evidence(evidence):
        raise CouncilError("No verified deliverable available")
    root = contained(state.paths.executions, f"{job['id']}/{job['attempts']}")
    try:
        candidate = Path(evidence["candidate"]).resolve()
        if candidate != root / "candidate" or not candidate.is_dir():
            raise CouncilError("Missing or unexpected candidate location")
        files = manifest(candidate)
        if files != evidence["manifest"] or manifest_hash(files) != evidence["artifact_hash"]:
            raise CouncilError("Artifacts changed after review")
        patch = Path(evidence["patch"]).resolve()
        if patch != root / "deliverable" / "changes.patch":
            raise CouncilError("Unexpected deliverable location")
        data = patch.read_bytes()
        if not data or hashlib.sha256(data).hexdigest() != evidence.get("patch_sha256"):
            raise CouncilError("Patch is missing or changed after review")
        if json.loads((patch.parent / "manifest.json").read_text(encoding="utf-8")) != files:
            raise CouncilError("Manifest changed after review")
        _test_log(evidence)
        recorded = json.loads((patch.parent / "acceptance.json").read_text(encoding="utf-8"))
        if recorded != evidence:
            raise CouncilError("Acceptance report changed after review")
        return candidate, data
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise CouncilError("Missing or invalid deliverable files") from exc


def accepted_source(state, project_id, job_id):
    """Reuse only an accepted, unmodified version from this project."""
    job = state.job(job_id)
    approval = state.get("approval", job_id)
    if (job["state"] != "done" or job["project_id"] != project_id
            or not approval or approval.get("status") != "accepted"
            or approval.get("project_id") != project_id or approval.get("job_id") != job_id
            or approval.get("artifact_hash") != (job.get("result") or {}).get("artifact_hash")):
        raise CouncilError("Choose an accepted run from this project")
    candidate, _ = verify_files(state, job)
    return candidate, approval["artifact_hash"]


def download(state, job_id):
    job = state.job(job_id)
    candidate, patch = verify_files(state, job)
    evidence = job["result"]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, digest in evidence["manifest"].items():
            data = contained(candidate, name).read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise CouncilError("Candidate changed during download")
            archive.writestr("candidate/" + name, data)
        archive.writestr("changes.patch", patch)
        archive.writestr("acceptance.json", json.dumps(evidence, indent=2))
        archive.writestr("manifest.json", json.dumps(evidence["manifest"], indent=2))
        archive.writestr("tests.log", _test_log(evidence))
    return stream.getvalue()
