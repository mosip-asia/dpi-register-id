"""MOSIP identity document fields for Sandbox Kit enrolment.

Field names match MOSIP's default identity schema (version 0.1). Blank optional
values are omitted so MOSIP does not pattern-check empty strings.
``individualBiometrics`` is a document, not one of these fields.
"""

from __future__ import annotations

from typing import Any

# Emission order when every optional value is present. Kit Masterdata schema 0.1.
IDENTITY_FIELDS: tuple[str, ...] = (
    "IDSchemaVersion",
    "UIN",
    "fullName",
    "dateOfBirth",
    "gender",
    "phone",
    "email",
    "addressLine1",
    "addressLine2",
    "addressLine3",
    "region",
    "province",
    "city",
    "zone",
    "postalCode",
    "referenceIdentityNumber",
)

# Kit mosip.kernel.idobjectvalidator.mandatory-attributes.id-repository.new-registration
MANDATORY_IDENTITY_FIELDS: tuple[str, ...] = (
    "IDSchemaVersion",
    "UIN",
    "fullName",
    "dateOfBirth",
    "gender",
    "addressLine1",
    "region",
    "province",
    "city",
    "zone",
)

_LANGUAGE_FIELDS = frozenset(
    {
        "fullName",
        "gender",
        "addressLine1",
        "addressLine2",
        "addressLine3",
        "region",
        "province",
        "city",
        "zone",
    }
)

SCHEMA_VERSION = 0.1


def _language(value: str) -> list[dict[str, str]]:
    return [{"language": "eng", "value": value}]


def mosip_date(value: str) -> str:
    """MOSIP stores a birth date as yyyy/MM/dd. The portal sends yyyy-MM-dd."""
    text = (value or "").strip()
    if len(text) >= 10 and text[4] in "-/" and text[7] in "-/":
        return f"{text[0:4]}/{text[5:7]}/{text[8:10]}"
    return text


def build_identity(
    *,
    uin: str,
    full_name: str,
    date_of_birth: str,
    gender: str,
    email: str | None,
    phone: str = "",
    address_line1: str = "",
    address_line2: str = "",
    address_line3: str = "",
    region: str = "",
    province: str = "",
    city: str = "",
    zone: str = "",
    postal_code: str = "",
    reference_identity_number: str = "",
) -> dict[str, Any]:
    """Return an identity object. Empty optional values are left out."""
    raw: dict[str, str] = {
        "UIN": uin,
        "fullName": full_name,
        "dateOfBirth": mosip_date(date_of_birth),
        "gender": gender,
        "phone": phone,
        "email": email or "",
        "addressLine1": address_line1,
        "addressLine2": address_line2,
        "addressLine3": address_line3,
        "region": region,
        "province": province,
        "city": city,
        "zone": zone,
        "postalCode": postal_code,
        "referenceIdentityNumber": reference_identity_number,
    }
    identity: dict[str, Any] = {"IDSchemaVersion": SCHEMA_VERSION}
    for field in IDENTITY_FIELDS:
        if field == "IDSchemaVersion":
            continue
        value = raw[field]
        if not value and field not in MANDATORY_IDENTITY_FIELDS:
            continue
        identity[field] = _language(value) if field in _LANGUAGE_FIELDS else value
    return identity
