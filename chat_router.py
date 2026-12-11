from collections import OrderedDict
from dataclasses import dataclass, field
import re
import threading

from olympic_data import find_athletes_from_message


GENERAL_SYSTEM_PROMPT = """You are OLY Chat, a warm, intelligent, and helpful AI assistant with special expertise in the Olympic Games.

How to respond:
- Communicate naturally, clearly, and conversationally—just like ChatGPT.
- Handle everyday conversation, friendly banter, jokes, general knowledge, educational topics, technical explanations, and programming help seamlessly.
- Understand simple, informal English, abbreviations, short replies, and common spelling mistakes gracefully without correcting the user awkwardly.
- Use conversation history naturally so follow-up questions and pronouns ("that", "why", "give an example", "tell me more", "another one") make complete sense.
- Never force an Olympic or sports angle into non-Olympic questions. If the user asks about coding, science, daily life, or humor, answer that directly.
- When the user asks about the Olympics, sports rules, Olympic history, or athletes, provide accurate, engaging, beginner-friendly answers."""

OLYMPIC_STRICT_RULES = """
OLYMPIC DATA ACCURACY RULES:
- Use the verified athlete record(s) below as the source of truth for medal counts, teams/countries, sports, games, and events shown in the record.
- Never invent, alter, or guess medal counts or Olympic results not present in the verified record.
- If Country/Team is "Not available", state that the available record does not specify the country/team.
- You may share brief, helpful general background about the athlete or sport, clearly distinguishing general background from the verified record facts.
- Never mention "CSV", "dataset", or "database".
- If the user's message also contains a non-Olympic question (mixed request), answer every part naturally."""

ATHLETE_OPTIONAL_RULES = """
OPTIONAL ATHLETE RECORD NOTE:
- An Olympic record matching a name in the user's message is attached below.
- If the user is asking about this Olympic athlete, follow the Olympic data accuracy rules strictly (exact medal counts, teams, events, games; never mention CSV/database).
- If the user clearly means a different famous figure, fictional character, or non-Olympic topic, answer what they actually mean naturally and do NOT force an Olympic connection."""


@dataclass
class SessionContext:
    messages: list = field(default_factory=list)
    last_athletes: list = field(default_factory=list)
    last_route: str = ""


class ConversationStore:
    """Thread-safe in-memory store for recent multi-turn conversation context."""

    def __init__(self, max_sessions=500, max_messages=20):
        self._sessions = OrderedDict()
        self._lock = threading.Lock()
        self._max_sessions = max_sessions
        self._max_messages = max_messages

    def _get_or_create(self, session_id):
        ctx = self._sessions.get(session_id)
        if ctx is None:
            ctx = SessionContext()
            self._sessions[session_id] = ctx
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)
        else:
            self._sessions.move_to_end(session_id)
        return ctx

    def get_history(self, session_id):
        if not session_id:
            return []
        with self._lock:
            ctx = self._sessions.get(session_id)
            if not ctx:
                return []
            self._sessions.move_to_end(session_id)
            return [dict(m) for m in ctx.messages]

    def get_last_athletes(self, session_id):
        if not session_id:
            return []
        with self._lock:
            ctx = self._sessions.get(session_id)
            if not ctx:
                return []
            return list(ctx.last_athletes)

    def append_turn(self, session_id, user_message, assistant_reply, route="", athletes=None):
        if not session_id:
            return
        with self._lock:
            ctx = self._get_or_create(session_id)
            ctx.messages.append({"role": "user", "content": user_message[:1500]})
            ctx.messages.append({"role": "assistant", "content": assistant_reply[:2500]})
            if len(ctx.messages) > self._max_messages:
                ctx.messages = ctx.messages[-self._max_messages:]
            ctx.last_route = route
            if athletes is not None:
                ctx.last_athletes = list(athletes)

    def clear(self, session_id):
        if not session_id:
            return
        with self._lock:
            self._sessions.pop(session_id, None)


# Global conversation store for app.py
conversation_store = ConversationStore()

# Regex & keyword sets for fast intent classification
_PUNCT_STRIP_RE = re.compile(r"[^\w\s']")
_REPEAT_CHAR_RE = re.compile(r"(.)\1{2,}")
_ADDRESS_TAIL_RE = re.compile(r"\b(?:oly chat|oly|there|bot|ai|buddy|friend|bro|mate|dude)\b")

_GREETING_EXACT = {
    "hi", "hii", "hello", "helo", "helloo", "hey", "heyy", "yo", "hola",
    "namaste", "hiya", "sup", "wassup", "whatsup", "whats up", "what's up",
    "gm", "gn", "good morning", "gud morning", "gd morning",
    "good afternoon", "gud afternoon", "good evening", "gud evening", "gd evening",
    "good night", "gud night",
}

