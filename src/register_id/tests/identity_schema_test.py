"""The enrol identity document matches Sandbox Kit MOSIP schema 0.1."""

import json
import re
from pathlib import Path

from register_id.identity_schema import build_identity

_MANDATORY_FIELDS = Path(__file__).parent / "fixtures" / "identity-required.json"
_MOSIP_DATE = re.compile(r"^\d{4}/\d{2}/\d{2}$")


def _base(**overrides):
    payload = {
        "uin": "1234567890",
        "full_name": "Ada Lovelace",
        "date_of_birth": "1990-12-10",
        "gender": "Female",
        "email": "ada@example.com",
        "phone": "0812345678",
        "address_line1": "1 Register Road",
        "address_line2": "",
        "address_line3": "",
        "region": "Bangkok",
        "province": "Bangkok",
        "city": "Pathum Wan",
        "zone": "1",
        "postal_code": "10330",
        "reference_identity_number": "1234567890",
    }
    payload.update(overrides)
    return build_identity(**payload)


def test_identity_document_has_the_kit_mandatory_fields():
    mandatory = json.loads(_MANDATORY_FIELDS.read_text(encoding="utf-8"))
    identity = _base()
    assert [key for key in identity if key in set(mandatory)] == mandatory
    assert len(mandatory) == 10
    assert identity["IDSchemaVersion"] == 0.1
    assert _MOSIP_DATE.fullmatch(identity["dateOfBirth"])
    assert identity["dateOfBirth"] == "1990/12/10"
    assert identity["gender"] == [{"language": "eng", "value": "Female"}]
    assert identity["fullName"] == [{"language": "eng", "value": "Ada Lovelace"}]
    assert identity["phone"] == "0812345678"
    assert identity["email"] == "ada@example.com"
    assert identity["postalCode"] == "10330"
    assert identity["referenceIdentityNumber"] == "1234567890"
    assert "faceImage" not in identity
    assert "individualBiometrics" not in identity


def test_blank_optional_address_lines_are_omitted():
    identity = _base(address_line2="", address_line3="")
    assert "addressLine2" not in identity
    assert "addressLine3" not in identity


def test_filled_optional_address_lines_are_kept():
    identity = _base(address_line2="Floor 2", address_line3="Room 3")
    assert identity["addressLine2"] == [{"language": "eng", "value": "Floor 2"}]
    assert identity["addressLine3"] == [{"language": "eng", "value": "Room 3"}]
