import argparse
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import fitz
from dateutil import parser as date_parser
from pydantic import BaseModel, Field


class ExtractedFields(BaseModel):
    policy_number: Optional[str] = None
    policyholder_name: Optional[str] = None
    effective_dates: Optional[str] = None

    incident_date: Optional[str] = None
    incident_time: Optional[str] = None
    incident_location: Optional[str] = None
    incident_description: Optional[str] = None

    claimant: Optional[str] = None
    third_parties: Optional[str] = None
    contact_details: Optional[str] = None

    asset_type: Optional[str] = None
    asset_id: Optional[str] = None
    estimated_damage: Optional[float] = None

    claim_type: Optional[str] = None
    attachments: Optional[List[str]] = Field(default_factory=list)
    initial_estimate: Optional[float] = None


class ClaimResult(BaseModel):
    extractedFields: Dict[str, Any]
    missingFields: List[str]
    inconsistentFields: List[str]
    recommendedRoute: str
    reasoning: str


class FNOLDocumentReader:
    @staticmethod
    def read_file(file_path: str) -> str:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()

        if ext == ".pdf":
            return FNOLDocumentReader._read_pdf(file_path)

        if ext == ".txt":
            return FNOLDocumentReader._read_txt(file_path)

        raise ValueError("Unsupported file type. Use PDF or TXT.")

    @staticmethod
    def _read_pdf(file_path: str) -> str:
        text_parts = []

        with fitz.open(file_path) as doc:
            for page_no, page in enumerate(doc, start=1):
                # ACORD page 3 and 4 contain legal fraud notices.
                # They should not be used for claim field extraction.
                if page_no > 2:
                    continue

                page_text = page.get_text("text")
                text_parts.append(f"\n--- PAGE {page_no} ---\n{page_text}")

        return "\n".join(text_parts)

    @staticmethod
    def _read_txt(file_path: str) -> str:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as file:
            return file.read()