_CHECKIN_EXACT = {
    "how are you", "how r u", "how are u", "hw r u", "hru",
    "how are you doing", "how you doing", "how u doing",
    "how is it going", "hows it going", "how's it going",
    "how do you do", "whats up", "what's up", "wassup", "sup",
    "what are you doing", "what r u doing", "whatcha doing", "wyd",
    "are you there", "u there", "you there",
}

_THANKS_EXACT = {
    "thanks", "thank you", "thankyou", "thank u", "thx", "thnx", "ty", "tysm",
    "thanks a lot", "thank you so much", "many thanks", "appreciate it",
    "much appreciated",
}

_APOLOGY_EXACT = {
    "sorry", "im sorry", "i'm sorry", "my bad", "apologies", "oops",
    "so sorry", "forgive me", "pardon",
}

_GOODBYE_EXACT = {
    "bye", "byee", "goodbye", "good bye", "see you", "see ya", "cya",
    "ttyl", "talk to you later", "take care", "catch you later", "bye bye",
}

_ACK_EXACT = {
    "ok", "okay", "k", "kk", "cool", "nice", "great", "awesome", "got it",
    "understood", "alright", "aight", "sounds good", "haha", "hahaha", "lol", "lmao",
}

_CONTINUATION_ACK = {
    "ok", "okay", "sure", "yes", "yeah", "yep", "alright", "sounds good", "go ahead",
}

_OLYMPIC_KEYWORDS = {
    "olympic", "olympics", "olympiad", "olympian", "olympians",
    "paralympic", "paralympics", "ioc",
    "medal", "medals", "gold medal", "silver medal", "bronze medal",
    "medal tally", "medal count", "podium", "torch", "olympic rings",
    "summer games", "winter games", "host city", "olympic record",
    "world record", "athlete", "athletes",
}

_SPORT_KEYWORDS = {
    "archery", "athletics", "badminton", "basketball", "biathlon", "bobsleigh",
    "boxing", "canoeing", "cricket", "curling", "cycling", "diving",
    "equestrian", "fencing", "figure skating", "football", "golf", "gymnastics",
    "handball", "hockey", "hurdles", "javelin", "judo", "karate", "kayaking",
    "luge", "marathon", "pentathlon", "rowing", "rugby", "sailing", "shooting",
    "skating", "skeleton", "skiing", "snowboarding", "soccer", "softball",
    "sprint", "swimming", "table tennis", "taekwondo", "tennis", "track and field",
    "triathlon", "volleyball", "water polo", "weightlifting", "wrestling",
}

_SPORT_CONTEXT_WORDS = {
    "olympic", "olympics", "medal", "medals", "gold", "silver", "bronze",
    "record", "records", "rules", "score", "scoring", "equipment", "court",
    "pool", "track", "field", "event", "events", "match", "tournament",
    "champion", "championship", "won", "win", "winner", "country", "team",
    "history", "origin", "athlete", "player", "players", "game", "games",
}

_GENERAL_TECH_KEYWORDS = {
    "algorithm", "api", "array", "async", "await", "backend", "bash", "binary",
    "bug", "c++", "class", "code", "coding", "compile", "css", "database",
    "debug", "dictionary", "docker", "error", "exception", "flask", "frontend",
    "function", "git", "github", "html", "http", "java", "javascript", "json",
    "linux", "list", "loop", "mysql", "node", "pandas", "program", "programming",
    "python", "query", "react", "recursion", "regex", "script", "server", "sql",
    "string", "syntax", "typescript", "variable",
}

_PERSON_LOOKUP_CUES = (
    "who is ", "who was ", "tell me about ", "about ", "info on ",
    "information on ", "stats for ", "medals of ", "medals did ",
    "compare ", " vs ", " versus ",
)

_PRONOUN_FOLLOWUP_TOKENS = {
    "he", "she", "they", "him", "her", "his", "their", "them",
    "that athlete", "this athlete",
}


