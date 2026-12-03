"""The CI engine installer writes the pinned executables and refuses a wrong version."""

from __future__ import annotations

import io
import stat
import tarfile
import zipfile

import pytest
from recovery_io import module

installer = module("install-liveness-engines")
provision = installer.provision


def archive(name: str, archive_name: str, version: str) -> bytes:
    member = provision.ENGINES[name]["member"].format(arch="amd64")
    script = f"#!/bin/sh\necho '{name} version {version}'\n".encode()
    buffer = io.BytesIO()
    if archive_name.endswith(".zip"):
        with zipfile.ZipFile(buffer, "w") as handle:
            handle.writestr(member, script)
    else:
        with tarfile.open(fileobj=buffer, mode="w:gz") as handle:
            info = tarfile.TarInfo(member)
            info.size = len(script)
            handle.addfile(info, io.BytesIO(script))
    return buffer.getvalue()


@pytest.mark.parametrize("wrong", [None, "xray"])
def test_pinned_archives_become_versioned_executables(tmp_path, monkeypatch, wrong):
    downloads = []

    def download(url, digest, destination):  # the network boundary
        name = next(name for name, engine in provision.ENGINES.items() if engine["archives"]["amd64"][1] == digest)
        archive_name = provision.ENGINES[name]["archives"]["amd64"][0]
        downloads.append((name, url))
        return archive(name, archive_name, "0.0.1" if name == wrong else provision.ENGINES[name]["version"])

    monkeypatch.setattr(provision, "verified_download", download)
    if wrong:
        with pytest.raises(provision.ProvisionError, match=f"{wrong}-version"):
            installer.install(tmp_path / "bin")
        return
    installer.install(tmp_path / "bin")
    assert sorted(name for name, _ in downloads) == ["sing-box", "xray"]
    for name, url in downloads:
        assert provision.ENGINES[name]["version"] in url
        assert stat.S_IMODE((tmp_path / "bin" / name).stat().st_mode) == 0o755
