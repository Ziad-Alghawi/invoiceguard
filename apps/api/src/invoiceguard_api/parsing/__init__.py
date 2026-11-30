"""Deterministic e-invoice reader (ADR-005): XRechnung UBL/CII and ZUGFeRD 2.x / Factur-X.

Pure functions with no database access. Invoice content is untrusted data throughout.
"""

from invoiceguard_api.models import SourceType
from invoiceguard_api.parsing import cii, ubl
from invoiceguard_api.parsing.model import (
    Address,
    Exemption,
    InvalidInvoice,
    NoEmbeddedXml,
    ParsedInvoice,
    ParsedLine,
    ParseError,
    TaxDetails,
    UnsupportedFormat,
    VatBreakdown,
)
from invoiceguard_api.parsing.pdf import extract_xml
from invoiceguard_api.parsing.profile import NOT_AN_INVOICE, Profile, detect_profile
from invoiceguard_api.parsing.safe_xml import parse_xml

ZUGFERD_1_TAG = "{urn:ferd:CrossIndustryDocument:invoice:1p0}CrossIndustryDocument"
# The root tag comes from the file; keep it short in the reason shown to users.
MAX_TAG_IN_REASON = 120

__all__ = [
    "NOT_AN_INVOICE",
    "Address",
    "Exemption",
    "InvalidInvoice",
    "NoEmbeddedXml",
    "ParseError",
    "ParsedInvoice",
    "ParsedLine",
    "Profile",
    "TaxDetails",
    "UnsupportedFormat",
    "VatBreakdown",
    "detect_profile",
    "invoice_xml",
    "parse_invoice",
    "read_invoice_xml",
]


def parse_invoice(content: bytes, source_type: SourceType) -> ParsedInvoice:
    """Read an uploaded file; raises ParseError subclasses or NoEmbeddedXml (plain PDF)."""
    return read_invoice_xml(invoice_xml(content, source_type))


def invoice_xml(content: bytes, source_type: SourceType) -> bytes:
    """The e-invoice XML of an uploaded file: the file itself, or the XML embedded in a PDF."""
    return extract_xml(content) if source_type is SourceType.PDF else content


def read_invoice_xml(xml: bytes) -> ParsedInvoice:
    """Read e-invoice XML (CII or UBL); raises ParseError subclasses."""
    root = parse_xml(xml)
    if root.tag == cii.ROOT_TAG:
        return cii.read(root)
    if root.tag == ubl.ROOT_TAG:
        return ubl.read(root)
    if root.tag == ubl.CREDIT_NOTE_TAG:
        raise UnsupportedFormat("UBL credit notes are not supported yet.")
    if root.tag == ZUGFERD_1_TAG:
        raise UnsupportedFormat(
            "ZUGFeRD 1.0 is not supported (superseded by ZUGFeRD 2 in 2019). "
            "Ask the supplier for ZUGFeRD 2.x, Factur-X or XRechnung."
        )
    tag = str(root.tag)[:MAX_TAG_IN_REASON]
    raise UnsupportedFormat(f"Unknown invoice format (root element {tag}).")
