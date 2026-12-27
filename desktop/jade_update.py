"""Check GitHub for a stable JADE release. Install only a separately authenticated ZIP."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile

from peanalyzer import __version__
from peanalyzer.gui.process_safety import acquire_lease

REPOSITORY = "jily327/crispresso-pe-pipeline"
API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_BYTES = 64 * 1024**2


def fetch(url, limit):
    with urlopen(url, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download exceeds size limit.")
    return data


def version(value):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", value):
        raise ValueError("Expected a stable numeric version.")
    return tuple(map(int, value.split(".")))


def install(data, expected):
    if not re.fullmatch("[0-9a-f]{64}", expected) or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Release SHA-256 mismatch.")
    with (
        tempfile.TemporaryDirectory(prefix="jade-release-") as directory,
        ZipFile(io.BytesIO(data)) as archive,
    ):
        entries = archive.infolist()
        if len(entries) > 64 or sum(e.file_size for e in entries) > 4 * MAX_BYTES:
            raise ValueError("Invalid bundle size.")
        for entry in entries:
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", entry.filename):
                raise ValueError("Expected a flat bundle.")
            with archive.open(entry) as source, (Path(directory) / entry.filename).open("xb") as dest:
                shutil.copyfileobj(source, dest)
        command = ["bash", "install-release.sh"]
        subprocess.run([*command, "--check"], cwd=directory, check=True)
        subprocess.run(command, cwd=directory, check=True)


def update(expected=None):
    print("Installed JADE", __version__)
    try:
        release = json.loads(fetch(API, 1024**2))
    except HTTPError as exc:
        if exc.code != 404:
            raise
        print("No accessible stable GitHub release.")
        if expected:
            raise ValueError("Cannot install without a stable release.") from exc
        return
    tag = release["tag_name"]
    latest = tag.removeprefix("v")
    if release["draft"] or release["prerelease"] or version(latest) <= version(__version__):
        print("No newer stable version.")
        return
    name = f"JADE-{latest}.zip"
    print("New release", tag, name)
    if not expected:
        return
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
    assets = [a for a in release["assets"] if a["name"] == name and a["browser_download_url"] == url]
    if len(assets) != 1 or assets[0].get("digest") not in (None, "sha256:" + expected):
        raise ValueError("Missing or inconsistent release asset.")
    fd = acquire_lease()
    try:
        install(fetch(url, MAX_BYTES), expected)
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--install-sha256", help="Independently trusted ZIP digest for a parallel installation"
    )
    update(parser.parse_args().install_sha256)
