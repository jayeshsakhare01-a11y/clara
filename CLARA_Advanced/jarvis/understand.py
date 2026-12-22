"""Turns the many ways of saying something into one plain command."""
import re

START = (r"^(?:(?:hey|hi|hello|ok|okay) (?=jarvis|clara)|jarvis|clara|please|kindly|can you|could you|"
         r"will you|would you|can u|i want (?:you )?to|i would like (?:you )?to|"
         r"i need (?:you )?to|i just want to|you have to|just|now|also|and|then|so)\b[ ,]*")
END = r"[ ,]*\b(?:please|for me|right now|now|jarvis|clara|bro|yaar)$"

# Whole sentences that mean a fixed command
SAME = {
    "next song": r"(?:play )?(?:another|a different) song|play something else|"
                 r"i (?:don'?t|do not) like this song|agla (?:gaana|gana|song)|"
                 r"(?:gaana|gana|song) (?:change|badlo)(?: karo| kar do)?",
    "pause": r"(?:stop|pause) playing|turn off (?:the )?(?:music|song)|"
             r"(?:gaana|gana|song|music|video) (?:band|stop|pause) (?:karo|kar do|kar)",
    "play music": r"start (?:the )?(?:music|song)|turn on (?:the )?music",
    "volume up": r"(?:increase|raise|turn up)(?: the)? (?:volume|sound)|(?:make it )?louder|"
                 r"(?:awaaz|awaz|volume) (?:badhao|badha do|tez karo)",
    "volume down": r"(?:decrease|reduce|lower|turn down)(?: the)? (?:volume|sound)|"
                   r"(?:make it )?(?:quieter|softer)|(?:awaaz|awaz|volume) (?:kam karo|kam kar do)",
}
# Hindi puts the verb last: "chrome kholo"
LAST = [
    (r"(?:kholo|khol do|khol de|open karo|open kar do|chalu karo)", "open"),
    (r"(?:band karo|band kar do)", "close"),
    (r"(?:bajao|baja do|chalao|chala do|lagao|laga do|play karo|play kar do)", "play"),
    (r"(?:search karo|search kar do|dhundo)", "search"),
]
FIRST = [
    (r"(?:launch|start(?! playing)|run|open up)", "open"),
    (r"(?:put on|listen to|start playing)", "play"),
    (r"(?:look up)", "search google for"),
    (r"(?:shut|quit)", "close"),
]


def normalize(text: str) -> str:
    said = " ".join(text.lower().replace("\u2019", "'").split()).strip(" .,?!")
    previous = None
    while said != previous:  # peel off polite words at both ends
        previous = said
        said = re.sub(END, "", re.sub(START, "", said)).strip(" .,?!")

    for command, pattern in SAME.items():
        if re.fullmatch(pattern, said):
            return command
    for verbs, english in LAST:
        if m := re.fullmatch(rf"(.+?) {verbs}", said):
            said = f"{english} {m[1]}"
    for verbs, english in FIRST:
        said = re.sub(rf"^{verbs}\b(?= )", english, said)

    # "play youtube pe kesariya" -> "play kesariya on youtube"
    said = re.sub(r"^play (youtube|spotify) (?:pe|par|on) (.+)$", r"play \2 on \1", said)
    said = re.sub(r"^go to (?=youtube$|google$|spotify$)", "open ", said)
    said = re.sub(r"^open (?:google chrome|chrome|google) and search(?: for)? ",
                  "search google for ", said)
    said = re.sub(r"^(open|close) (?:the |my )?(.+?) (?:app|application|browser|software|program)$",
                  r"\1 \2", said)
    return said
