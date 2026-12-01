"""Facts taken from SEC Release No. 34-70694.

Primary source:
    U.S. Securities and Exchange Commission
    Securities Exchange Act of 1934, Release No. 70694 (October 16, 2013)
    Administrative Proceeding File No. 3-15570
    In the Matter of Knight Capital Americas LLC

Each fact below cites the paragraph it comes from, so the JSON output keeps
SEC numbers and model assumptions apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PROVENANCE_SEC_VERIFIED = "sec_34_70694_verified"
PROVENANCE_ASSUMED_PARAM = "assumed_model_param"


@dataclass(frozen=True)
class VerifiedFact:
    """Single factual datum verified from SEC Release No. 34-70694."""

    value: Any
    unit: str
    provenance: str
    source: str
    paragraphs: str
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "unit": self.unit,
            "provenance": self.provenance,
            "source": self.source,
            "paragraphs": self.paragraphs,
            "note": self.note,
        }


SEC_SOURCE_CITATION = (
    "SEC Release No. 34-70694 (Oct 16, 2013), File No. 3-15570, "
    "In the Matter of Knight Capital Americas LLC"
)

# Core structural and timeline constants from SEC Release No. 34-70694
SMARS_SERVER_COUNT = 8
DEPLOYED_SERVERS_INITIAL = 7
SKIPPED_SERVER_ID = 8

DEPLOYMENT_START_DATE = "2012-07-27"
INCIDENT_DATE = "2012-08-01"

POWER_PEG_DISCONTINUED_YEAR = 2003
CUMULATIVE_QTY_MOVED_YEAR = 2005
RLP_FLAG_REUSED_YEAR = 2012

PRE_OPEN_EMAIL_START_EDT = "08:01"
MARKET_OPEN_EDT = "09:30"
INCIDENT_DURATION_MINUTES = 45
# Modeled approximate cutoff (09:30 + 45 min); SEC Release 34-70694 para 17
# reports "approximately 45 minutes" without an exact shutdown clock stamp.
MODELED_APPROX_SHUTDOWN_EDT = "10:15"

PRE_OPEN_WARNING_EMAIL_COUNT = 97
PRE_OPEN_WARNING_MESSAGE = "Power Peg disabled"

SEC_RUNAWAY_PARENT_ORDERS = 212
SEC_TOTAL_EXECUTIONS_MIN = 4_000_000
SEC_AFFECTED_STOCKS_TOTAL = 154
SEC_AFFECTED_STOCKS_NET_LONG = 80
SEC_AFFECTED_STOCKS_NET_SHORT = 74
SEC_TOTAL_SHARES_MIN = 397_000_000
SEC_NET_LONG_POSITION_USD = 3_500_000_000.0
SEC_NET_SHORT_POSITION_USD = 3_150_000_000.0
SEC_REALIZED_LOSS_MIN_USD = 460_000_000.0
SEC_CIVIL_PENALTY_USD = 12_000_000.0

# Simulator bitmask representation of the repurposed SMARS flag (SEC para 13:
# new RLP code repurposed a flag set to "yes" that previously activated Power Peg).
RLP_FLAG_BIT = 0x01
LEGACY_POWER_PEG_FLAG_BIT = 0x01


def get_sec_verified_facts() -> dict[str, dict[str, Any]]:
    """Return the SEC Release No. 34-70694 facts, each with its paragraph citation."""
    facts = {
        "incident_date": VerifiedFact(
            value=INCIDENT_DATE,
            unit="ISO-8601 date",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="Date NYSE Retail Liquidity Program (RLP) launched and SMARS malfunctioned.",
        ),
        "deployment_start_date": VerifiedFact(
            value=DEPLOYMENT_START_DATE,
            unit="ISO-8601 date",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="15",
            note=(
                "Date Knight began deploying the new RLP code across SMARS servers "
                "in stages ahead of the August 1, 2012 launch."
            ),
        ),
        "smars_server_count": VerifiedFact(
            value=SMARS_SERVER_COUNT,
            unit="servers",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="15",
            note="Total production servers running SMARS (Knight's automated equity order router).",
        ),
        "servers_updated_before_open": VerifiedFact(
            value=DEPLOYED_SERVERS_INITIAL,
            unit="servers",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="15",
            note=(
                "Technician copied new RLP code to 7 of 8 servers and missed 1 server; "
                "no second technician reviewed the deployment and no written review "
                "procedures existed."
            ),
        ),
        "power_peg_discontinued_year": VerifiedFact(
            value=POWER_PEG_DISCONTINUED_YEAR,
            unit="year",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="14",
            note="Year Knight stopped using legacy Power Peg while leaving dead code in SMARS.",
        ),
        "cumulative_quantity_moved_year": VerifiedFact(
            value=CUMULATIVE_QTY_MOVED_YEAR,
            unit="year",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="14, 16",
            note=(
                "Year Knight moved the cumulative-quantity function to an earlier point "
                "in SMARS code without retesting Power Peg (para 14), so Power Peg kept "
                "routing child orders after parent orders were filled (para 16)."
            ),
        ),
        "repurposed_flag_year": VerifiedFact(
            value=RLP_FLAG_REUSED_YEAR,
            unit="year",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="13",
            note=(
                "New RLP code repurposed a flag (set to 'yes') formerly used to activate "
                "Power Peg; this simulator represents that flag as bitmask 0x01."
            ),
        ),
        "pre_open_warning_emails": VerifiedFact(
            value=PRE_OPEN_WARNING_EMAIL_COUNT,
            unit="emails",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="19",
            note=(
                "Starting at approximately 8:01 a.m. EDT, an internal Knight system "
                "generated 97 automated emails referencing SMARS and identifying an "
                "error ('Power Peg disabled'), sent to a group of Knight personnel who "
                "generally did not review them when received."
            ),
        ),
        "pre_open_customer_order_receipt": VerifiedFact(
            value=SEC_RUNAWAY_PARENT_ORDERS,
            unit="parent_orders",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="21",
            note=(
                "Knight received the 212 customer parent orders prior to market open "
                "for participation in opening auctions."
            ),
        ),
        "incident_start_edt": VerifiedFact(
            value=f"{MARKET_OPEN_EDT} EDT",
            unit="time",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="Market open when SMARS began routing child orders for the 212 parent orders.",
        ),
        "incident_duration_minutes_approx": VerifiedFact(
            value=INCIDENT_DURATION_MINUTES,
            unit="minutes",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note=(
                "Approximately 45 minutes of erroneous routing starting at 09:30 AM EDT; "
                "the 10:15 AM EDT cutoff used in the simulator is a modeled approximate endpoint."
            ),
        ),
        "rollback_uninstalled_seven_servers": VerifiedFact(
            value=DEPLOYED_SERVERS_INITIAL,
            unit="servers",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="27",
            note=(
                "In an attempt to address the problem, Knight uninstalled the new RLP "
                "code from the 7 servers where it had been deployed correctly, worsening "
                "the problem by causing additional incoming parent orders to activate "
                "Power Peg on those servers."
            ),
        ),
        "runaway_parent_orders": VerifiedFact(
            value=SEC_RUNAWAY_PARENT_ORDERS,
            unit="parent_orders",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="212 customer parent orders processed by the defective Power Peg code.",
        ),
        "total_executions_reported": VerifiedFact(
            value=SEC_TOTAL_EXECUTIONS_MIN,
            unit="executions",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="More than 4 million executions resulting from the 212 parent orders.",
        ),
        "affected_stocks_total": VerifiedFact(
            value=SEC_AFFECTED_STOCKS_TOTAL,
            unit="stocks",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="154 stocks affected: 80 net long and 74 net short.",
        ),
        "affected_stocks_net_long": VerifiedFact(
            value=SEC_AFFECTED_STOCKS_NET_LONG,
            unit="stocks",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="80 stocks with unwanted net long positions.",
        ),
        "affected_stocks_net_short": VerifiedFact(
            value=SEC_AFFECTED_STOCKS_NET_SHORT,
            unit="stocks",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="74 stocks with unwanted net short positions.",
        ),
        "total_shares_reported": VerifiedFact(
            value=SEC_TOTAL_SHARES_MIN,
            unit="shares",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="More than 397 million shares traded in approximately 45 minutes.",
        ),
        "net_long_position_usd": VerifiedFact(
            value=SEC_NET_LONG_POSITION_USD,
            unit="USD",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="Approximately $3.5 billion net long position accumulated across 80 stocks.",
        ),
        "net_short_position_usd": VerifiedFact(
            value=SEC_NET_SHORT_POSITION_USD,
            unit="USD",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="Approximately $3.15 billion net short position accumulated across 74 stocks.",
        ),
        "realized_loss_usd": VerifiedFact(
            value=SEC_REALIZED_LOSS_MIN_USD,
            unit="USD",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="1, 17",
            note="Realized loss exceeding $460 million on the unwanted positions.",
        ),
        "sec_civil_penalty_usd": VerifiedFact(
            value=SEC_CIVIL_PENALTY_USD,
            unit="USD",
            provenance=PROVENANCE_SEC_VERIFIED,
            source=SEC_SOURCE_CITATION,
            paragraphs="Order IV",
            note="Exchange Act Rule 15c3-5 (Market Access Rule) civil money penalty.",
        ),
    }
    return {k: v.to_dict() for k, v in facts.items()}
