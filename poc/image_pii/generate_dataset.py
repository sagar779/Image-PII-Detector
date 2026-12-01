"""Dataset generator for Image-Only PII Detection POC.
Generates 10 synthetic test images covering PNG, JPG, TIFF, BMP, and WebP formats
across 10 distinct evaluation scenarios with zero live personal data.
"""

import json
import os
import shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

DATASET_DIR = Path("poc/image_pii/sample_data")
CORPUS_IMG_DIR = Path("tests/fixtures/corpus/images")

def get_font(size: int = 24):
    for font_name in ["arial.ttf", "calibri.ttf", "consola.ttf", "segoeui.ttf"]:
        try:
            return ImageFont.truetype(font_name, size)
        except OSError:
            continue
    return ImageFont.load_default()

def create_dataset():
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    font_title = get_font(28)
    font_body = get_font(22)
    font_sm = get_font(18)

    # Clean any temp file
    if os.path.exists("test_exif6.jpg"):
        os.remove("test_exif6.jpg")

    # ----------------------------------------------------
    # IMG-001: Clear image containing Aadhaar-like ID (PNG)
    # Verhoeff valid 12-digit number: 2345 6789 0124
    # ----------------------------------------------------
    img1 = Image.new("RGB", (900, 500), color=(255, 255, 255))
    draw = ImageDraw.Draw(img1)
    draw.rectangle([(20, 20), (880, 480)], outline=(30, 80, 180), width=3)
    draw.text((50, 40), "GOVERNMENT OF INDIA (DEMO SPECIMEN)", fill=(10, 50, 140), font=font_title)
    draw.line([(50, 80), (850, 80)], fill=(200, 200, 200), width=2)
    draw.text((50, 110), "Synthetic Identity Card (For C2 OCR Testing Only)", fill=(120, 120, 120), font=font_sm)
    draw.text((50, 170), "Name: Priya Sharma", fill=(0, 0, 0), font=font_body)
    draw.text((50, 220), "DOB: 15/08/1990", fill=(0, 0, 0), font=font_body)
    draw.text((50, 270), "Gender: Female", fill=(0, 0, 0), font=font_body)
    draw.text((50, 340), "Aadhaar Number: 2345 6789 0124", fill=(10, 40, 120), font=font_title)
    draw.text((50, 410), "Note: Fictional synthetic data for automated test verification.", fill=(150, 150, 150), font=font_sm)
    p1 = DATASET_DIR / "IMG-001_aadhaar_card.png"
    img1.save(p1, format="PNG")

    # ----------------------------------------------------
    # IMG-002: Image containing PAN-like ID (JPG)
    # PAN: ABCDE1234F
    # ----------------------------------------------------
    img2 = Image.new("RGB", (900, 500), color=(255, 250, 245))
    draw = ImageDraw.Draw(img2)
    draw.rectangle([(20, 20), (880, 480)], outline=(180, 80, 30), width=3)
    draw.text((50, 40), "INCOME TAX DEPARTMENT - DEMO DECLARATION", fill=(160, 50, 10), font=font_title)
    draw.line([(50, 80), (850, 80)], fill=(220, 200, 180), width=2)
    draw.text((50, 120), "Taxpayer Information Slip", fill=(100, 100, 100), font=font_sm)
    draw.text((50, 180), "Name: Aarav Patel", fill=(0, 0, 0), font=font_body)
    draw.text((50, 240), "Taxpayer PAN: ABCDE1234F", fill=(140, 20, 0), font=font_title)
    draw.text((50, 310), "Assessment Year: 2026-27", fill=(0, 0, 0), font=font_body)
    draw.text((50, 400), "Synthetic specimen for automated PII parser test suite.", fill=(140, 140, 140), font=font_sm)
    p2 = DATASET_DIR / "IMG-002_pan_form.jpg"
    img2.save(p2, format="JPEG", quality=95)

    # ----------------------------------------------------
    # IMG-003: Image containing Indian Mobile Number (WebP)
    # Mobile: +91 98765 43210, Email: vikram.m@example.org
    # ----------------------------------------------------
    img3 = Image.new("RGB", (850, 480), color=(248, 252, 255))
    draw = ImageDraw.Draw(img3)
    draw.rectangle([(20, 20), (830, 460)], outline=(40, 140, 120), width=2)
    draw.text((50, 40), "CUSTOMER SUPPORT PROFILE DISPATCH", fill=(20, 100, 80), font=font_title)
    draw.line([(50, 80), (800, 80)], fill=(200, 220, 210), width=2)
    draw.text((50, 130), "Contact: Vikram Malhotra", fill=(0, 0, 0), font=font_body)
    draw.text((50, 190), "Mobile: +91 98765 43210", fill=(0, 0, 0), font=font_body)
    draw.text((50, 250), "Email: vikram.m@example.org", fill=(0, 0, 0), font=font_body)
    draw.text((50, 310), "Location: Mumbai Sector 4", fill=(0, 0, 0), font=font_body)
    draw.text((50, 390), "Status: Verified Synthetic Profile", fill=(120, 120, 120), font=font_sm)
    p3 = DATASET_DIR / "IMG-003_mobile_contact.webp"
    img3.save(p3, format="WEBP")

    # ----------------------------------------------------
    # IMG-004: Multiple PII Fields (PNG)
    # Reusing existing production corpus fixture image_pii_test.png
    # ----------------------------------------------------
    src_p4 = CORPUS_IMG_DIR / "image_pii_test.png"
    p4 = DATASET_DIR / "IMG-004_multiple_pii.png"
    if src_p4.exists():
        shutil.copyfile(src_p4, p4)
    else:
        img4 = Image.new("RGB", (1500, 950), color=(255, 255, 255))
        draw = ImageDraw.Draw(img4)
        draw.text((50, 50), "SYNTHETIC TEST FIXTURE", fill=(0, 0, 0), font=font_title)
        draw.text((50, 150), "NAME: Rhea Demo", fill=(0, 0, 0), font=font_body)
        draw.text((50, 250), "EMAIL: rhea.demo@example.invalid", fill=(0, 0, 0), font=font_body)
        draw.text((50, 350), "PHONE PATTERN: 12345 67890", fill=(0, 0, 0), font=font_body)
        draw.text((50, 450), "PAN-LIKE TEST: ZZZZZ1234Z", fill=(0, 0, 0), font=font_body)
        draw.text((50, 550), "ADDRESS: 123 Example Lane, Testville, ZZ 00000", fill=(0, 0, 0), font=font_body)
        img4.save(p4, format="PNG")

    # ----------------------------------------------------
    # IMG-005: Form/ID Card Layout (TIFF)
    # Layout with borders, badges, table-like headers
    # ----------------------------------------------------
    img5 = Image.new("RGB", (1000, 600), color=(250, 250, 252))
    draw = ImageDraw.Draw(img5)
    draw.rectangle([(25, 25), (975, 575)], outline=(60, 60, 100), width=4)
    draw.rectangle([(40, 40), (960, 110)], fill=(230, 235, 248), outline=(150, 160, 200), width=1)
    draw.text((60, 55), "ACME CORP - STAFF IDENTIFICATION BADGE", fill=(20, 30, 80), font=font_title)
    draw.text((60, 150), "Employee Name: Rajesh Kumar", fill=(0, 0, 0), font=font_body)
    draw.text((60, 220), "Corporate Email: rajesh.kumar@example.org", fill=(0, 0, 0), font=font_body)
    draw.text((60, 290), "Staff Mobile: +91 91234 56789", fill=(0, 0, 0), font=font_body)
    draw.text((60, 360), "Official PAN: BKRPD1234K", fill=(0, 0, 0), font=font_body)
    draw.text((60, 430), "Office Address: 45 Tech Park Avenue, Cyber City", fill=(0, 0, 0), font=font_body)

    draw.rectangle([(720, 150), (920, 380)], outline=(120, 120, 150), width=2, fill=(240, 240, 245))
    draw.text((750, 250), "[PHOTO BOX]", fill=(120, 120, 140), font=font_body)
    draw.text((60, 520), "SECURITY CLASSIFICATION: INTERNAL CONFIDENTIAL (DEMO)", fill=(180, 50, 50), font=font_sm)
    p5 = DATASET_DIR / "IMG-005_id_card_layout.tiff"
    img5.save(p5, format="TIFF")

    # ----------------------------------------------------
    # IMG-006: Low-Contrast Image (BMP)
    # Dark gray text (125) on medium gray background (165)
    # ----------------------------------------------------
    img6 = Image.new("RGB", (900, 500), color=(165, 165, 165))
    draw = ImageDraw.Draw(img6)
    draw.text((50, 50), "LOW CONTRAST AUDIT NOTICE (EDGE CASE)", fill=(120, 120, 120), font=font_title)
    draw.text((50, 140), "Name: Sunita Rao", fill=(125, 125, 125), font=font_body)
    draw.text((50, 210), "Contact Email: sunita.rao@example.org", fill=(125, 125, 125), font=font_body)
    draw.text((50, 280), "Tax Reference: XYZPK9876L", fill=(125, 125, 125), font=font_body)
    draw.text((50, 360), "Low contrast ratio < 1.5:1 to test OCR sensitivity", fill=(128, 128, 128), font=font_sm)
    p6 = DATASET_DIR / "IMG-006_low_contrast_edge.bmp"
    img6.save(p6, format="BMP")

    # ----------------------------------------------------
    # IMG-007: Rotated Image with EXIF orientation tag (JPG)
    # Physical rotation 90 deg counter-clockwise (rotate 90) + EXIF orientation tag 6
    # When opened and exif_transposed, it restores to upright!
    # ----------------------------------------------------
    img7_base = Image.new("RGB", (900, 500), color=(255, 255, 255))
    draw7 = ImageDraw.Draw(img7_base)
    draw7.text((50, 50), "EXIF ROTATED IDENTITY SPECIMEN", fill=(0, 0, 0), font=font_title)
    draw7.text((50, 150), "Contact: Rohan Verma", fill=(0, 0, 0), font=font_body)
    draw7.text((50, 230), "Email: rohan.v@example.org", fill=(0, 0, 0), font=font_body)
    draw7.text((50, 310), "Permanent Account: PQRAS5678M", fill=(0, 0, 0), font=font_body)
    draw7.text((50, 400), "Rotated 90 deg on sensor, restored via EXIF orientation tag 6", fill=(100, 100, 100), font=font_sm)
    
    img7_rotated = img7_base.rotate(90, expand=True)
    exif = img7_rotated.getexif()
    exif[0x0112] = 6  # EXIF Orientation tag 6
    p7 = DATASET_DIR / "IMG-007_rotated_exif.jpg"
    img7_rotated.save(p7, format="JPEG", quality=95, exif=exif)

    # ----------------------------------------------------
    # IMG-008: Clean Negative Sample (PNG)
    # Reusing existing production corpus fixture image_clean_negative.png
    # ----------------------------------------------------
    src_p8 = CORPUS_IMG_DIR / "image_clean_negative.png"
    p8 = DATASET_DIR / "IMG-008_clean_negative.png"
    if src_p8.exists():
        shutil.copyfile(src_p8, p8)
    else:
        img8 = Image.new("RGB", (1200, 700), color=(255, 255, 255))
        draw8 = ImageDraw.Draw(img8)
        draw8.text((50, 50), "SYNTHETIC NEGATIVE IMAGE", fill=(0, 0, 0), font=font_title)
        draw8.text((50, 150), "Equipment inspection complete.", fill=(0, 0, 0), font=font_body)
        draw8.text((50, 250), "Asset: TRAINING-LAPTOP-017", fill=(0, 0, 0), font=font_body)
        draw8.text((50, 350), "Status: READY", fill=(0, 0, 0), font=font_body)
        img8.save(p8, format="PNG")

    # ----------------------------------------------------
    # IMG-009: Candidate numbers failing checksums (PNG)
    # ----------------------------------------------------
    img9 = Image.new("RGB", (900, 520), color=(255, 255, 255))
    draw9 = ImageDraw.Draw(img9)
    draw9.rectangle([(20, 20), (880, 500)], outline=(100, 100, 100), width=2)
    draw9.text((50, 40), "VALIDATOR FALSE POSITIVE REJECTION TEST", fill=(50, 50, 50), font=font_title)
    draw9.line([(50, 80), (850, 80)], fill=(200, 200, 200), width=1)
    draw9.text((50, 120), "The following candidate numbers fail checksum validation:", fill=(100, 100, 100), font=font_sm)
    draw9.text((50, 170), "Invalid Aadhaar (fails Verhoeff): 2345 6789 0120", fill=(0, 0, 0), font=font_body)
    draw9.text((50, 230), "Invalid PAN (wrong sequence): 12345ABCDE", fill=(0, 0, 0), font=font_body)
    draw9.text((50, 290), "Invalid Card (fails Luhn): 4111 1111 1111 1112", fill=(0, 0, 0), font=font_body)
    draw9.text((50, 350), "Generic Tracking ID: TRK-98721345-X", fill=(0, 0, 0), font=font_body)
    draw9.text((50, 430), "Expected Outcome: 0 PII Findings (Clean Rejection)", fill=(40, 140, 40), font=font_body)
    p9 = DATASET_DIR / "IMG-009_invalid_checksums.png"
    img9.save(p9, format="PNG")

    # ----------------------------------------------------
    # IMG-010: Corrupted File Handling (PNG)
    # Intentionally malformed byte stream to verify exception handling
    # ----------------------------------------------------
    p10 = DATASET_DIR / "IMG-010_corrupt_file.png"
    with open(p10, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10\x00\x00CORRUPT_BYTES_NO_IDAT\x00\x00\x00")

    # ----------------------------------------------------
    # Build Dataset Manifest
    # ----------------------------------------------------
    manifest = {
        "dataset_name": "Radon C2 Image-Only PII Demonstration Dataset",
        "version": "1.0.0",
        "created_date": "2026-11-13",
        "target_component": "C2 (Privacy Data Mapper)",
        "modality": "STATIC_IMAGE_ONLY",
        "data_classification": "SYNTHETIC_TEST_ONLY_ZERO_LIVE_PII",
        "sample_count": 10,
        "format_distribution": {
            "PNG": 5,
            "JPEG": 2,
            "WEBP": 1,
            "TIFF": 1,
            "BMP": 1
        },
        "samples": [
            {
                "test_id": "IMG-001",
                "filename": "IMG-001_aadhaar_card.png",
                "format": "PNG",
                "dimensions": "900x500",
                "scenario": "Clear image containing an Aadhaar-like identifier with valid Verhoeff checksum",
                "expected_pii_categories": ["GOVERNMENT_OFFICIAL_IDENTIFIERS", "IDENTITY_PERSONAL_DETAILS"],
                "expected_subtypes": ["AADHAAR", "PERSON_NAME"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-002",
                "filename": "IMG-002_pan_form.jpg",
                "format": "JPEG",
                "dimensions": "900x500",
                "scenario": "Image containing a PAN-like identifier (ABCDE1234F) on a tax declaration form",
                "expected_pii_categories": ["GOVERNMENT_OFFICIAL_IDENTIFIERS", "IDENTITY_PERSONAL_DETAILS"],
                "expected_subtypes": ["PAN", "PERSON_NAME"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-003",
                "filename": "IMG-003_mobile_contact.webp",
                "format": "WEBP",
                "dimensions": "850x480",
                "scenario": "Image containing an Indian mobile number, email address, and person name",
                "expected_pii_categories": ["CONTACT_DETAILS", "IDENTITY_PERSONAL_DETAILS"],
                "expected_subtypes": ["MOBILE_IN", "EMAIL_ADDRESS", "PERSON_NAME"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-004",
                "filename": "IMG-004_multiple_pii.png",
                "format": "PNG",
                "dimensions": "1500x950",
                "scenario": "Comprehensive multi-field PII fixture (Name, Email, Mobile, PAN, Postal Address)",
                "expected_pii_categories": ["CONTACT_DETAILS", "IDENTITY_PERSONAL_DETAILS", "GOVERNMENT_OFFICIAL_IDENTIFIERS"],
                "expected_subtypes": ["EMAIL_ADDRESS", "MOBILE_IN", "PAN", "POSTAL_ADDRESS", "PERSON_NAME"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-005",
                "filename": "IMG-005_id_card_layout.tiff",
                "format": "TIFF",
                "dimensions": "1000x600",
                "scenario": "Staff identity badge with structured form layout, photo placeholder, and multiple PII fields",
                "expected_pii_categories": ["IDENTITY_PERSONAL_DETAILS", "CONTACT_DETAILS", "GOVERNMENT_OFFICIAL_IDENTIFIERS"],
                "expected_subtypes": ["PERSON_NAME", "EMAIL_ADDRESS", "MOBILE_IN", "PAN"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-006",
                "filename": "IMG-006_low_contrast_edge.bmp",
                "format": "BMP",
                "dimensions": "900x500",
                "scenario": "Low-contrast edge case (dark gray text on medium gray background) evaluating OCR sensitivity",
                "expected_pii_categories": ["CONTACT_DETAILS", "GOVERNMENT_OFFICIAL_IDENTIFIERS", "IDENTITY_PERSONAL_DETAILS"],
                "expected_subtypes": ["EMAIL_ADDRESS", "PAN", "PERSON_NAME"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-007",
                "filename": "IMG-007_rotated_exif.jpg",
                "format": "JPEG",
                "dimensions": "500x900",
                "scenario": "Rotated image with EXIF orientation tag 6 evaluating Pillow exif_transpose normalization",
                "expected_pii_categories": ["CONTACT_DETAILS", "GOVERNMENT_OFFICIAL_IDENTIFIERS", "IDENTITY_PERSONAL_DETAILS"],
                "expected_subtypes": ["EMAIL_ADDRESS", "PAN", "PERSON_NAME"],
                "expected_behavior": "POSITIVE_DETECTION",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-008",
                "filename": "IMG-008_clean_negative.png",
                "format": "PNG",
                "dimensions": "1200x700",
                "scenario": "Image containing ordinary non-sensitive technical text (Equipment inspection notice)",
                "expected_pii_categories": [],
                "expected_subtypes": [],
                "expected_behavior": "NEGATIVE_CLEAN (0 Findings)",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-009",
                "filename": "IMG-009_invalid_checksums.png",
                "format": "PNG",
                "dimensions": "900x520",
                "scenario": "Candidate numbers failing checksum validators (invalid Verhoeff, invalid PAN structure, invalid Luhn)",
                "expected_pii_categories": [],
                "expected_subtypes": [],
                "expected_behavior": "NEGATIVE_VALIDATOR_REJECTION (0 Findings)",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            },
            {
                "test_id": "IMG-010",
                "filename": "IMG-010_corrupt_file.png",
                "format": "PNG",
                "dimensions": "N/A",
                "scenario": "Corrupted/malformed image file evaluating graceful exception handling and failure recording",
                "expected_pii_categories": [],
                "expected_subtypes": [],
                "expected_behavior": "SAFE_FAILURE_HANDLING (CORRUPT_UNREADABLE)",
                "ground_truth_status": "VERIFIED_SYNTHETIC"
            }
        ]
    }

    manifest_path = Path("poc/image_pii/dataset_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"Dataset generated successfully with {len(manifest['samples'])} samples.")
    print(f"Manifest written to {manifest_path}")

if __name__ == "__main__":
    create_dataset()