class TextCleaner:
    @staticmethod
    def clean(text: str) -> str:
        text = text.replace("\x00", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


class FieldExtractor:
    FRAUD_KEYWORDS = [
        "fraud",
        "fraudulent",
        "inconsistent",
        "staged",
        "suspicious",
        "misleading",
        "false claim",
    ]

    INJURY_KEYWORDS = [
        "injury",
        "injured",
        "hurt",
        "hospital",
        "medical",
        "pain",
        "wound",
        "fracture",
        "ambulance",
    ]

    LABEL_WORDS = {
        "other",
        "insured",
        "insured's",
        "policy",
        "number",
        "date",
        "loss",
        "time",
        "carrier",
        "naic",
        "code",
        "agency",
        "customer",
        "id",
        "phone",
        "primary",
        "secondary",
        "email",
        "address",
        "name",
        "contact",
        "street",
        "city",
        "state",
        "zip",
        "country",
        "description",
        "vehicle",
        "owner",
        "driver",
        "remarks",
        "year",
        "make",
        "model",
        "body",
        "type",
        "vin",
        "v.i.n",
        "plate",
        "amount",
        "estimate",
        "injured",
        "witnesses",
        "passengers",
    }

    def extract(self, text: str, file_path: Optional[str] = None) -> ExtractedFields:
        text = TextCleaner.clean(text)

        fields = ExtractedFields()

        fields.policy_number = self._extract_policy_number(text)
        fields.policyholder_name = self._extract_policyholder_name(text)
        fields.effective_dates = self._extract_effective_dates(text)

        fields.incident_date = self._extract_incident_date(text)
        fields.incident_time = self._extract_incident_time(text)
        fields.incident_location = self._extract_incident_location(text)
        fields.incident_description = self._extract_description(text)

        fields.claimant = self._extract_claimant(text)
        fields.third_parties = self._extract_third_parties(text)
        fields.contact_details = self._extract_contact_details(text)

        fields.asset_type = self._extract_asset_type(text)
        fields.asset_id = self._extract_asset_id(text)
        fields.estimated_damage = self._extract_estimated_damage(text)

        fields.claim_type = self._classify_claim_type(text, fields)
        fields.attachments = self._detect_attachments(file_path)
        fields.initial_estimate = fields.estimated_damage

        return fields

    def _is_bad_value(self, value: Optional[str]) -> bool:
        if not value:
            return True

        value = value.strip()
        lower_value = value.lower()

        if len(value) <= 1:
            return True

        if lower_value in self.LABEL_WORDS:
            return True

        if value.isupper() and len(value.split()) <= 4:
            # Usually blank form labels like OTHER, INSURED'S, POLICY NUMBER.
            return True

        if re.fullmatch(r"[A-Z\s/#().,:;-]+", value) and len(value) < 50:
            return True

        return False

    def _clean_value(self, value: Optional[str]) -> Optional[str]:
        if not value:
            return None

        value = re.sub(r"\s+", " ", value).strip(" :-|")

        if self._is_bad_value(value):
            return None

        return value

    def _first_match(self, text: str, patterns: List[str]) -> Optional[str]:
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                value = match.group(1).strip()
                value = self._clean_value(value)
                if value:
                    return value
        return None

    def _extract_policy_number(self, text: str) -> Optional[str]:
        patterns = [
            r"^POLICY\s+NUMBER\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-\/]{4,})$",
            r"Policy\s*Number\s*[:\-]\s*([A-Z0-9][A-Z0-9\-\/]{4,})",
            r"Policy\s*No\.?\s*[:\-]\s*([A-Z0-9][A-Z0-9\-\/]{4,})",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match:
                value = self._clean_value(match.group(1))
                if value:
                    return value

        return None

    def _extract_policyholder_name(self, text: str) -> Optional[str]:
        patterns = [
            r"Policyholder\s*Name\s*[:\-]\s*([A-Za-z][A-Za-z\s.'-]{2,})",
            r"Insured\s*Name\s*[:\-]\s*([A-Za-z][A-Za-z\s.'-]{2,})",
            r"Name\s*of\s*Insured\s*[:\-]\s*([A-Za-z][A-Za-z\s.'-]{2,})",
        ]
        return self._first_match(text, patterns)

    def _extract_effective_dates(self, text: str) -> Optional[str]:
        patterns = [
            r"Effective\s*Dates?\s*[:\-]\s*([0-9\/\-]+\s*(?:to|-)\s*[0-9\/\-]+)",
            r"Policy\s*Period\s*[:\-]\s*([0-9\/\-]+\s*(?:to|-)\s*[0-9\/\-]+)",
        ]
        return self._first_match(text, patterns)

    def _extract_incident_date(self, text: str) -> Optional[str]:
        patterns = [
            r"Incident\s*Date\s*[:\-]\s*([0-9]{1,2}[\/\-][0-9]{1,2}[\/\-][0-9]{2,4})",
            r"Loss\s*Date\s*[:\-]\s*([0-9]{1,2}[\/\-][0-9]{1,2}[\/\-][0-9]{2,4})",
            r"Date\s*of\s*Loss\s*[:\-]\s*([0-9]{1,2}[\/\-][0-9]{1,2}[\/\-][0-9]{2,4})",
        ]

        value = self._first_match(text, patterns)
        return self._normalize_date(value)

    def _extract_incident_time(self, text: str) -> Optional[str]:
        patterns = [
            r"Incident\s*Time\s*[:\-]\s*([0-9]{1,2}:[0-9]{2}\s*(?:AM|PM)?)",
            r"Loss\s*Time\s*[:\-]\s*([0-9]{1,2}:[0-9]{2}\s*(?:AM|PM)?)",
            r"Time\s*of\s*Loss\s*[:\-]\s*([0-9]{1,2}:[0-9]{2}\s*(?:AM|PM)?)",
        ]

        value = self._first_match(text, patterns)

        if not value:
            return None

        if not self._is_valid_time(value):
            return None

        return value

    def _extract_incident_location(self, text: str) -> Optional[str]:
        patterns = [
            r"Incident\s*Location\s*[:\-]\s*(.+)",
            r"Loss\s*Location\s*[:\-]\s*(.+)",
            r"Location\s*of\s*Loss\s*[:\-]\s*(.+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                value = self._clean_value(match.group(1))
                if value:
                    return value

        return None

    def _extract_description(self, text: str) -> Optional[str]:
        patterns = [
            r"Description\s*[:\-]\s*(.+)",
            r"Incident\s*Description\s*[:\-]\s*(.+)",
            r"Description\s*of\s*Accident\s*[:\-]\s*(.+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                value = self._clean_value(match.group(1))
                if value:
                    return value

        return None

    def _extract_claimant(self, text: str) -> Optional[str]:
        patterns = [
            r"Claimant\s*[:\-]\s*([A-Za-z][A-Za-z\s.'-]{2,})",
            r"Claimant\s*Name\s*[:\-]\s*([A-Za-z][A-Za-z\s.'-]{2,})",
        ]
        return self._first_match(text, patterns)

    def _extract_third_parties(self, text: str) -> Optional[str]:
        patterns = [
            r"Third\s*Parties\s*[:\-]\s*(.+)",
            r"Third\s*Party\s*[:\-]\s*(.+)",
            r"Other\s*Vehicle\s*/\s*Property\s*Damaged\s*[:\-]\s*(.+)",
        ]
        return self._first_match(text, patterns)

    def _extract_contact_details(self, text: str) -> Optional[str]:
        emails = re.findall(
            r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
            text,
        )

        phones = re.findall(
            r"(?<!\d)(?:\+91[-\s]?)?[6-9]\d{9}(?!\d)",
            text,
        )

        details = []

        if emails:
            details.append("Emails: " + ", ".join(sorted(set(emails))))

        if phones:
            details.append("Phones: " + ", ".join(sorted(set(phones))))

        return " | ".join(details) if details else None

    def _extract_asset_type(self, text: str) -> Optional[str]:
        lower_text = text.lower()

        if re.search(r"\b(asset\s*type|claim\s*type)\s*[:\-]\s*vehicle\b", lower_text):
            return "Vehicle"

        if re.search(r"\b(asset\s*type|claim\s*type)\s*[:\-]\s*property\b", lower_text):
            return "Property"

        # ACORD Automobile Loss Notice is clearly an auto/vehicle form.
        if "automobile loss notice" in lower_text or "v.i.n" in lower_text or "vin" in lower_text:
            return "Vehicle"

        return None

    def _extract_asset_id(self, text: str) -> Optional[str]:
        patterns = [
            r"\bVIN\s*[:\-]\s*([A-HJ-NPR-Z0-9]{11,17})\b",
            r"\bV\.I\.N\.\s*[:\-]\s*([A-HJ-NPR-Z0-9]{11,17})\b",
            r"\bAsset\s*ID\s*[:\-]\s*([A-Z0-9\-\/]{4,})",
            r"\bVehicle\s*ID\s*[:\-]\s*([A-Z0-9\-\/]{4,})",
            r"\bPlate\s*Number\s*[:\-]\s*([A-Z0-9\-\/]{4,})",
        ]
        return self._first_match(text, patterns)

    def _extract_estimated_damage(self, text: str) -> Optional[float]:
        patterns = [
            r"Estimated\s*Damage\s*[:\-₹$ ]+([0-9,]+(?:\.\d{1,2})?)",
            r"Initial\s*Estimate\s*[:\-₹$ ]+([0-9,]+(?:\.\d{1,2})?)",
            r"Damage\s*Estimate\s*[:\-₹$ ]+([0-9,]+(?:\.\d{1,2})?)",
            r"Estimate\s*Amount\s*[:\-₹$ ]+([0-9,]+(?:\.\d{1,2})?)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                value = match.group(1).replace(",", "")
                try:
                    return float(value)
                except ValueError:
                    return None

        return None

    def _classify_claim_type(
        self,
        text: str,
        fields: ExtractedFields,
    ) -> Optional[str]:
        lower_text = text.lower()

        explicit_claim_type = re.search(
            r"claim\s*type\s*[:\-]\s*([A-Za-z]+)",
            lower_text,
        )

        if explicit_claim_type:
            claim_type = explicit_claim_type.group(1).strip().lower()

            if claim_type in {"injury", "auto", "vehicle", "property"}:
                if claim_type == "vehicle":
                    return "auto"
                return claim_type

        description = fields.incident_description or ""
        lower_description = description.lower()

        if any(keyword in lower_description for keyword in self.INJURY_KEYWORDS):
            return "injury"

        if fields.asset_type == "Vehicle":
            return "auto"

        if fields.asset_type == "Property":
            return "property"

        return None

    def _detect_attachments(self, file_path: Optional[str]) -> List[str]:
        if not file_path:
            return []

        return [os.path.basename(file_path)]

    def _normalize_date(self, value: Optional[str]) -> Optional[str]:
        if not value:
            return None

        try:
            parsed_date = date_parser.parse(value, fuzzy=True)
            return parsed_date.strftime("%Y-%m-%d")
        except Exception:
            return None

    def _is_valid_time(self, value: str) -> bool:
        match = re.fullmatch(
            r"([01]?\d|2[0-3]):[0-5]\d\s*(AM|PM|am|pm)?",
            value.strip(),
        )
        return bool(match)


class ClaimValidator:
    MANDATORY_FIELDS = [
        "policy_number",
        "policyholder_name",
        "incident_date",
        "incident_time",
        "incident_location",
        "incident_description",
        "claimant",
        "contact_details",
        "asset_type",
        "asset_id",
        "estimated_damage",
        "claim_type",
        "attachments",
        "initial_estimate",
    ]

    def validate(self, fields: ExtractedFields) -> Tuple[List[str], List[str]]:
        missing_fields = self._find_missing_fields(fields)
        inconsistent_fields = self._find_inconsistent_fields(fields)
        return missing_fields, inconsistent_fields

    def _find_missing_fields(self, fields: ExtractedFields) -> List[str]:
        data = fields.model_dump()
        missing = []

        for field_name in self.MANDATORY_FIELDS:
            value = data.get(field_name)

            if value is None:
                missing.append(field_name)
            elif isinstance(value, str) and not value.strip():
                missing.append(field_name)
            elif isinstance(value, list) and len(value) == 0:
                missing.append(field_name)

        return missing

    def _find_inconsistent_fields(self, fields: ExtractedFields) -> List[str]:
        inconsistent = []

        if fields.estimated_damage is not None and fields.estimated_damage < 0:
            inconsistent.append("estimated_damage cannot be negative")

        if fields.initial_estimate is not None and fields.initial_estimate < 0:
            inconsistent.append("initial_estimate cannot be negative")

        if fields.incident_date:
            try:
                date_parser.parse(fields.incident_date)
            except Exception:
                inconsistent.append("incident_date is not valid")

        return inconsistent


class ClaimRouter:
    FRAUD_KEYWORDS = [
        "fraud",
        "fraudulent",
        "inconsistent",
        "staged",
        "suspicious",
        "misleading",
        "false claim",
    ]

    FAST_TRACK_LIMIT = 25000

    def route(
        self,
        fields: ExtractedFields,
        missing_fields: List[str],
        inconsistent_fields: List[str],
    ) -> Tuple[str, str]:
        description = fields.incident_description or ""
        lower_description = description.lower()

        fraud_words_found = [
            word for word in self.FRAUD_KEYWORDS if word in lower_description
        ]

        if fraud_words_found:
            return (
                "Investigation Flag",
                "The incident description contains investigation keyword(s): "
                + ", ".join(fraud_words_found)
                + ". Therefore the claim should be flagged for investigation.",
            )

        if missing_fields:
            return (
                "Manual Review",
                "Mandatory field(s) are missing: "
                + ", ".join(missing_fields)
                + ". Therefore the claim requires manual review.",
            )

        if inconsistent_fields:
            return (
                "Manual Review",
                "Inconsistent field(s) found: "
                + ", ".join(inconsistent_fields)
                + ". Therefore the claim requires manual review.",
            )

        if fields.claim_type and fields.claim_type.lower() == "injury":
            return (
                "Specialist Queue",
                "The claim type is injury. Injury claims should be routed to a specialist queue.",
            )

        if (
            fields.estimated_damage is not None
            and fields.estimated_damage < self.FAST_TRACK_LIMIT
        ):
            return (
                "Fast-track",
                f"The estimated damage is {fields.estimated_damage}, which is below "
                f"{self.FAST_TRACK_LIMIT}. Therefore the claim can be fast-tracked.",
            )

        return (
            "Standard Review",
            "The claim does not match investigation, manual review, injury, or fast-track conditions. "
            "Therefore it is routed to standard review.",
        )


class InsuranceClaimAgent:
    def __init__(self) -> None:
        self.extractor = FieldExtractor()
        self.validator = ClaimValidator()
        self.router = ClaimRouter()

    def process_document(self, file_path: str) -> ClaimResult:
        raw_text = FNOLDocumentReader.read_file(file_path)
        cleaned_text = TextCleaner.clean(raw_text)

        fields = self.extractor.extract(cleaned_text, file_path=file_path)
        missing_fields, inconsistent_fields = self.validator.validate(fields)

        recommended_route, reasoning = self.router.route(
            fields,
            missing_fields,
            inconsistent_fields,
        )

        return ClaimResult(
            extractedFields=fields.model_dump(),
            missingFields=missing_fields,
            inconsistentFields=inconsistent_fields,
            recommendedRoute=recommended_route,
            reasoning=reasoning,
        )


def save_json(result: ClaimResult, output_path: str) -> None:
    output_dir = os.path.dirname(output_path)

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(result.model_dump(), file, indent=4, ensure_ascii=False)


def print_result(result: ClaimResult) -> None:
    print(json.dumps(result.model_dump(), indent=4, ensure_ascii=False))


def parse_args():
    parser = argparse.ArgumentParser(
        description="Autonomous Insurance Claims Processing Agent"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Path to input FNOL PDF/TXT document",
    )

    parser.add_argument(
        "--output",
        default="output/result.json",
        help="Path to save output JSON",
    )

    return parser.parse_args()


def main():
    print("Program started...")

    args = parse_args()

    print(f"Input file: {args.input}")
    print(f"Output file: {args.output}")

    agent = InsuranceClaimAgent()

    print("Processing document...")
    result = agent.process_document(args.input)

    print("Saving JSON...")
    save_json(result, args.output)

    print("Final result:")
    print_result(result)

    print(f"\nResult saved to: {args.output}")


if __name__ == "__main__":
    main()