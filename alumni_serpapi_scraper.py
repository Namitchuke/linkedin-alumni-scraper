import csv
import json
import os
import re
import time
from urllib.parse import urlparse, urlunparse
from serpapi import GoogleSearch

# ==============================
# CONFIGURATION
# ==============================
# PASTE YOUR SERPAPI KEY HERE
API_KEY = "YOUR_SERPAPI_KEY_HERE"

# We use __file__ when running locally, but in Jupyter/Colab __file__ is not defined.
try:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    BASE_DIR = os.getcwd()  # This works perfectly on Colab/Jupyter

SEEN_STORE_FILE = os.path.join(BASE_DIR, "seen_store.json")
OUTPUT_FILE = os.path.join(BASE_DIR, "alumni_networking_list.csv")

# Role Clusters: Bundling high-value roles into clusters to maximize API credits.
# NOTE: Replace the queries below with the roles and companies you want to target.
ROLE_CLUSTERS = [
    {
        "name": "Cluster 1 (e.g., Global Strategy & Consulting)",
        "query": '("Strategy" OR "McKinsey" OR "BCG" OR "Bain" OR "Chief of Staff")',
        "start_page": 1
    },
    {
        "name": "Cluster 2 (e.g., Product & Management)",
        "query": '("Product" OR "TPM" OR "APM" OR "Product Ops")',
        "start_page": 1
    },
    {
        "name": "Cluster 3 (e.g., Engineering Leadership)",
        "query": '("Engineering Manager" OR "VP Engineering" OR "CTO" OR "Software Architect")',
        "start_page": 1
    }
]

# --- HYBRID VERIFICATION SETTINGS ---
# We use the LONG name for the QUERY (so Google only finds right people)
# But we allow SHORT names for the VERIFICATION (to catch truncated snippets)
STRICT_COLLEGE_QUERY = "YOUR_UNIVERSITY_FULL_NAME_HERE" # e.g., "Massachusetts Institute of Technology"

# Python-side verification aliases
VERIFICATION_COLLEGE_LIST = [
    "YOUR_UNIVERSITY_FULL_NAME_HERE",
    "SHORT_ALIAS_1", # e.g., "MIT"
    "SHORT_ALIAS_2"
]

EXCLUDE_TERMS = []  # We move these to Python logic; query-level exclusions hide alumni

# Pagination Settings
MAX_PAGES_PER_QUERY = 5   # Fetch top 500 results for each fresh cluster
RESULTS_PER_PAGE = 100    # MAX SerpApi efficiency. Do not exceed 100.

# ==============================
# UTILITIES
# ==============================
def normalize_url(url):
    if not url: return ""
    p = urlparse(url.strip())
    path = p.path.rstrip('/')
    if not path.startswith('/in/'): return ""
    return urlunparse(("https", "linkedin.com", path, "", "", ""))

def extract_linkedin_id(url):
    match = re.search(r"linkedin\.com/in/([^/?]+)", url, re.I)
    return match.group(1).lower() if match else ""

