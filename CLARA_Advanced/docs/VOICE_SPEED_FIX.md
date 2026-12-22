# Voice delay fix (30-45 s when music plays)

Cause (reproduced in simulation): CLARA decided you had stopped speaking when the sound fell below the level it
measured in a quiet room. Music from the speakers kept the sound above that level, so it recorded until the limit
(45 s) and then sent all of it to Google.

Changes
- jarvis/voice.py: end of speech is judged against your own voice level; hands-free mode tracks room noise so steady
  music alone does not start a recording; longest command is now 30 s; the first misheard word is repaired
  ("paws the song" -> "pause the song"); timings are recorded.
- jarvis/ducking.py (new): lowers the Windows volume while CLARA listens and restores it (DUCK_VOLUME=no turns it off).
- jarvis/local_brain.py: the free local AI waits at most 12 s instead of 30 s.
- main.py: prints "(timing: ...)" when a reply takes over 6 s, or always when CLARA_TIMING=1.
- spotify.py is unchanged.
