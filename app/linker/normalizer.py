"""Normalization utilities for URLs, DOIs, and text tokens."""

import re
from typing import List, Optional, Set
from urllib.parse import urlparse

# Non-repository GitHub paths and usernames that are not valid target repos
RESERVED_GITHUB_PATHS: Set[str] = {
    "about",
    "actions",
    "collections",
    "contact",
    "enterprise",
    "events",
    "explore",
    "features",
    "login",
    "marketplace",
    "orgs",
    "pricing",
    "security",
    "settings",
    "signup",
    "site",
    "sponsors",
    "topics",
    "trending",
}

# English stop words to filter out when extracting distinctive title tokens
STOP_WORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can't", "cannot", "could", "couldn't",
    "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during",
    "each", "few", "for", "from", "further", "had", "hadn't", "has", "hasn't",
    "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her", "here",
    "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i",
    "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's",
    "its", "itself", "let's", "me", "more", "most", "mustn't", "my", "myself",
    "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other", "ought",
    "our", "ours", "ourselves", "out", "over", "own", "same", "shan't", "she",
    "she'd", "she'll", "she's", "should", "shouldn't", "so", "some", "such",
    "than", "that", "that's", "the", "their", "theirs", "them", "themselves",
    "then", "there", "there's", "these", "they", "they'd", "they'll", "they're",
    "they've", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which",
    "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would",
    "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours",
    "yourself", "yourselves",
    # Academic stopwords
    "using", "via", "towards", "based", "approach", "novel", "study", "analysis",
    "system", "method", "evaluation", "framework", "application", "model",
}


def clean_doi(doi: Optional[str]) -> str:
    """Normalize DOI string by stripping URL prefixes, whitespace, and trailing slashes."""
    if not doi:
        return ""
    cleaned = doi.strip()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi.org/",
        "dx.doi.org/",
        "doi:",
    ):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix):]
    return cleaned.strip("/").strip()


def extract_doi_variants(doi: Optional[str]) -> List[str]:
    """Generate search variants for a DOI (including arXiv ID if applicable)."""
    cleaned = clean_doi(doi)
    if not cleaned:
        return []

    variants = [cleaned]
    # Check arXiv pattern (e.g. 10.48550/arXiv.2212.04356 or arXiv.2212.04356)
    arxiv_match = re.search(r'arXiv\.([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)', cleaned, re.IGNORECASE)
    if arxiv_match:
        arxiv_id = arxiv_match.group(1)
        variants.extend([arxiv_id, f"arXiv:{arxiv_id}"])

    return list(dict.fromkeys(variants))


def normalize_github_url(url: Optional[str]) -> Optional[str]:
    """Normalize a GitHub repository URL or 'owner/repo' into canonical 'owner/repo' format.
    
    Rules:
    - Strips trailing punctuation (., ;, :, ), ], >, quotes)
    - Strips '.git' suffix
    - Strips subpaths like /tree/..., /blob/..., /releases/..., /issues/..., etc.
    - Excludes non-repository GitHub URLs (e.g. /topics, /explore, user profiles without repo)
    - Returns 'owner/repo' or None if invalid
    """
    if not url:
        return None

    cleaned = url.strip()
    # Strip common enclosing punctuation
    cleaned = re.sub(r'^[<\(\[\'"]+|[>\)\]\'",;:\.!?]+$', '', cleaned)

    # Check if already simple owner/repo (e.g. "google-deepmind/alphafold" or "owner/repo.git")
    if "/" in cleaned and not cleaned.startswith(("http://", "https://", "github.com", "www.github.com")):
        parts = [p.strip() for p in cleaned.split("/") if p.strip()]
        if len(parts) >= 2:
            owner, repo = parts[0], parts[1]
            if repo.lower().endswith(".git"):
                repo = repo[:-4]
            repo = re.sub(r'[>\)\]\'",;:\.!?]+$', '', repo)
            if owner.lower() not in RESERVED_GITHUB_PATHS:
                valid_name_re = re.compile(r'^[A-Za-z0-9_.-]+$')
                if valid_name_re.match(owner) and valid_name_re.match(repo):
                    return f"{owner}/{repo}"

    # Ensure protocol for urlparse
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned

    try:
        parsed = urlparse(cleaned)
    except Exception:
        return None

    netloc = parsed.netloc.lower()
    if netloc not in ("github.com", "www.github.com"):
        return None

    # Split path segments
    raw_path = parsed.path.strip("/")
    if not raw_path:
        return None

    segments = [s.strip() for s in raw_path.split("/") if s.strip()]
    if len(segments) < 2:
        return None

    owner, repo = segments[0], segments[1]

    # Clean punctuation and .git
    owner = re.sub(r'^[<\(\[\'"]+|[>\)\]\'",;:\.!?]+$', '', owner)
    repo = re.sub(r'^[<\(\[\'"]+|[>\)\]\'",;:\.!?]+$', '', repo)

    if repo.lower().endswith(".git"):
        repo = repo[:-4]

    # Clean any trailing punctuation that might remain
    repo = re.sub(r'[>\)\]\'",;:\.!?]+$', '', repo)

    if not owner or not repo:
        return None

    if owner.lower() in RESERVED_GITHUB_PATHS:
        return None

    # GitHub owner/repo valid characters regex
    valid_name_re = re.compile(r'^[A-Za-z0-9_.-]+$')
    if not valid_name_re.match(owner) or not valid_name_re.match(repo):
        return None

    return f"{owner}/{repo}"


def extract_github_urls(text: Optional[str]) -> List[str]:
    """Extract and normalize all unique GitHub repository full names (owner/repo) from text."""
    if not text:
        return []

    # Broad regex pattern matching github.com links
    pattern = re.compile(
        r'(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^\s<>"\'\)]*)?',
        re.IGNORECASE,
    )

    found_repos: List[str] = []
    seen: Set[str] = set()

    for match in pattern.finditer(text):
        raw_match = match.group(0)
        norm = normalize_github_url(raw_match)
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            found_repos.append(norm)

    return found_repos


def extract_distinctive_tokens(text: Optional[str], min_length: int = 3) -> List[str]:
    """Extract distinctive, non-stopword tokens from paper title or text."""
    if not text:
        return []

    # Replace punctuation with whitespace
    clean_text = re.sub(r'[^A-Za-z0-9\s-]', ' ', text.lower())
    tokens = clean_text.split()

    distinctive: List[str] = []
    seen: Set[str] = set()

    for tok in tokens:
        # Also handle hyphenated words (e.g., 'multi-task' -> 'multi', 'task')
        sub_tokens = [s for s in tok.split('-') if s] if '-' in tok else [tok]
        for t in sub_tokens:
            if len(t) >= min_length and t not in STOP_WORDS and t not in seen:
                seen.add(t)
                distinctive.append(t)

    return distinctive
