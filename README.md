# LinkedIn Alumni Scraper Pipeline

This repository contains automated data-mining tools designed to find highly specific, senior-level alumni from a target university utilizing LinkedIn profile discovery. It addresses scaling issues with conventional scraping, overcoming rate-limits, unverified data, and AI hallucination problems by implementing strict, cluster-based verification systems. 

## The Journey: From Exa.ai to SerpApi

When attempting to build an automated alumni list, we iterated on several approaches:

### Attempt 1: Exa.ai via Neural Search (`alumni_exa_scraper.py`)
We initially built the pipeline using Exa.ai, leveraging its "Neural" AI-driven search capabilities to pull alumni based on complex semantic prompts. We batched the queries by graduation year.
**The Issues We Faced:**
1. **AI Hallucinations:** When pulling people from graduation buckets (e.g., 2012-2015), the AI would often "hallucinate" graduation years or context, retrieving profiles that had absolutely no affiliation with the target university, leading to massive data pollution (450+ irrelevant profiles returned in our testing).
2. **Context Misses:** Exa’s 2000-character content limit sometimes truncated educational backgrounds that were situated lower dynamically in profiles, causing us to erroneously discard valid results.

### Attempt 2: Google Dorking via SerpApi (`alumni_serpapi_scraper.py` - Recommended)
To overcome the hallucination and precision limits of Exa, we pivoted entirely to a **Cluster-Based Google Dorking** strategy, executed automatically via SerpApi. Google's deterministic search index proved to be far superior at locating exact string matches without "guessing" credentials.

**This is the highly optimized code we currently use.** 

---

## The Optimized SerpApi Solution

The `alumni_serpapi_scraper.py` relies on three major features to run efficiently while minimizing API costs:

### 1. Query Clustering (The "Turbo" Approach)
Rather than executing a single API call for each specific role (e.g., searching "Data Analyst", then "Business Analyst"), we built large Boolean arrays leveraging the `OR` operators.
*   **Why?** Google limits fetching results deep into the index (usually capping at 30-50 pages). By bundling related roles (e.g., `'("Product" OR "TPM" OR "APM" OR "Product Ops")'`), we ensure we can pull 100 highly verified, dense returns per API credit.

### 2. Google's 32-Word Query Limit
**IMPORTANT LIMITATION:** Google search will silently truncate or ignore any term after the 32nd word in a query string. 
*   If your clusters become too long, the query will silently fail to find the later terms. We solved this by splitting "Mega-Clusters" into focused domains, like "Global Consulting Elite" vs "Boutiques & Internal Strategy". Ensure your combined query strings (University name + operators + cluster keywords) remain under 32 words.

### 3. Hybrid Verification (The "Snippet Bottleneck")
While Google finds the right people using the long formal university name, the returned 160-character metadata snippet is often too short to contain the entire formal name and their job title side-by-side. 
*   **The Problem:** Strict Python-level verification was throwing away 90% of valid results because the snippet was truncated. 
*   **The Solution:** We use the *Long/Strict Formal Name* in the Google Search Query (forcing Google's backend intelligence to find only affiliated individuals). We then use a *Flexible Short Alias List* during the Python-level text verification to ensure we don't accidentally drop valid candidates whose snippets were trimmed.

---

## Configuration & Setup

**Prerequisites:**
```bash
pip install serpapi exa_py rapidfuzz
```

**Running the Scraper:**
1. **API Keys**: Add your API Keys to the top of the respective script.
2. **Target Setup**: Replace `YOUR_UNIVERSITY_FULL_NAME_HERE` with your primary target. Add shorter domain aliases to the `VERIFICATION_COLLEGE_LIST`.
3. **Roles**: We've scaffolded a few high-value clusters in the configuration array, but ensure you tailor the array to domains you care about.
4. **Pagination Limits**: Ensure `RESULTS_PER_PAGE` is set precisely at 100 for cost optimization on SerpApi. `MAX_PAGES_PER_QUERY` handles total index depth—Google reliably provides 5-8 pages of 100 results per niche before exhausting.

### Output
The scripts export a deduplicated CSV containing the `Name`, `Company/Extraction Info`, and the exact `LinkedIn URL` for downstream manual enrichment or API enrichment pipelines (like Apollo.io). A JSON `seen_store.json` continuously updates during the run to handle persistence and prevent duplicates across future, asynchronous runs.
