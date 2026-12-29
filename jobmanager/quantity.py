"""Is this a believable quantity? New job, Batch add and the tools that take serials ask before they take anything.

A scanner types into whichever box has the cursor, so a barcode can land in Quantity. Serials taken by mistake can
never be given back, and the files for billions of labels would keep the host PC writing for days."""
import re

MOST_LABELS = 9_999_999          # one job. Anything longer is refused, never asked about
ASK_ABOVE = 500_000              # labels in one job, overage included. Settings > Shared settings changes it


def looks_like_barcode(value, number: int) -> bool:
    """11 digits or more. A UPC keeps its leading zeros as text and loses them as a number, so both are looked at."""
    return number >= 10 ** 10 or bool(re.fullmatch(r"\d{11,}", str(value).strip()))


def problem(value, number, most=MOST_LABELS):
    """Why this can't be a quantity, or None. value: as entered; number: what it was read as (None for blank)."""
    if number is None:
        return None
    if looks_like_barcode(value, number):
        return f"{str(value).strip()[:40]} looks like a UPC, not a quantity."
    if most and number > most:
        return f"{number:,} is too many labels for one job. The most is {most:,}."
    return None
