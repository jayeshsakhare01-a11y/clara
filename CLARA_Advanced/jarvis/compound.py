"""Splits 'open Spotify and skip the song' into separate commands."""
import re

from .understand import normalize

VERB = (r"(?:open|close|play|search|skip|next|previous|pause|resume|stop|volume|increase|"
        r"decrease|reduce|lower|set|mute|unmute|turn|forward|rewind|scroll|type|lock|watch|"
        r"keep|sort|arrange|launch|start|tell|take|change|go to|weather|battery|what|google)\b")
FILLER = r"(?:(?:i )?(?:just |also )?(?:want to |would like to )?)?(?:please |can you )?"
JOIN = rf"\s*(?:\band then\b|\band also\b|\bafter that\b|\bthen\b|\band\b|,|\.)\s+(?={FILLER}{VERB})"
APP = r"(?:chrome|spotify|youtube|notepad|calculator|vs code|whatsapp|instagram|gmail|google)"
# here "and" is part of the text itself
KEEP_WHOLE = r"(?:type|take a note|add a note|remind me)\b"
# after a Google search, split only before an unmistakable command
CLEAR = (rf"(?:(?:open|launch) {APP}|lock my pc|(?:skip|change) the song|next song|"
         r"skip song \d+ times|pause|stop the music|resume the song|volume (?:up|down)|"
         r"(?:increase|decrease)(?: the)? (?:volume|brightness)(?: to \d+%?)?|"
         r"play [\w ]+?|search google for [\w ]+?)")


def split(text: str) -> list[str]:
    said = " ".join(text.lower().split()).strip(" .?!")
    core = normalize(said)
    if re.match(KEEP_WHOLE, core):
        return [text]
    join = JOIN
    if re.match(r"(?:search google for|google) ", core):
        join = JOIN.split(r"\s+(?=")[0] + rf"\s+(?={FILLER}{CLEAR}(?: please| for me)?(?:$| and| then|,|\.))"
    # "open chrome and notepad" means two apps
    said = re.sub(rf"\b(open|close) ({APP}) and ({APP})$", r"\1 \2 and \1 \3", said)
    parts = [re.sub(rf"^{FILLER}(?={VERB})", "", p).strip(" ,.") for p in re.split(join, said)]
    parts = [re.sub(r" (?:please|for me|now)$", "", p) for p in parts]
    parts = [re.sub(r"^(?:watch|see) ", "play ", p) for p in parts if p]
    if len(parts) < 2:
        return [text]

    merged, site = [], None
    for index, part in enumerate(parts):
        following = parts[index + 1] if index + 1 < len(parts) else ""
        opener = re.search(r"\b(?:open|go to) (spotify|youtube)$", part)
        if opener and re.match(r"(?:play|search) (?!google)", following):
            site = opener[1]  # the search itself will open the app
            continue
        if re.search(r"\bopen (?:google )?(?:chrome|google)$", part) and re.match(
                r"search (?!google)", following):
            continue
        if site and re.match(r"(?:play|search) ", part) and not re.search(r"(spotify|youtube)", part):
            part = f"{part} on {site}"
        merged.append(part)
    return merged
