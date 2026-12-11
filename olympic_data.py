import csv
import difflib
import os
import re
import threading
import unicodedata

CSV_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "data",
    "athlete_events_through_2026.csv",
)

_INDEX_LOCK = threading.Lock()
_LOADED = False

# Core indexed structures (populated once on first Olympic/athlete lookup)
_SUMMARIES = {}          # name_lower -> summary dict
_ORDERED_NAMES = []      # sorted list of name_lower for prefix search
_EXACT_NORMALIZED = {}   # normalized full name -> name_lower
_ALIAS_INDEX = {}        # normalized alias (2+ words) -> list[name_lower]
_SINGLE_WORD_INDEX = {}  # single-word normalized name -> name_lower
_FUZZY_BUCKETS = {}      # (first_char, last_char) -> list[str] of 2-word aliases

_SUFFIX_TOKENS = {"ii", "iii", "iv", "v", "jr", "sr"}

_STOPWORDS = {
    "a", "about", "after", "all", "an", "and", "any", "are", "as", "ask",
    "at", "be", "been", "best", "both", "but", "by", "can", "compare",
    "could", "country", "did", "do", "does", "done", "each", "else",
    "event", "events", "explain", "fast", "few", "find", "first", "for",
    "from", "game", "games", "get", "give", "go", "gold", "good", "got",
    "great", "had", "has", "have", "he", "hello", "help", "her", "here",
    "hey", "hi", "him", "his", "history", "how", "i", "if", "in", "info",
    "into", "is", "it", "its", "just", "know", "last", "list", "like",
    "make", "many", "me", "medal", "medals", "more", "most", "much", "my",
    "name", "new", "no", "not", "now", "of", "ok", "okay", "olympic",
    "olympics", "on", "one", "only", "or", "other", "our", "out", "over",
    "people", "person", "play", "player", "please", "record", "records",
    "say", "see", "she", "show", "silver", "bronze", "so", "some", "sport",
    "sports", "stats", "such", "summer", "tell", "than", "thank", "thanks",
    "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "time", "to", "too", "top", "up", "us", "use", "very",
    "vs", "was", "we", "well", "were", "what", "when", "where", "which",
    "who", "why", "will", "win", "winner", "winter", "with", "won", "world",
    "would", "year", "years", "yes", "you", "your",
}


_TOKEN_RE = re.compile(r"[a-z0-9]+")
_PAREN_RE = re.compile(r"\([^)]*\)")
_QUOTE_RE = re.compile(r'"[^"]*"')
_QUOTE_CAPTURE_RE = re.compile(r'"([^"]+)"')


def _ascii_fold(text):
    if text.isascii():
        return text
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _tokenize(text):
    folded = _ascii_fold(text).lower()
    return _TOKEN_RE.findall(folded)


def _normalize_phrase(text):
    return " ".join(_tokenize(text))


def _extract_aliases(raw_name):
    """Generate clean normalized lookup aliases for an athlete's CSV name."""
    aliases = set()

    # Variant 1: strip parenthetical notes like (-McClure, -Marus), keep quoted nicknames unquoted
    no_parens = _PAREN_RE.sub(" ", raw_name) if "(" in raw_name else raw_name
    with_nick_tokens = _tokenize(no_parens)
    while with_nick_tokens and with_nick_tokens[-1] in _SUFFIX_TOKENS:
        with_nick_tokens.pop()
    if len(with_nick_tokens) >= 2:
        aliases.add(" ".join(with_nick_tokens))

    # Variant 2: strip quoted nicknames (e.g., "Pete", "P. V.") for formal First Last
    has_quotes = '"' in no_parens
    no_quotes = _QUOTE_RE.sub(" ", no_parens) if has_quotes else no_parens
    formal_tokens = _tokenize(no_quotes) if has_quotes else list(with_nick_tokens)
    while formal_tokens and formal_tokens[-1] in _SUFFIX_TOKENS:
        formal_tokens.pop()

    if len(formal_tokens) >= 2:
        aliases.add(" ".join(formal_tokens))
        if len(formal_tokens) >= 3:
            aliases.add(f"{formal_tokens[0]} {formal_tokens[-1]}")

    # Variant 3: quoted nickname + last name (e.g. 'Kathleen Genevieve "Katie" Ledecky' -> 'katie ledecky')
    if has_quotes and formal_tokens:
        quoted_parts = _QUOTE_CAPTURE_RE.findall(no_parens)
        last_name = formal_tokens[-1]
        for nick in quoted_parts:
            nick_tokens = _tokenize(nick)
            if nick_tokens:
                candidate = " ".join(nick_tokens + [last_name])
                if len(candidate.split()) >= 2:
                    aliases.add(candidate)

    return aliases


