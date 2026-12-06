"""Sign an unsigned .mpp offline with the personal Manager's Ed25519 PEM key."""
import argparse
import base64
import hashlib
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


def sign(source, destination, key, openssl):
    if destination.exists():
        raise FileExistsError(destination)
    # Work on a private copy. Readers of the destination only see a completed bundle.
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "bundle.mpp"
        shutil.copyfile(source, staged)
        with zipfile.ZipFile(staged) as archive:
            if archive.comment:
                raise ValueError("The input bundle already has a ZIP comment")
        with staged.open("rb") as stream:
            stream.seek(-22, os.SEEK_END)
            if stream.read(4) != b"PK\x05\x06":
                raise ValueError("Expected a ZIP end record without a comment")
            stream.seek(0)
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        public_der = subprocess.check_output(
            [openssl, "pkey", "-in", key, "-pubout", "-outform", "DER"]
        )
        if len(public_der) != 44 or public_der[:12] != bytes.fromhex("302a300506032b6570032100"):
            raise ValueError("An Ed25519 key is required")
        message = Path(temp) / "message"
        message.write_bytes(b"MorpheSig1" + digest.digest())
        signature = subprocess.check_output(
            [openssl, "pkeyutl", "-sign", "-rawin", "-inkey", key, "-in", message]
        )
        comment = b" ".join((b"MorpheSig1", base64.b64encode(public_der[12:]), base64.b64encode(signature)))
        with staged.open("r+b") as stream:
            stream.seek(-2, os.SEEK_END)
            stream.write(len(comment).to_bytes(2, "little"))
            stream.write(comment)
        os.link(staged, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("unsigned", type=Path)
    parser.add_argument("signed", type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--openssl", default="openssl")
    args = parser.parse_args()
    sign(args.unsigned, args.signed, args.key, args.openssl)
