"""Sentences the desktop screen shows. The why-line is one constant."""

from __future__ import annotations

from white_cliff.disclaimer import DISCLAIMER

SEC_WHY = (
    "The SEC asks programs that download filings from sec.gov to include a name "
    "and email with each request. White Cliff keeps yours only on this computer "
    "and sends them only to sec.gov, with each request. We never see them. "
    "You can change or erase them at any time."
)

NO_INTERNET = (
    "Could not reach sec.gov — White Cliff could not download filings right now because "
    "the internet connection appears offline or sec.gov did not respond. "
    "Your name and email stay saved on this computer."
)
SEC_CERT = "White Cliff could not confirm the connection to sec.gov. Try again."
SEC_REFUSED = "sec.gov did not accept the name and email. Check them and try again."
NO_MATCH = "No company on the SEC list matches that."
CLOSE_INTRO = "No exact match. These names are on the SEC list."
SEVERAL = "Several companies on the SEC list match. Pick one."
NO_10KQ = "That company has no 10-K or 10-Q on the SEC list."
BUSY = "sec.gov is busy. Wait a moment and try again."
CANNOT_EXPLAIN = "White Cliff cannot explain this filing."
ENTER_BOTH = "Enter your name and a full email address."
SEC_ODD = "sec.gov did not answer. Try again."
EMPTY_QUERY = "Enter a company name or ticker."
ONLY_SEC = "White Cliff only contacts sec.gov."
REFUSED = "White Cliff did not accept that request."
LOOKING = "Looking this up…"
FETCHING = "Fetching SEC filings from sec.gov"
TRENDS = "Calculating 5-year trends and margins…"
READY = "Ready — building plain-English summary"
FINDING = FETCHING
FILING_LIST = TRENDS
READING = READY
READING_PRIOR = READY
HOME_HEADING = "Understand a public company's filings"
HOME_LEAD = (
    "Enter a US public company name or ticker to read its 3–5 year sales, profit, "
    "cash flow, debt, and key risks in plain English."
)
HOME_EXAMPLES = "Or start with one of these examples:"
QUIT = "Quit White Cliff"
QUIT_DONE = "White Cliff is closed. You can close this tab."
QUIT_AGAIN = "To use it again, open White Cliff the same way as before."
CLOSED = f"{QUIT_DONE} {QUIT_AGAIN}"

__all__ = [
    "BUSY",
    "CANNOT_EXPLAIN",
    "CLOSE_INTRO",
    "DISCLAIMER",
    "EMPTY_QUERY",
    "CLOSED",
    "ENTER_BOTH",
    "FILING_LIST",
    "FETCHING",
    "FINDING",
    "HOME_EXAMPLES",
    "HOME_HEADING",
    "HOME_LEAD",
    "LOOKING",
    "READY",
    "READING",
    "READING_PRIOR",
    "TRENDS",
    "NO_10KQ",
    "NO_INTERNET",
    "NO_MATCH",
    "SEC_CERT",
    "SEC_REFUSED",
    "ONLY_SEC",
    "QUIT",
    "QUIT_AGAIN",
    "QUIT_DONE",
    "REFUSED",
    "SEC_ODD",
    "SEC_WHY",
    "SEVERAL",
]
