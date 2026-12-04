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


def read_identity(identity: dict[str, Any]) -> dict[str, str]:
    """
    The schema fields of a stored identity as plain text, for the citizen's own page.

    A language field is a list of {language, value}; the first value is used.
    A missing field is left out.
    """
    fields: dict[str, str] = {}
    for field in IDENTITY_FIELDS:
        if field == "IDSchemaVersion":
            continue
        raw = identity.get(field)
        if isinstance(raw, list):
            raw = next(
                (item.get("value") for item in raw if isinstance(item, dict) and item.get("value")),
                None,
            )
        if raw is None or isinstance(raw, (dict, list)):
            continue
        text = str(raw).strip()
        if text:
            fields[field] = text
    return fields
