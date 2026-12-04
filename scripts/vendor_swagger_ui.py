# SPDX-License-Identifier: AGPL-3.0-only
"""Vendor the pinned npm tarball; externalize CSS images for our domain-only CSP.

Download https://registry.npmjs.org/swagger-ui-dist/-/swagger-ui-dist-5.33.1.tgz
then run: python3 scripts/vendor_swagger_ui.py /path/to/swagger-ui-dist-5.33.1.tgz
"""
import base64
import hashlib
import io
from pathlib import Path
import re
import sys
import tarfile
from urllib.parse import unquote_to_bytes

VERSION = "5.33.1"
INTEGRITY = "sha512-H872wWkA53bFIsGgi7OWgmq+CRWw3nFQGdJWRqOB9wNwTm6e5ol34+qPDkV4AJlK+gglM2EsJiOOzsGsEGbluA=="
DESTINATION = Path(__file__).resolve().parents[1] / "app/static/vendor/swagger-ui"


def vendor(archive):
    data = Path(archive).read_bytes()
    actual = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if actual != INTEGRITY:
        raise ValueError("Swagger UI archive integrity mismatch")
    DESTINATION.mkdir(parents=True, exist_ok=True)

    def image_url(match):
        value = match[1].strip().strip('"\'')
        value = re.sub(r'\\(["\\])', r'\1', value)
        if not value.startswith("data:image/"):
            raise ValueError("Unexpected Swagger UI CSS URL")
        header, encoded = value.split(",", 1)
        extension = {"image/svg+xml": "svg", "image/png": "png", "image/jpeg": "jpg"}[header[5:].split(";")[0]]
        content = base64.b64decode(encoded) if ";base64" in header else unquote_to_bytes(encoded)
        name = "image-" + hashlib.sha256(content).hexdigest()[:16] + "." + extension
        (DESTINATION / name).write_bytes(content)
        return 'url("' + name + '")'

    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as package:
        for name in ["swagger-ui-bundle.js", "swagger-ui.css", "LICENSE", "NOTICE", "swagger-ui-bundle.js.LICENSE.txt"]:
            content = package.extractfile("package/" + name).read()
            if name.endswith(".css"):
                css = re.sub(r'url\(((?:"(?:\\.|[^"\\])*"|\'[^\']*\'|[^)])*)\)', image_url, content.decode())
                css = re.sub(r'/\*# sourceMappingURL=.*?\*/', '', css)
                content = ("/* Modified: embedded images externalized for domain-only CSP. */\n" + css).encode()
            (DESTINATION / name).write_bytes(content)
    (DESTINATION / "VERSION").write_text(
        f"swagger-ui-dist {VERSION}\n"
        f"Source: https://registry.npmjs.org/swagger-ui-dist/-/swagger-ui-dist-{VERSION}.tgz\n"
        f"Integrity: {INTEGRITY}\n"
        "License: Apache-2.0; bundled dependencies: swagger-ui-bundle.js.LICENSE.txt\n"
        "Modification: CSS data images extracted to local files; source map comment removed.\n"
        "Reproduce: python3 scripts/vendor_swagger_ui.py /path/to/pinned-archive.tgz\n"
    )


if __name__ == "__main__":
    vendor(sys.argv[1])