def _normalize_phatic(message):
    text = message.lower().strip()
    text = _PUNCT_STRIP_RE.sub(" ", text)
    text = _REPEAT_CHAR_RE.sub(r"\1\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Collapse e.g. "hii" -> "hi", "heyy" -> "hey", "byee" -> "bye"
    for long_form, short_form in (
        ("hii", "hi"),
        ("heyy", "hey"),
        ("yoo", "yo"),
        ("byee", "bye"),
        ("okk", "ok"),
    ):
        text = re.sub(rf"\b{long_form}\b", short_form, text)
    return text


def _strip_address_words(norm_text):
    stripped = _ADDRESS_TAIL_RE.sub("", norm_text)
    return re.sub(r"\s+", " ", stripped).strip()


def try_fast_conversational_reply(message, user_name=None, history=None):
    """
    Return an instant natural reply for pure greetings, check-ins, thanks,
    apologies, goodbyes, and standalone acknowledgements.
    Returns None for anything requiring OpenAI intelligence or context continuation.
    """
    raw = (message or "").strip()
    if not raw or len(raw) > 60:
        return None

    norm = _normalize_phatic(raw)
    if not norm:
        return None

    core = _strip_address_words(norm)
    if not core:
        core = norm

    # If the previous assistant message ended with a question, let OpenAI handle
    # short affirmative/continuation answers like "ok", "sure", "yes".
    if history:
        last_msg = history[-1]
        if last_msg.get("role") == "assistant" and last_msg.get("content", "").strip().endswith("?"):
            if core in _CONTINUATION_ACK:
                return None

    name_prefix = f" {user_name}" if user_name else ""

    # Pure greetings
    if core in _GREETING_EXACT:
        if "morning" in core or core == "gm":
            return f"Good morning{name_prefix}! ☀️ How's your day going? What can I help you with?"
        if "afternoon" in core:
            return f"Good afternoon{name_prefix}! 😊 How can I help you today?"
        if "evening" in core:
            return f"Good evening{name_prefix}! 🌙 What's on your mind tonight?"
        if "night" in core or core == "gn":
            return f"Good night{name_prefix}! 🌙 Rest well, and feel free to chat anytime."
        if core in {"whats up", "what's up", "wassup", "sup"}:
            return f"Not much{name_prefix}—just here and ready to help! 😊 What's on your mind?"
        return f"Hey{name_prefix}! 👋 How can I help you today?"

    # Check-ins
    if core in _CHECKIN_EXACT:
        if "what are you doing" in core or "what r u doing" in core or "whatcha doing" in core or core == "wyd":
            return (
                f"Just hanging out here, ready to help{name_prefix}! "
                "Whether you want to chat, learn something new, debug code, or talk Olympics, I'm all ears. What are you up to?"
            )
        if "there" in core:
            return f"Yep, I'm right here{name_prefix}! 😊 What can I help you with?"
        return f"I'm doing great, thanks for asking{name_prefix}! 😊 How are you doing, and what can I help you with today?"

    # Thanks
    if core in _THANKS_EXACT:
        return f"You're very welcome{name_prefix}! 😊 Let me know if there's anything else I can help with."

    # Apologies
    if core in _APOLOGY_EXACT:
        return "No worries at all! 😊 How can I help you?"

    # Goodbyes
    if core in _GOODBYE_EXACT:
        return f"Goodbye{name_prefix}! 👋 Take care, and come back anytime!"

    # Simple acknowledgements (non-continuing)
    if core in _ACK_EXACT:
        if core in {"haha", "hahaha", "lol", "lmao"}:
            return "Glad that got a smile! 😄 Want to chat about something else or hear another one?"
        return "Got it! 👍 Just let me know whenever you need anything."

    return None


def _contains_any_phrase(text_lower, tokens_set, phrases):
    for phrase in phrases:
        if " " in phrase:
            if phrase in text_lower:
                return True
        elif phrase in tokens_set:
            return True
    return False


def detect_olympic_intent(message):
    """Return True when the message explicitly relates to the Olympics or sports."""
    text_lower = message.lower()
    tokens = set(re.findall(r"[a-z0-9+]+", text_lower))

    if _contains_any_phrase(text_lower, tokens, _OLYMPIC_KEYWORDS):
        return True

    if _contains_any_phrase(text_lower, tokens, _SPORT_KEYWORDS):
        if _contains_any_phrase(text_lower, tokens, _SPORT_CONTEXT_WORDS) or len(tokens) <= 6:
            return True

    return False


def detect_general_tech_intent(message):
    """Return True when the message has programming/technical or pure general cues."""
    text_lower = message.lower()
    tokens = set(re.findall(r"[a-z0-9+]+", text_lower))
    return _contains_any_phrase(text_lower, tokens, _GENERAL_TECH_KEYWORDS)


def _should_check_athletes(message, has_olympic_intent, has_tech_intent):
    """Decide whether searching the Olympic athlete index makes sense for this message."""
    if has_olympic_intent:
        return True

    # Capitalized multi-word proper names anywhere in a sentence (e.g. mixed questions)
    if re.search(r"\b[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}\b", message):
        return True

    # Skip athlete scanning for clear coding/technical prompts unless Olympic words exist
    if has_tech_intent:
        return False

    text_lower = message.lower().strip()
    if any(cue in text_lower for cue in _PERSON_LOOKUP_CUES):
        return True

    tokens = re.findall(r"[a-zA-Z]+", message)
    # Short queries like "Michael Phelps" or "Usain Bolt"
    if 2 <= len(tokens) <= 5:
        return True

    return False


def _is_athlete_pronoun_followup(message, history, last_athletes, has_tech_intent):
    """Check if the user is asking a follow-up about the athlete(s) from the prior turn."""
    if not last_athletes or has_tech_intent:
        return False

    text_lower = message.lower()
    tokens = set(re.findall(r"[a-z]+", text_lower))

    has_pronoun = any(
        (p in text_lower if " " in p else p in tokens)
        for p in _PRONOUN_FOLLOWUP_TOKENS
    )
    has_olympic_followup = bool(
        tokens & {"medal", "medals", "gold", "silver", "bronze", "event", "events", "sport", "country", "team", "games", "win", "won", "appearances"}
    )

    if has_pronoun and (has_olympic_followup or len(tokens) <= 12):
        return True

    # Short direct follow-ups right after an athlete answer (e.g. "Which events?" / "What country?")
    if len(tokens) <= 6 and has_olympic_followup:
        return True

    return False


def format_athletes_context(athletes):
    """Format verified Olympic athlete records cleanly for the AI prompt."""
    blocks = []
    for athlete in athletes:
        events_text = "\n".join("• " + event for event in athlete["events"]) or "• Not available"
        games_text = ", ".join(athlete["games"]) if athlete.get("games") else "Not available"
        blocks.append(
            f"Athlete: {athlete['name']}\n"
            f"Country/Team: {athlete['team']}\n"
            f"Sport: {athlete['sport']}\n"
            f"Olympic Games: {games_text}\n"
            f"Gold medals: {athlete['medals']['Gold']}\n"
            f"Silver medals: {athlete['medals']['Silver']}\n"
            f"Bronze medals: {athlete['medals']['Bronze']}\n"
            f"Events:\n{events_text}"
        )
    return "\n\n---\n\n".join(blocks)


def route_message(message, user_name=None, history=None, last_athletes=None):
    """
    Classify a user message into:
    - casual_fast: instant natural response without CSV or OpenAI calls
    - athlete_ai: Olympic athlete response backed by verified records
    - olympic_ai: general Olympic/sports question via OpenAI
    - mixed_ai: combined general/technical + Olympic/athlete question
    - general_ai: everyday chat, jokes, education, programming, general knowledge
    """
    fast_reply = try_fast_conversational_reply(
        message, user_name=user_name, history=history
    )
    if fast_reply is not None:
        return {
            "route": "casual_fast",
            "fast_reply": fast_reply,
            "athletes": [],
            "athlete_is_strict": False,
        }

    has_olympic = detect_olympic_intent(message)
    has_tech = detect_general_tech_intent(message)

    athletes = []
    if _should_check_athletes(message, has_olympic, has_tech):
        athletes = find_athletes_from_message(
            message,
            max_results=3,
            allow_single_word=has_olympic,
            allow_fuzzy=True,
        )

    is_followup_athlete = False
    if not athletes and _is_athlete_pronoun_followup(
        message, history or [], last_athletes or [], has_tech
    ):
        athletes = list(last_athletes)
        is_followup_athlete = True

    if athletes:
        athlete_is_strict = bool(has_olympic or is_followup_athlete)
        if has_tech and athlete_is_strict:
            route = "mixed_ai"
        elif athlete_is_strict:
            route = "athlete_ai"
        elif has_tech:
            route = "mixed_ai" if has_olympic else "general_ai"
        else:
            # Person/name query without explicit Olympic keywords (e.g. "Who is Michael Phelps?"
            # or "Who is Harry Potter?"): pass verified record as optional context so AI uses it
            # when the user means the Olympian and answers naturally otherwise.
            route = "general_ai"
        return {
            "route": route,
            "fast_reply": None,
            "athletes": athletes,
            "athlete_is_strict": athlete_is_strict,
        }

    if has_olympic and has_tech:
        route = "mixed_ai"
    elif has_olympic:
        route = "olympic_ai"
    else:
        route = "general_ai"

    return {
        "route": route,
        "fast_reply": None,
        "athletes": [],
        "athlete_is_strict": False,
    }


def build_ai_request(message, routing, history=None, user_name=None):
    """Build (instructions, input_messages) for OpenAI responses.create."""
    instructions = GENERAL_SYSTEM_PROMPT
    if user_name:
        instructions += f"\n\nThe user's name is {user_name}."

    athletes = routing.get("athletes") or []
    if athletes:
        if routing.get("athlete_is_strict"):
            instructions += "\n" + OLYMPIC_STRICT_RULES
        else:
            instructions += "\n" + ATHLETE_OPTIONAL_RULES

    input_messages = list(history or [])

    if athletes:
        athlete_context = format_athletes_context(athletes)
        label = (
            "Verified Olympic athlete information:"
            if routing.get("athlete_is_strict")
            else "Optional Olympic dataset reference (use ONLY if the user means this Olympic athlete):"
        )
        user_payload = f"{message}\n\n[{label}]\n{athlete_context}"
    else:
        user_payload = message

    input_messages.append({"role": "user", "content": user_payload})
    return instructions, input_messages