def _ensure_loaded():
    """Load and index the Olympic CSV once per process."""
    global _LOADED
    if _LOADED:
        return

    with _INDEX_LOCK:
        if _LOADED:
            return

        raw_records = {}

        with open(CSV_FILE, "r", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            for row in reader:
                name = row["Name"].strip()
                if not name:
                    continue

                name_lower = name.lower()
                rec = raw_records.get(name_lower)
                if rec is None:
                    rec = {
                        "id": row["ID"],
                        "name": name,
                        "teams": set(),
                        "nocs": set(),
                        "games": set(),
                        "events": set(),
                        "sports": set(),
                        "medals": {"Gold": 0, "Silver": 0, "Bronze": 0},
                    }
                    raw_records[name_lower] = rec

                medal = row["Medal"].strip()
                if medal in rec["medals"]:
                    rec["medals"][medal] += 1

                team = row["Team"].strip()
                if team:
                    rec["teams"].add(team)

                noc = row["NOC"].strip()
                if noc:
                    rec["nocs"].add(noc)

                game = row["Games"].strip()
                if game:
                    rec["games"].add(game)

                event = row["Event"].strip()
                if event:
                    rec["events"].add(event)

                sport = row["Sport"].strip()
                if sport:
                    rec["sports"].add(sport)

        for name_lower, rec in raw_records.items():
            teams = sorted(rec["teams"])
            nocs = sorted(rec["nocs"])
            games = sorted(rec["games"])
            events = sorted(rec["events"])
            sports = sorted(rec["sports"])

            _SUMMARIES[name_lower] = {
                "id": rec["id"],
                "name": rec["name"],
                "team": teams[0] if teams else "Not available",
                "teams": teams,
                "nocs": nocs,
                "sport": sports[0] if sports else "Not available",
                "sports": sports,
                "medals": rec["medals"],
                "events": events,
                "games": games,
                "appearances": len(games),
            }

            exact_norm = _normalize_phrase(rec["name"])
            if exact_norm and exact_norm not in _EXACT_NORMALIZED:
                _EXACT_NORMALIZED[exact_norm] = name_lower

            tokens = exact_norm.split()
            if len(tokens) == 1 and len(tokens[0]) >= 4 and tokens[0] not in _STOPWORDS:
                if tokens[0] not in _SINGLE_WORD_INDEX:
                    _SINGLE_WORD_INDEX[tokens[0]] = name_lower

            for alias in _extract_aliases(rec["name"]):
                _ALIAS_INDEX.setdefault(alias, []).append(name_lower)
                alias_tokens = alias.split()
                if len(alias_tokens) == 2:
                    bucket_key = (alias_tokens[0][0], alias_tokens[1][0])
                    _FUZZY_BUCKETS.setdefault(bucket_key, []).append(alias)

        # Deduplicate fuzzy bucket entries for faster close-match checks
        for key, bucket in _FUZZY_BUCKETS.items():
            _FUZZY_BUCKETS[key] = list(dict.fromkeys(bucket))

        _ORDERED_NAMES.extend(sorted(_SUMMARIES.keys()))
        _LOADED = True


def preload_index():
    """Explicitly warm up the in-memory Olympic dataset index."""
    _ensure_loaded()


def search_athletes(name):
    """Search athletes by exact or prefix match (up to 10 results)."""
    _ensure_loaded()
    search_name = name.lower().strip()
    if not search_name:
        return []

    results = []
    prefix = search_name + " "

    if search_name in _SUMMARIES:
        s = _SUMMARIES[search_name]
        results.append({
            "ID": s["id"],
            "Name": s["name"],
            "Team": s["team"],
            "NOC": s["nocs"][0] if s["nocs"] else "",
            "Sport": s["sport"],
            "Games": ", ".join(s["games"]),
            "Event": ", ".join(s["events"]),
            "Medals": s["medals"],
        })

    for name_lower in _ORDERED_NAMES:
        if name_lower == search_name:
            continue
        if name_lower.startswith(prefix):
            s = _SUMMARIES[name_lower]
            results.append({
                "ID": s["id"],
                "Name": s["name"],
                "Team": s["team"],
                "NOC": s["nocs"][0] if s["nocs"] else "",
                "Sport": s["sport"],
                "Games": ", ".join(s["games"]),
                "Event": ", ".join(s["events"]),
                "Medals": s["medals"],
            })
            if len(results) >= 10:
                break

    return results[:10]


def get_athlete_summary(name):
    """Return aggregated Olympic summary for an athlete's exact name."""
    _ensure_loaded()
    search_name = name.lower().strip()
    return _SUMMARIES.get(search_name)


def _resolve_alias_candidates(candidates):
    """Resolve alias matches cleanly without conflating distinct unrelated athletes."""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    # If multiple entries share the same sport and appear to be the same athlete
    # across dataset eras (e.g. 'Simone Biles' vs 'Simone Arianne Biles'), pick the
    # highest-medal / most recent primary entry rather than dropping the match.
    sports = {tuple(_SUMMARIES[c]["sports"]) for c in candidates}
    if len(sports) == 1:
        return max(
            candidates,
            key=lambda c: (
                sum(_SUMMARIES[c]["medals"].values()),
                _SUMMARIES[c]["appearances"],
                -len(c),
            ),
        )

    return None


def find_athletes_from_message(
    message,
    max_results=3,
    allow_single_word=False,
    allow_fuzzy=True,
):
    """
    Find up to `max_results` Olympic athletes mentioned in a user message.
    Uses the cached in-memory index for sub-millisecond lookups.
    """
    if not message or not message.strip():
        return []

    _ensure_loaded()
    tokens = _tokenize(message)
    if not tokens:
        return []

    matched_keys = []
    seen_keys = set()
    used_positions = set()

    max_ngram = min(5, len(tokens))

    # Pass 1: exact normalized names and 2+ word aliases (longest match first)
    for n in range(max_ngram, 1, -1):
        for start in range(0, len(tokens) - n + 1):
            span = range(start, start + n)
            if any(pos in used_positions for pos in span):
                continue

            slice_tokens = tokens[start:start + n]
            if all(tok in _STOPWORDS for tok in slice_tokens):
                continue

            phrase = " ".join(slice_tokens)

            matched_key = _EXACT_NORMALIZED.get(phrase)
            if not matched_key:
                matched_key = _resolve_alias_candidates(_ALIAS_INDEX.get(phrase))

            if matched_key and matched_key not in seen_keys:
                seen_keys.add(matched_key)
                matched_keys.append(matched_key)
                used_positions.update(span)
                if len(matched_keys) >= max_results:
                    return [_SUMMARIES[k] for k in matched_keys]

    # Pass 2: optional fuzzy match for 2-word athlete names with minor typos (e.g. "Micheal Phelps")
    if allow_fuzzy and not matched_keys and len(tokens) >= 2:
        for start in range(0, len(tokens) - 1):
            w1, w2 = tokens[start], tokens[start + 1]
            if w1 in _STOPWORDS or w2 in _STOPWORDS:
                continue
            if len(w1) < 3 or len(w2) < 3:
                continue

            bucket = _FUZZY_BUCKETS.get((w1[0], w2[0]))
            if not bucket:
                continue

            phrase = f"{w1} {w2}"
            close = difflib.get_close_matches(phrase, bucket, n=1, cutoff=0.86)
            if close:
                matched_key = _EXACT_NORMALIZED.get(close[0]) or _resolve_alias_candidates(
                    _ALIAS_INDEX.get(close[0])
                )
                if matched_key and matched_key not in seen_keys:
                    seen_keys.add(matched_key)
                    matched_keys.append(matched_key)
                    break

    # Pass 3: single-word athlete names only when explicitly enabled (strong Olympic context)
    if allow_single_word and not matched_keys:
        for tok in tokens:
            if len(tok) < 4 or tok in _STOPWORDS:
                continue
            matched_key = _SINGLE_WORD_INDEX.get(tok)
            if matched_key and matched_key not in seen_keys:
                seen_keys.add(matched_key)
                matched_keys.append(matched_key)
                if len(matched_keys) >= max_results:
                    break

    return [_SUMMARIES[k] for k in matched_keys]


def find_athlete_from_message(message):
    """
    Backward-compatible single-athlete lookup.
    Returns an athlete summary dict if exactly one athlete is matched, else None.
    """
    matches = find_athletes_from_message(message, max_results=2, allow_single_word=False)
    if len(matches) == 1:
        return matches[0]
    return None
