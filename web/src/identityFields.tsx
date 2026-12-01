const EMAIL =
  /^[A-Za-z0-9_\-]+(\.[A-Za-z0-9_]+)*@[A-Za-z0-9_-]+(\.[A-Za-z0-9_]+)*(\.[a-zA-Z]{2,})$/;

// Rules from MOSIP's identity schema (Sandbox Kit schema 0.1). The real ID Repository
// rejects values that break them, so the portal checks them before submit.
const RULES: Partial<Record<string, { test: RegExp; hint: string }>> = {
  fullName: { test: /^.{3,50}$/, hint: "Use 3 to 50 characters." },
  phone: { test: /^\+?\d{10}$/, hint: "Use exactly 10 digits, for example 0812345678. No spaces or country code." },
  referenceIdentityNumber: { test: /^\d{10,30}$/, hint: "Use 10 to 30 digits, numbers only." },
  postalCode: { test: /^([A-Za-z0-9]{5}|NA)$/, hint: "Use 5 letters or digits, or NA." },
  addressLine1: { test: /^.{0,50}$/, hint: "Use at most 50 characters." },
  addressLine2: { test: /^.{3,50}$/, hint: "Use 3 to 50 characters, or leave this line blank." },
  addressLine3: { test: /^.{3,50}$/, hint: "Use 3 to 50 characters, or leave this line blank." },
  city: { test: /^.{0,50}$/, hint: "Use at most 50 characters." },
  province: { test: /^.{0,50}$/, hint: "Use at most 50 characters." },
  region: { test: /^.{0,50}$/, hint: "Use at most 50 characters." },
};

/** The hint to show when a filled value breaks the identity schema, or null when it is fine. */
export function fieldProblem(field: string, value: string): string | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  // Email keeps its own message on the Details and FixDetail screens.
  if (field === "email") return null;
  const rule = RULES[field];
  return rule && !rule.test.test(trimmed) ? rule.hint : null;
}

export const detailFields = [
  "fullName",
  "dateOfBirth",
  "gender",
  "email",
  "phone",
  "referenceIdentityNumber",
] as const;

export const addressFields = [
  "addressLine1",
  "addressLine2",
  "addressLine3",
  "city",
  "zone",
  "province",
  "region",
  "postalCode",
] as const;

export const citizenFields = [...detailFields, ...addressFields] as const;

export type DetailField = (typeof detailFields)[number];
export type AddressField = (typeof addressFields)[number];
export type CitizenField = (typeof citizenFields)[number];

type FieldMeta = {
  label: string;
  optional: boolean;
  input: "text" | "email" | "tel" | "date";
  autoComplete?: string;
  maxLength?: number;
};

export const fieldMeta: Record<CitizenField, FieldMeta> = {
  fullName: { label: "Full name", optional: false, input: "text", autoComplete: "name", maxLength: 50 },
  dateOfBirth: { label: "Date of birth", optional: false, input: "date", autoComplete: "bday" },
  gender: { label: "Gender", optional: false, input: "text" },
  email: { label: "Email", optional: false, input: "email", autoComplete: "email", maxLength: 128 },
  phone: { label: "Phone number", optional: false, input: "tel", autoComplete: "tel", maxLength: 11 },
  referenceIdentityNumber: {
    label: "Reference ID number",
    optional: false,
    input: "text",
    maxLength: 64,
  },
  addressLine1: {
    label: "Address line 1",
    optional: false,
    input: "text",
    autoComplete: "address-line1",
    maxLength: 50,
  },
  addressLine2: {
    label: "Address line 2",
    optional: true,
    input: "text",
    autoComplete: "address-line2",
    maxLength: 50,
  },
  addressLine3: {
    label: "Address line 3",
    optional: true,
    input: "text",
    autoComplete: "address-line3",
    maxLength: 50,
  },
  city: { label: "City", optional: false, input: "text", autoComplete: "address-level2", maxLength: 50 },
  zone: { label: "Zone / township", optional: false, input: "text", maxLength: 32 },
  province: { label: "Province / state", optional: false, input: "text", autoComplete: "address-level1", maxLength: 50 },
  region: { label: "Region", optional: false, input: "text", maxLength: 50 },
  postalCode: { label: "Postal code", optional: false, input: "text", autoComplete: "postal-code", maxLength: 16 },
};

const genders = ["Female", "Male", "Another", "Prefer not to say"] as const;

function todayIsoDate() {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

export function isCitizenField(value: string): value is CitizenField {
  return (citizenFields as readonly string[]).includes(value);
}

export function filled(value: string) {
  return value.trim() !== "";
}

export function emailInvalid(email: string) {
  const trimmed = email.trim();
  return trimmed !== "" && !EMAIL.test(trimmed);
}

export function emailOk(email: string) {
  return filled(email) && !emailInvalid(email);
}

export function dateOfBirthInvalid(value: string) {
  const trimmed = value.trim();
  if (!trimmed) return false;
  return trimmed > todayIsoDate();
}

export function fieldOk(field: CitizenField, value: string) {
  if (fieldProblem(field, value)) return false;
  if (field === "email") return emailOk(value);
  if (field === "dateOfBirth") return filled(value) && !dateOfBirthInvalid(value);
  if (fieldMeta[field].optional) return true;
  return filled(value);
}

export function detailsReady(flow: Record<DetailField, string>) {
  return detailFields.every((field) => fieldOk(field, flow[field]));
}

export function addressReady(flow: Record<AddressField, string>) {
  return addressFields.every((field) => fieldOk(field, flow[field]));
}

export function identityReady(flow: Record<CitizenField, string>) {
  return detailsReady(flow) && addressReady(flow);
}

export function displayValue(field: CitizenField, value: string) {
  const trimmed = value.trim();
  if (trimmed) return trimmed;
  if (fieldMeta[field].optional) return "Left blank";
  return "Missing";
}

export function IdentityField({
  field,
  value,
  onChange,
}: {
  field: CitizenField;
  value: string;
  onChange: (value: string) => void;
}) {
  const meta = fieldMeta[field];
  const problem = fieldProblem(field, value);
  const invalid =
    problem !== null ||
    (field === "email" && emailInvalid(value)) ||
    (field === "dateOfBirth" && dateOfBirthInvalid(value));
  const label = meta.optional ? `${meta.label} (optional)` : meta.label;

  return (
    <label htmlFor={`field-${field}`}>
      {label}
      {field === "gender" ? (
        <select id={`field-${field}`} value={value} onChange={(event) => onChange(event.target.value)}>
          <option value="">Select</option>
          {genders.map((gender) => (
            <option key={gender}>{gender}</option>
          ))}
        </select>
      ) : (
        <input
          id={`field-${field}`}
          type={meta.input}
          value={value}
          autoComplete={meta.autoComplete}
          maxLength={meta.maxLength}
          max={field === "dateOfBirth" ? todayIsoDate() : undefined}
          aria-invalid={invalid || undefined}
          aria-describedby={problem ? `hint-${field}` : undefined}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
      {problem ? (
        <span id={`hint-${field}`} className="note" role="alert">
          {problem}
        </span>
      ) : null}
    </label>
  );
}
