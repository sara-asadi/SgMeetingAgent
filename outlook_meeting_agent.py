#!/usr/bin/env python3
"""Natural language → LLM → Outlook calendar on mail.systemgroup.net."""

import json
import os
import sys

from dotenv import load_dotenv

from exchange import create_event
from llm_providers import describe_active_provider, parse_meeting

load_dotenv()


def run(user_text: str, *, dry_run: bool = False) -> str:
    details = parse_meeting(user_text)

    if details.get("missing_info"):
        return (
            f"Need more info: {', '.join(details['missing_info'])}\n\n"
            f"{json.dumps(details, indent=2)}"
        )
    if dry_run:
        return json.dumps(details, indent=2)

    item = create_event(details)
    owa = os.environ.get("OWA_URL", "https://mail.systemgroup.net/owa")
    return (
        f"Created: {item.subject}\n"
        f"{details['start_datetime']} – {details['end_datetime']} ({details['timezone']})\n"
        f"{owa}"
    )


def main() -> None:
    dry = "--dry-run" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--dry-run"]

    if args:
        print(run(" ".join(args), dry_run=dry))
        return

    print(f"Meeting agent ({describe_active_provider()}). Ctrl+C to quit.\n")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if line:
            try:
                print(run(line, dry_run=dry))
            except Exception as e:
                print(f"Error: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
