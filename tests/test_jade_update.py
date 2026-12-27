"""Exercise update policy without connecting to GitHub or installing software."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def updater(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "desktop"))
    import jade_update

    return jade_update


def bundle(name="install-release.sh"):
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr(name, b"placeholder")
    return buf.getvalue()


def test_update_check_and_install_require_explicit_digest_and_idle_worker(updater, monkeypatch):
    from peanalyzer.gui.process_safety import lease_busy
    from peanalyzer.workflow_storage import WorkflowError

    data = bundle()
    url = f"https://github.com/{updater.REPOSITORY}/releases/download/v9.9.9/JADE-9.9.9.zip"
    release = dict(
        tag_name="v9.9.9",
        draft=False,
        prerelease=False,
        assets=[dict(name="JADE-9.9.9.zip", browser_download_url=url)],
    )
    calls = []

    def read(path, limit):
        if path == updater.API:
            return json.dumps(release)
        assert path == url and lease_busy()
        return data

    def record(command, cwd, check):
        assert lease_busy() and check and (Path(cwd) / "install-release.sh").is_file()
        calls.append(command)

    monkeypatch.setattr(updater, "fetch", read)
    monkeypatch.setattr(updater.subprocess, "run", record)
    updater.update()
    with pytest.raises(ValueError, match="mismatch"):
        updater.update("0" * 64)
    expected = sha256(data).hexdigest()
    fd = updater.acquire_lease()
    try:
        with pytest.raises(WorkflowError, match="WORKER_BUSY"):
            updater.update(expected)
    finally:
        os.close(fd)
    assert not calls
    updater.update(expected)
    assert calls == [["bash", "install-release.sh", "--check"], ["bash", "install-release.sh"]]
    assert not lease_busy()


def test_update_rejects_paths_and_unstable_versions(updater):
    data = bundle("../outside")
    with pytest.raises(ValueError, match="flat"):
        updater.install(data, sha256(data).hexdigest())
    for value in ("1.3.1-rc", "1.3.1/..", "1.03.1"):
        with pytest.raises(ValueError):
            updater.version(value)
