"""Choose the Python versions that the test workflow runs."""

import argparse
import datetime
import json
import os
import subprocess


SYSTEMS = ("ubuntu-latest", "macos-latest", "windows-latest")


def default_version(today):
    """Return the newest Python that is at least 6 months old, assuming a release every October.

    Keep this rule the same as ez_install_uv in ~/.bash_profile, which picks the Python for new environments.
    """
    months = today.year * 12 + today.month - (2025 * 12 + 10)
    return f"3.{14 + max(0, (months - 6) // 12)}"


def newest_versions():
    """Return the newest stable Python that uv can install, and the release candidate of the next one or None.

    Earlier previews are left out: most packages have no ready-made version for them yet.
    """
    output = subprocess.run(
        ["uv", "python", "list", "--only-downloads", "--output-format", "json"],
        capture_output=True, text=True, check=True,
    ).stdout
    found = [(item["version_parts"]["major"], item["version_parts"]["minor"], item["version"])
             for item in json.loads(output) if item["implementation"] == "cpython"]
    newest = max((major, minor) for major, minor, version in found if version.replace(".", "").isdigit())
    candidates = [version for major, minor, version in found if (major, minor) > newest and "rc" in version]
    return "%d.%d" % newest, max(candidates, default=None)


def jobs(default, latest, candidate=None):
    """List one job per system and version; versions newer than the default may fail."""
    def number(version):
        return tuple(map(int, version.split(".")[:2]))
    versions = [(default, False)] + [(version, True) for version in (latest, candidate) if version and number(version) > number(default)]
    return [{"os": system, "python": version, "optional": optional}
            for version, optional in versions for system in SYSTEMS]


def main():
    parser = argparse.ArgumentParser(
        description="Print the test workflow's jobs as JSON.",
        epilog="EZ_PYTHON_DEFAULT overrides the default version, as it does for ez_install_uv.",
    )
    parser.parse_args()
    default = os.environ.get("EZ_PYTHON_DEFAULT") or default_version(datetime.date.today())
    print(json.dumps(jobs(default, *newest_versions())))


if __name__ == "__main__":
    main()
