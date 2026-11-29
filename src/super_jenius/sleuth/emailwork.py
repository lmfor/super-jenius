"""Patterns are candidates. They become a found email only when something confirms them.

Confirmation is the address printed on the site, or a verifier API saying valid.
Raw SMTP on port 25 is not attempted. It is blocked from most hosts and it
annoys mail servers.
"""

from __future__ import annotations

import asyncio
import re

import dns.resolver

from super_jenius.sleuth.models import SourceEvent

PATTERNS = (
    "{first}.{last}",
    "{first}{last}",
    "{fi}{last}",
    "{fi}.{last}",
    "{first}",
    "{first}_{last}",
    "{first}{li}",
)


def split_name(name: str) -> tuple[str, str] | None:
    tokens = [token for token in re.findall(r"[A-Za-z][A-Za-z'\-]+", name) if token.lower() not in {"jr", "sr", "ii", "iii", "iv"}]
    if len(tokens) < 2:
        return None
    return tokens[0], tokens[-1]


def candidate_addresses(name: str, domain: str) -> list[str]:
    parts = split_name(name)
    if parts is None or not domain:
        return []
    first, last = parts[0].lower(), parts[1].lower()
    values = {
        "first": first,
        "last": last,
        "fi": first[0],
        "li": last[0],
    }
    domain = domain.lower().removeprefix("www.")
    found: list[str] = []
    for pattern in PATTERNS:
        local = pattern.format(**values)
        email = f"{local}@{domain}"
        if email not in found:
            found.append(email)
    return found


def domain_accepts_mail(domain: str) -> bool | None:
    """True when MX (or, failing that, an A record) exists. None when DNS failed."""
    resolver = dns.resolver.Resolver()
    resolver.lifetime = 6
    try:
        answers = resolver.resolve(domain, "MX")
        return len(list(answers)) > 0
    except (dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
        return False
    except dns.resolver.NoAnswer:
        try:
            resolver.resolve(domain, "A")
            return True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            return False
        except dns.exception.DNSException:
            return None
    except dns.exception.DNSException:
        return None


async def mail_status(domain: str) -> bool | None:
    return await asyncio.to_thread(domain_accepts_mail, domain)


def pattern_event(candidates: list[str], mx: bool | None, promoted: bool) -> SourceEvent:
    event = SourceEvent(source="email_patterns", calls=1)
    if mx is False:
        event.error = None
        event.partials = 0
        return event
    if candidates and mx:
        event.partials = 1
    if promoted:
        event.hits = 1
        event.fields = 1
    return event
