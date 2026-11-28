"""Bundle private prepared mates, replay scripts and native artifacts for local download."""
import argparse
import csv
import io
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def add_run(archive, prefix, row):
    cell = Path(row["managed_cell"])
    receipt_path = Path(row["direct_receipt"])
    receipt = json.loads(receipt_path.read_text())
    manifest = cell / "native_runs.json"
    run, = (r for r in json.loads(manifest.read_text())["runs"] if r["id"] == receipt["id"])
    paths = {role: cell / relative for role, relative in run["paths"].items()}
    files = {manifest, *paths.values()}
    files.update(p for p in paths["info"].parent.rglob("*") if p.is_file())
    for file in sorted(files):
        archive.write(file, prefix / "managed" / file.relative_to(cell))
    archive.write(receipt_path, prefix / "standalone" / "parity.json")
    replay = receipt_path.parent / "replay"
    for file in sorted(replay.rglob("*")):
        if file.is_file():
            archive.write(file, prefix / "standalone" / "replay" / file.relative_to(replay))
    return [row["analysis"], run["input_pairs"], prefix / "managed" / run["paths"]["script"],
            prefix / "managed" / run["paths"]["info"], prefix / "standalone" / "parity.json"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local_paths", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.local_paths.read_text())
    index = io.StringIO()
    writer = csv.writer(index, delimiter="\t", lineterminator="\n")
    writer.writerow(["analysis", "prepared_pairs", "script", "managed_run_info", "standalone_receipt"])
    with ZipFile(args.output, "x", compression=ZIP_DEFLATED, compresslevel=3) as archive:
        for number, row in enumerate(rows, 1):
            writer.writerow(add_run(archive, Path("runs") / str(number), row))
        archive.writestr("index.tsv", index.getvalue())
        archive.writestr("README.txt", "Extract this archive and choose an analysis in index.tsv.\n"
                         "Run sh SCRIPT ABSOLUTE_NEW_DIRECTORY using the script path in that row.\n"
                         "The script validates the supplied prepared mates and runs pinned CRISPResso2 "
                         "directly through Docker. Each run includes original managed results, an independent "
                         "standalone replay, and a parity receipt. The index covers the 53 comparisons from "
                         "the scientific audit. Some manifests also describe sibling analyses.\n")
    with ZipFile(args.output) as archive:
        damaged = archive.testzip()
        if damaged:
            raise ValueError(f"Archive verification failed at {damaged}")
