# Free voices for CLARA

CLARA tries voices in this order and tells you (once) why one failed:
1. Cartesia (free plan, key + voice ID)   2. ElevenLabs (key)   3. Microsoft Edge voices (free, no key)   4. Windows voice (offline)

## A. No key at all: Edge voices (already built in)
Say "change your voice", or set any voice name in .env, for example EDGE_VOICE=en-IN-NeerjaNeural.
List the names: `.\.venv\Scripts\edge-tts.exe --list-voices`

## B. Free key + voice ID: Cartesia
1. Sign up at https://play.cartesia.ai (no card).  2. Keys: https://play.cartesia.ai/keys  3. Voices: https://play.cartesia.ai/voices (copy the voice ID).
4. Put CARTESIA_API_KEY and CARTESIA_VOICE_ID in .env and restart CLARA.
Free plan: 20,000 characters a month (about 27 minutes). Check Cartesia's terms before commercial use.

## C. ElevenLabs free plan
10,000 credits a month, no card, no commercial use. CLARA now uses the Flash model (half the credits). Clone-your-own voices need a paid plan.

Cloud voices send CLARA's reply text to that company. Replies are cut to 400 characters (VOICE_MAX_CHARS) and repeated phrases are cached in %USERPROFILE%\.clara\voice_cache.
