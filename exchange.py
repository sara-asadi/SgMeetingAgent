"""Exchange EWS: connect and create calendar events."""

from __future__ import annotations

import os
import ssl
from datetime import datetime
from typing import Any

import urllib3
from exchangelib import (
    Account,
    Attendee,
    CalendarItem,
    Configuration,
    Credentials,
    DELEGATE,
    EWSDateTime,
    EWSTimeZone,
    Mailbox,
)
from exchangelib.protocol import BaseProtocol
from exchangelib.transport import BASIC, NTLM
from requests.adapters import HTTPAdapter
from urllib3.util.ssl_ import create_urllib3_context

EWS_URL = os.environ.get("EWS_URL", "https://mail.systemgroup.net/EWS/Exchange.asmx")


class _ExchangeAdapter(HTTPAdapter):
    def __init__(self, *, verify: bool, **kw):
        self._verify = verify
        super().__init__(**kw)

    def init_poolmanager(self, *a, **kw):
        ctx = create_urllib3_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        if not self._verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        kw["ssl_context"] = ctx
        return super().init_poolmanager(*a, **kw)

    def cert_verify(self, conn, url, verify, cert):
        super().cert_verify(conn, url, verify=self._verify, cert=cert)

    def get_connection_with_tls_context(self, request, verify, proxies=None, cert=None):
        return super().get_connection_with_tls_context(
            request=request, verify=self._verify, proxies=proxies, cert=cert
        )


def _setup_transport() -> None:
    verify = os.environ.get("EXCHANGE_SSL_VERIFY", "true").lower() not in (
        "0",
        "false",
        "no",
    )

    class _A(_ExchangeAdapter):
        def __init__(self, **kw):
            super().__init__(verify=verify, **kw)

    BaseProtocol.HTTP_ADAPTER_CLS = _A
    if not verify:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def get_account() -> Account:
    email, password = os.environ.get("EXCHANGE_EMAIL"), os.environ.get("EXCHANGE_PASSWORD")
    if not email or not password:
        raise RuntimeError("Set EXCHANGE_EMAIL and EXCHANGE_PASSWORD in .env")

    auth = os.environ.get("EXCHANGE_AUTH_TYPE", "NTLM").upper()
    auth_type = NTLM if auth == "NTLM" else BASIC if auth in ("BASIC", "HTTP") else None
    if auth_type is None:
        raise RuntimeError("EXCHANGE_AUTH_TYPE must be NTLM or BASIC")

    _setup_transport()
    config = Configuration(
        service_endpoint=EWS_URL,
        credentials=Credentials(email, password),
        auth_type=auth_type,
    )
    return Account(email, config=config, autodiscover=False, access_type=DELEGATE)


def _dt(value: str, tz_name: str) -> EWSDateTime:
    try:
        tz = EWSTimeZone(tz_name)
    except Exception:
        tz = EWSTimeZone(os.environ.get("DEFAULT_TIMEZONE", "Asia/Tehran"))
    d = datetime.fromisoformat(value)
    return EWSDateTime(d.year, d.month, d.day, d.hour, d.minute, d.second, tzinfo=tz)


def create_event(details: dict[str, Any]) -> CalendarItem:
    account = get_account()
    tz_name = details["timezone"]
    item = CalendarItem(
        folder=account.calendar,
        subject=details["subject"],
        body=details.get("body") or "",
        start=_dt(details["start_datetime"], tz_name),
        end=_dt(details["end_datetime"], tz_name),
        required_attendees=[
            Attendee(mailbox=Mailbox(email_address=e))
            for e in details.get("attendee_emails", [])
        ],
    )
    if details.get("location", "").strip():
        item.location = details["location"].strip()
    item.save(send_meeting_invitations="SendToAllAndSaveCopy")
    return item
