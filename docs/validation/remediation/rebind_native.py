"""Re-extract both members of each independently executed native comparison."""
import argparse
import hashlib
import json
from pathlib import Path

from peanalyzer.backend.native_artifacts import extract_native
from peanalyzer.workflow import software_identity


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_pair(pair):
    analysis = pair["analysis"]
    receipt = Path(pair["direct_receipt"])
    direct = json.loads(receipt.read_text())
    cell = Path(pair["managed_cell"])
    manifest = json.loads((cell / "native_runs.json").read_text())
    run, = (row for row in manifest["runs"] if row["id"] == direct["id"])
    for role, expected in run["sha256"].items():
        if digest(cell / run["paths"][role]) != expected:
            raise ValueError(f"{analysis}: changed managed artifact {role}")
    managed_info = cell / run["paths"]["info"]
    direct_info, = (receipt.parent / "replay").rglob("CRISPResso2_info.json")
    hashes = [digest(managed_info), digest(direct_info)]
    if hashes != [direct["managed_info_sha256"], direct["direct_info_sha256"]]:
        raise ValueError(f"{analysis}: original output identity changed")
    managed, standalone = (extract_native(path) for path in (managed_info, direct_info))
    for record in (managed, standalone):
        del record["paths"]
    if managed != standalone or direct["status"] != "PASS":
        raise ValueError(f"{analysis}: scientific recount disagrees with the standalone run")
    for field in ("counts", "per_reference", "allele_identity_sha256"):
        if managed[field] != run[field]:
            raise ValueError(f"{analysis}: recount differs from the recorded {field}")
    return dict(analysis=analysis, info_sha256=hashes,
                allele_identity_sha256=managed["allele_identity_sha256"],
                allele_identities=managed["allele_identities"],
                integer_fields=len(direct["integers"]), status="MATCH")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local_paths", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = [verify_pair(pair) for pair in json.loads(args.local_paths.read_text())]
    result = dict(package_code_sha256=software_identity().package_code_sha256, rows=rows)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