def load_seen():
    if os.path.exists(SEEN_STORE_FILE):
        try:
            with open(SEEN_STORE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {"urls": [], "ids": [], "fingerprints": []}
    return {"urls": [], "ids": [], "fingerprints": []}

def save_seen(seen_data):
    with open(SEEN_STORE_FILE, "w", encoding="utf-8") as f:
        json.dump(seen_data, f, indent=2)

# ==============================
# MAIN ENGINE
# ==============================
def main():
    if API_KEY == "YOUR_SERPAPI_KEY_HERE":
        print("Error: Please provide your SerpApi key in the script.")
        return

    print("==================================================")
    print("STARTING SERPAPI AUTOMATED SCRAPER")
    print("==================================================")
    
    seen = load_seen()
    
    # Pre-load seen from CSV for safety
    if os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                url = row.get("LinkedIn URL", "")
                if url:
                    seen["urls"].append(url)
                    seen["ids"].append(extract_linkedin_id(url))
                    
    seen_urls = set(seen.get("urls", []))
    seen_ids = set(seen.get("ids", []))
    
    total_new_found = 0

    for cluster in ROLE_CLUSTERS:
        cluster_name = cluster["name"]
        cluster_query = cluster["query"]
        start_page = cluster["start_page"]
        
        # HYBRID: We use the LONG name for Google to be accurate
        query = f'site:linkedin.com/in/ "{STRICT_COLLEGE_QUERY}" {cluster_query}'
        print(f"\n--- CLUSTER: {cluster_name} ---")
        print(f"QUERY: {query}")
        
        for page in range(start_page - 1, start_page - 1 + MAX_PAGES_PER_QUERY):
            start = (page) * RESULTS_PER_PAGE
            print(f"  Fetching Page {page + 1} (start={start})...")
                
            params = {
                "q": query,
                "location": "United States", # Adjust location as needed
                "hl": "en",
                "gl": "us",
                "api_key": API_KEY,
                "start": start,
                "num": RESULTS_PER_PAGE
            }
            
            try:
                search = GoogleSearch(params)
                results = search.get_dict()
                
                if "error" in results:
                    print(f"  [!] SerpApi Error: {results['error']}")
                    break
                    
                organic_results = results.get("organic_results", [])
                if not organic_results:
                    print("  [i] No more results for this query.")
                    break
                
                batch_new = []
                for res in organic_results:
                    url = res.get("link", "")
                    title = res.get("title", "")
                    snippet = res.get("snippet", "")
                    
                    # --- STRICT VERIFICATION START ---
                    combined_text = (title + " " + snippet).lower()
                    
                    # 1. COLLEGE CHECK (Flexible for snippets)
                    # We know Google found the LONG name, so we accept SHORT names here.
                    college_verified = any(c.lower() in combined_text for c in VERIFICATION_COLLEGE_LIST)
                    
                    # 2. ROLE CHECK (Snippet/Title must contain ANY role from the cluster)
                    role_verified = False
                    # Extract quoted phrases (e.g. "Chief of Staff")
                    quoted_keywords = re.findall(r'"([^"]+)"', cluster_query)
                    # Extract individual words that aren't in quotes
                    unquoted_text = re.sub(r'"[^"]+"', '', cluster_query).replace('(', '').replace(')', '')
                    unquoted_keywords = [w.strip() for w in unquoted_text.split(' OR ') if w.strip()]
                    
                    all_keywords = set(quoted_keywords + unquoted_keywords)
                    
                    for kw in all_keywords:
                        if kw.lower() in combined_text:
                            role_verified = True
                            break
                    
                    # 3. CURRENT STUDENT CHECK (Exclude if Title specifically says Student/Intern)
                    is_current_student = any(x in title.lower() for x in ["student at", "intern at", "candidate at"])
                    
                    if not college_verified or not role_verified or is_current_student:
                        continue
                    
                    # --- STRICT VERIFICATION END ---

                    norm_url = normalize_url(url)
                    if not norm_url: continue
                    
                    l_id = extract_linkedin_id(norm_url)
                    if norm_url in seen_urls or (l_id and l_id in seen_ids):
                        continue
                        
                    # Clean name from title
                    name = title.split(" - ")[0].strip() if " - " in title else title
                    
                    print(f"    [+] VERIFIED: {name}")
                    
                    batch_new.append({
                        "Name": name,
                        "Company": "SerpApi Cluster Verified",
                        "LinkedIn URL": norm_url
                    })
                    
                    seen_urls.add(norm_url)
                    if l_id: seen_ids.add(l_id)
                
                # Save results incrementally
                if batch_new:
                    file_exists = os.path.exists(OUTPUT_FILE)
                    with open(OUTPUT_FILE, "a", newline="", encoding="utf-8") as f:
                        writer = csv.DictWriter(f, fieldnames=["Name", "Company", "LinkedIn URL"])
                        if not file_exists:
                            writer.writeheader()
                        for row in batch_new:
                            writer.writerow(row)
                    
                    total_new_found += len(batch_new)
                    
                    # Update seen store
                    seen["urls"] = list(seen_urls)
                    seen["ids"] = list(seen_ids)
                    save_seen(seen)
                    
                # Respectful delay
                time.sleep(1)
                
            except Exception as e:
                print(f"  [!] Fatal Error: {e}")
                break

    print("\n==================================================")
    print(f"SERPAPI SCRAPE COMPLETE. Total New Added: {total_new_found}")
    print("==================================================")

if __name__ == "__main__":
    main()
