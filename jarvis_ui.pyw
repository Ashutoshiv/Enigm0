"""Deprecated ENIGM0 Tk interface entrypoint.

This legacy UI predates the shared approval panel and process lifecycle.
It is intentionally disabled rather than providing a second, incomplete
execution/approval surface. Use the Linux API and React frontend instead.
"""


def main() -> int:
    print(
        "[!] The legacy Tk interface (jarvis_ui.pyw) is retired and "
        "cannot start ENIGM0."
    )
    print(
        "[*] Start the supported Linux runtime with "
        "'.venv/bin/python api_server.py'."
    )
    print(
        "[*] In another terminal, start the frontend with "
        "'cd frontend && npm run dev'."
    )
    print(
        "[*] The supported frontend uses the shared API approval workflow "
        "and process-level instance lock."
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
