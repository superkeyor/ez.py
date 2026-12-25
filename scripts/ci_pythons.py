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


def latest_version():
    """Return the newest stable Python that uv can install."""
    output = subprocess.run(
        ["uv", "python", "list", "--only-downloads", "--output-format", "json"],
        capture_output=True, text=True, check=True,
    ).stdout
    stable = [item["version_parts"] for item in json.loads(output)
              if item["implementation"] == "cpython" and item["version"].replace(".", "").isdigit()]
    newest = max((parts["major"], parts["minor"]) for parts in stable)
    return "%d.%d" % newest


def jobs(default, latest):
    """List one job per system and version; versions newer than the default may fail."""
    def number(version):
        return tuple(map(int, version.split(".")[:2]))
    versions = [(default, False)] + ([(latest, True)] if number(latest) > number(default) else [])
    return [{"os": system, "python": version, "optional": optional}
            for version, optional in versions for system in SYSTEMS]


def main():
    parser = argparse.ArgumentParser(
        description="Print the test workflow's jobs as JSON.",
        epilog="EZ_PYTHON_DEFAULT overrides the default version, as it does for ez_install_uv.",
    )
    parser.parse_args()
    default = os.environ.get("EZ_PYTHON_DEFAULT") or default_version(datetime.date.today())
    print(json.dumps(jobs(default, latest_version())))


if __name__ == "__main__":
    main()
