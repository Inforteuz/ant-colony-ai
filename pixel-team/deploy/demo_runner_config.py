"""Generate the administrator-owned staging manifest for an existing Studio project."""

import argparse
import json
import re


def demo_configuration(
    project_id,
    script="/opt/pixel-team/current/deploy/demo_site.py",
    interpreter="/usr/bin/python3",
):
    return {
        "projects": {
            project_id: {
                "name": "Statik sahifa · staging",
                "preview": True,
                "actions": {
                    command: {
                        "title": title,
                        "role": role,
                        "argv": [interpreter, script, command],
                        "accepts_source": command == "prepare",
                    }
                    for command, title, role in (
                        ("prepare", "Manbani tayyorlash", "developer"),
                        ("test", "QA tekshiruvi", "qa"),
                        ("build", "Build tayyorlash", "devops"),
                        ("publish", "Staging’ga chiqarish", "devops"),
                        ("rollback", "Oldingi relizni tiklash", "devops"),
                    )
                },
            },
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", args.project_id):
        parser.error("Expected a Studio project ID")
    print(json.dumps(demo_configuration(args.project_id), ensure_ascii=False, indent=2))
