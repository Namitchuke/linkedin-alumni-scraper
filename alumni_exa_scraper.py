import csv
import re
import json
import os
import shutil
import tempfile
import time
from urllib.parse import urlparse, urlunparse
from rapidfuzz import fuzz
from datetime import datetime

# ==============================
# CONFIGURATION
# ==============================

API_KEY = "YOUR_EXA_KEY_HERE"

ROLES = [
    "Target Role 1", # e.g., "Data Analyst"
    "Target Role 2", # e.g., "Business Analyst"
    "Target Role 3"  # e.g., "Product Manager"
]

TARGET_UNIVERSITY_ALIASES = [
    "YOUR_UNIVERSITY_NAME_1", # e.g., "Stanford University"
    "YOUR_UNIVERSITY_NAME_2"
]

# Run full sweep from 2000 to 2025
START_YEAR = 2000
END_YEAR = 2025
SHARD_SIZE = 2

NUM_RESULTS_PER_QUERY = 100
FUZZY_THRESHOLD = 80
MAX_QUERY_RETRIES = 3
RETRY_DELAY = 2

# Guarantee files are saved in the exact same directory as this script locally
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SEEN_STORE_FILE = os.path.join(BASE_DIR, "seen_store.json")
OUTPUT_FILE = os.path.join(BASE_DIR, "alumni_networking_list.csv")

try:
    from exa_py import Exa
except ImportError:
    print("Please install exa_py using: pip install exa_py")
    exit(1)

exa = Exa(api_key=API_KEY)

# ==============================
# BACKUP SYSTEM
# ==============================

def create_backup():
    if os.path.exists(OUTPUT_FILE):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{OUTPUT_FILE}.backup_{timestamp}"
        shutil.copy2(OUTPUT_FILE, backup_name)
        print(f"Backup created: {backup_name}")

# ==============================
# YEAR UTILITIES
# ==============================

def extract_years(text):
    return [int(y) for y in re.findall(r'\b20\d{2}\b', text)]

def is_year_in_window(year):
    return START_YEAR <= year <= END_YEAR

# ==============================
# FUTURE GRADUATE FILTER
# ==============================

CURRENT_YEAR = datetime.now().year

def is_future_graduate(text):
    years = extract_years(text)
    return any(y > CURRENT_YEAR for y in years)

# ==============================
# DEDUP UTILITIES
# ==============================

def load_seen():
    if os.path.exists(SEEN_STORE_FILE):
        with open(SEEN_STORE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"urls": [], "ids": [], "fingerprints": []}

def atomic_save_seen(seen_data):
    current_dir = os.path.dirname(os.path.abspath(SEEN_STORE_FILE)) or "."
    with tempfile.NamedTemporaryFile("w", dir=current_dir, delete=False, encoding="utf-8") as tf:
        json.dump(seen_data, tf, indent=2)
        temp_name = tf.name
    os.replace(temp_name, SEEN_STORE_FILE)

def normalize_url(url):
    if not url:
        return ""
    p = urlparse(url.strip())
    # Only keep core LinkedIn path
    return urlunparse((
        "https",
        p.netloc.lower().replace("www.", ""),
        p.path.rstrip("/"),
        "", "", ""
    ))

def is_valid_profile_url(url):
    return "linkedin.com/in/" in url.lower()

def extract_linkedin_id(url):
    match = re.search(r"linkedin\.com/in/([^/?]+)", url, re.I)
    return match.group(1).lower() if match else ""

def normalize_text(text):
    text = re.sub(r"[^a-z0-9 ]+", " ", text.lower())
    return " ".join(sorted(set(text.split())))

def create_fingerprint(name, company, title):
    return normalize_text(f"{name} {company} {title}")

def is_similar(fp, existing_fp):
    return fuzz.token_sort_ratio(fp, existing_fp) >= FUZZY_THRESHOLD

# ==============================
# START EXECUTION
# ==============================

create_backup()

seen = load_seen()
seen_urls = set(seen["urls"])
seen_ids = set(seen["ids"])
seen_fingerprints = set(seen["fingerprints"])

