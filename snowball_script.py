import requests
import pandas as pd
import time
import urllib.parse

# ================= CONFIG =================

HEADERS = {
    "User-Agent": "SLR-Snowballing-Tool/1.0 (your_email@example.com)"
}

SLEEP = 1
PER_PAGE = 200

# ================= SAFE REQUEST =================

def safe_request(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code == 200:
            time.sleep(SLEEP)
            return r
        else:
            print("⚠️ Status:", r.status_code)
            return None
    except Exception as e:
        print("Error:", e)
        return None

# ================= GET OPENALEX WORK =================

def get_openalex_work(identifier):

    if str(identifier).startswith("W"):
        url = f"https://api.openalex.org/works/{identifier}"
    else:
        encoded = urllib.parse.quote(identifier)
        url = f"https://api.openalex.org/works/https://doi.org/{encoded}"

    r = safe_request(url)
    if not r:
        return None

    return r.json()

# ================= EXTRACT METADATA =================

def extract_metadata(work_json):

    if not work_json:
        return None

    doi = work_json.get("doi")
    if doi:
        doi = doi.replace("https://doi.org/", "")

    return {
        "doi": doi,
        "openalex_id": work_json.get("id", "").replace("https://openalex.org/", ""),
        "title": work_json.get("title"),
        "year": work_json.get("publication_year"),
        "journal": work_json.get("host_venue", {}).get("display_name"),
        "authors": "; ".join([
            a["author"]["display_name"]
            for a in work_json.get("authorships", [])
        ])
    }

# ================= BACKWARD (Crossref) =================

def get_backward_dois(doi):

    encoded = urllib.parse.quote(doi)
    url = f"https://api.crossref.org/works/{encoded}"

    r = safe_request(url)
    if not r:
        return []

    try:
        refs = r.json()["message"].get("reference", [])
        return [ref.get("DOI") for ref in refs if ref.get("DOI")]
    except:
        return []

# ================= FORWARD (OpenAlex) =================

def get_forward_works(openalex_id):

    forward = []
    page = 1

    while True:
        url = (
            f"https://api.openalex.org/works"
            f"?filter=cites:{openalex_id}"
            f"&per-page={PER_PAGE}"
            f"&page={page}"
        )

        r = safe_request(url)
        if not r:
            break

        data = r.json()
        results = data.get("results", [])

        if not results:
            break

        forward.extend(results)
        page += 1

    return forward

# ================= LOAD SEED PAPERS =================

df = pd.read_excel("seed_papers.xlsx")
df.columns = df.columns.str.strip().str.lower()

main_dois = df["doi"].dropna().unique()

print("Total seed papers:", len(main_dois))

# ================= STORAGE STRUCTURES =================

seed_rows = []
generated_papers = {}
seed_doi_set = set()

def add_generated(meta):
    if not meta:
        return

    key = meta["doi"] if meta["doi"] else meta["openalex_id"]

    # Avoid duplicating seed papers
    if meta["doi"] in seed_doi_set:
        return

    if key not in generated_papers:
        generated_papers[key] = meta

# ================= MAIN LOOP =================

for i, doi in enumerate(main_dois, 1):

    print(f"\nProcessing {i}/{len(main_dois)}: {doi}")

    main_work = get_openalex_work(doi)

    if not main_work:
        print("Not found in OpenAlex")
        continue

    main_meta = extract_metadata(main_work)
    main_meta["relation"] = "main"
    main_meta["main_paper"] = doi

    seed_rows.append(main_meta)
    seed_doi_set.add(main_meta["doi"])

    openalex_id = main_meta["openalex_id"]

    # -------- FORWARD --------
    forward_works = get_forward_works(openalex_id)
    print("  ↪ Forward:", len(forward_works))

    for work in forward_works:
        meta = extract_metadata(work)
        if meta:
            meta["relation"] = "forward"
            meta["main_paper"] = doi
            add_generated(meta)

    # -------- BACKWARD --------
    backward_dois = get_backward_dois(main_meta["doi"])
    print("  ↩ Backward:", len(backward_dois))

    for ref_doi in backward_dois:
        work = get_openalex_work(ref_doi)
        if work:
            meta = extract_metadata(work)
            if meta:
                meta["relation"] = "backward"
                meta["main_paper"] = doi
                add_generated(meta)

# ================= SAVE RESULTS =================

generated_rows = list(generated_papers.values())
final_rows = seed_rows + generated_rows

result_df = pd.DataFrame(final_rows)

result_df.to_excel("SLR_Snowballing_FULL_Metadata.xlsx", index=False)

print("\nFinished Successfully")
print("Seed papers:", len(seed_rows))
print("Generated unique papers:", len(generated_rows))
print("Total saved:", len(result_df))