file_exists = os.path.exists(OUTPUT_FILE)
csv_file = open(OUTPUT_FILE, "a", newline="", encoding="utf-8")
writer = csv.DictWriter(csv_file,
                        fieldnames=["Name", "Company", "LinkedIn URL"])

if not file_exists:
    writer.writeheader()

# ==============================
# BUILD QUERIES (SHARDED BY YEAR)
# ==============================

queries = []

for role in ROLES:
    for y_start in range(START_YEAR, END_YEAR + 1, SHARD_SIZE):
        y_end = min(y_start + SHARD_SIZE - 1, END_YEAR)
        
        if y_start == y_end:
            year_str = f"graduated in {y_start}"
        else:
            year_str = f"graduated between {y_start} and {y_end}"
            
        # Exa-recommended query variations
        for alias in TARGET_UNIVERSITY_ALIASES:
            query = f'Professional with work experience as a "{role}" who studied at "{alias}" ({year_str})'
            queries.append(query)

STUDENT_KEYWORDS = [
    "currently studying", "student at", "pursuing", "final year",
    "undergrad", "undergraduate", "professor", "prof", "phd",
    "research scholar"
]

# Strict role enforcement keywords
VALID_ROLES = [r.lower().split()[-1] for r in ROLES] + ["manager", "vp", "director", "head", "founder"]

# ==============================
# MAIN LOOP
# ==============================

total_new_profiles = 0

for i, query in enumerate(queries):

    print(f"\n[{i+1}/{len(queries)}] Running: {query}")

    if API_KEY == "YOUR_EXA_KEY_HERE":
        print("Error: Please provide your Exa key in the script.")
        break

    attempt = 0
    result = None

    while attempt < MAX_QUERY_RETRIES:
        try:
            result = exa.search_and_contents(
                query,
                category="people",
                num_results=NUM_RESULTS_PER_QUERY,
                type="neural",
                text={"max_characters": 2000},
                include_domains=["linkedin.com"]
            )
            break
        except Exception as e:
            attempt += 1
            print(f"Attempt {attempt} failed: {e}")
            time.sleep(RETRY_DELAY)

    if not result:
        continue

    for r in result.results:
        try:
            if not r.text:
                continue

            combined_text = (
                (r.text) + " " + (r.title or "")
            ).lower()

            if not any(alias.lower() in combined_text for alias in TARGET_UNIVERSITY_ALIASES):
                continue

            if any(word in combined_text for word in STUDENT_KEYWORDS):
                continue

            # Strict role enforcement - must contain at least one of these words
            if not any(role_kw in combined_text for role_kw in VALID_ROLES):
                continue

            if is_future_graduate(combined_text):
                continue

            norm_url = normalize_url(r.url)

            if not is_valid_profile_url(norm_url):
                continue

            linkedin_id = extract_linkedin_id(norm_url)

            if norm_url in seen_urls:
                continue

            if linkedin_id and linkedin_id in seen_ids:
                continue

            title = r.title or "N/A"

            if " at " in title:
                name, company = title.split(" at ", 1)
            elif " - " in title:
                name, company = title.split(" - ", 1)
            else:
                name, company = title, "N/A"

            fingerprint = create_fingerprint(name, company, title)

            if any(is_similar(fingerprint, fp)
                   for fp in seen_fingerprints):
                continue

            writer.writerow({
                "Name": name.strip(),
                "Company": company.strip(),
                "LinkedIn URL": norm_url
            })
            csv_file.flush()
            os.fsync(csv_file.fileno())

            seen_urls.add(norm_url)
            if linkedin_id:
                seen_ids.add(linkedin_id)
            seen_fingerprints.add(fingerprint)
            
            # Atomic save
            seen["urls"] = list(seen_urls)
            seen["ids"] = list(seen_ids)
            seen["fingerprints"] = list(seen_fingerprints)
            atomic_save_seen(seen)

            print(f"Added: {name.strip()} | {company.strip()}")
            total_new_profiles += 1

        except Exception as e:
            print(f"Skipping profile due to error: {e}")
            continue

csv_file.close()
print("\nScript finished safely.")
print(f"\n==============================")
print(f"Total new alumni found and added: {total_new_profiles}")
print(f"==============================\n")
